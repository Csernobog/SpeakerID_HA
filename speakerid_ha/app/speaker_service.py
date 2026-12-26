#!/usr/bin/env python3
"""MWW SpeakerID v0.3 sidecar: local WAV recognition and MQTT HA sensors.

Run separately from collector in .venv-speaker. Loopback-only HTTP listener.
No auto-enrolment, no authorisation decisions, no raw audio over MQTT.
"""
from __future__ import annotations
import asyncio
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import tempfile
import re
import threading
import time

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from speaker_trainer import DEFAULT_MODEL, Extractor, model_hash, normalize, read_wav
import device_policy
import context_resolver
import speakerid_storage as storage
import model_acquisition
import model_descriptor
from bundle_activation import BundleManager, _UNSPECIFIED
from recognition_scoring import classify_embedding

LOG = logging.getLogger("speakerid")
BASE = Path(__file__).resolve().parent
SAMPLES = Path(os.getenv("SPEAKER_SAMPLE_DIR", os.getenv("MWW_SAMPLE_DIR", str(BASE / "samples" / "pending")))).resolve()
PROFILES = Path(os.getenv("SPEAKER_PROFILES", str(BASE / "speaker_data" / "profiles.json"))).resolve()
MODEL = Path(os.getenv("SPEAKER_MODEL", str(DEFAULT_MODEL))).resolve()
THRESHOLD = float(os.getenv("SPEAKER_THRESHOLD", "0.65"))
MARGIN = float(os.getenv("SPEAKER_MARGIN", "0.05"))
THREADS = int(os.getenv("SPEAKER_THREADS", "1"))
MQTT_HOST = os.getenv("SPEAKER_MQTT_HOST", "").strip()
MQTT_PORT = int(os.getenv("SPEAKER_MQTT_PORT", "1883"))
MQTT_USER = os.getenv("SPEAKER_MQTT_USER", "")
MQTT_PASSWORD = os.getenv("SPEAKER_MQTT_PASSWORD", "")
MQTT_PREFIX = os.getenv("SPEAKER_MQTT_PREFIX", "speakerid").strip("/")
INSTANCE_ID = os.getenv("SPEAKER_INSTANCE_ID", "").strip()
STATUS_FILE = Path(os.getenv("SPEAKER_STATUS_FILE", "")).resolve() if os.getenv("SPEAKER_STATUS_FILE") else None


def device_key(device: str) -> str:
    """Stable MQTT key for dynamic firmware IDs. Always validate before publishing."""
    if not device_policy.valid_device(device):
        raise ValueError("Invalid device ID")
    return device.lower()
app = FastAPI(title="MWW SpeakerID recognition v0.3")


class IdentifyRequest(BaseModel):
    sample_id: str
    file: str
    device: str
    temporary: bool = False


class Engine:
    def __init__(self, model=None, profiles=None):
        model = MODEL if model is None else Path(model)
        profiles = PROFILES if profiles is None else Path(profiles)
        raw_profiles = profiles.read_bytes()
        data = json.loads(raw_profiles)
        if data.get("version") != 1 or not data.get("speakers"):
            raise RuntimeError("Missing/invalid trained profiles")
        self.model_sha256 = model_hash(model)
        if self.model_sha256 != data.get("model_sha256"):
            raise RuntimeError("Model and profile mismatch")
        self.centers = {name: normalize(p["centroid"]) for name, p in data["speakers"].items()}
        self.extractor = Extractor(model, THREADS)
        self.lock = threading.Lock()  # sherpa extractor is not assumed thread-safe
        self.profile_created = data.get("created_at")
        counts = [p.get("count") for p in data["speakers"].values()]
        self.trained_sample_count = sum(counts) if all(type(n) is int and n >= 0 for n in counts) else None
        self.profile_sha256 = sha256(raw_profiles).hexdigest()

    def identify(self, wav: Path) -> dict:
        start = time.perf_counter()
        audio = read_wav(wav)
        with self.lock:
            emb = self.extractor(audio)
        result = classify_embedding(emb, self.centers, THRESHOLD, MARGIN)
        result["processing_ms"] = round((time.perf_counter() - start) * 1000, 1)
        return result


class Publisher:
    def __init__(self):
        self.client = None
        self.discovered = set()
        self.family_discovered = False
        self.family_publish_lock = threading.RLock()
        self.lock = threading.RLock()
        self.connection_state = "NOT_CONFIGURED" if not MQTT_HOST else "CONNECTING"
        if not MQTT_HOST:
            LOG.warning("MQTT disabled: set SPEAKER_MQTT_HOST to publish HA sensors")
            return
        import paho.mqtt.client as mqtt
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  client_id=f"mww-speakerid-{INSTANCE_ID}" if INSTANCE_ID else "mww-speakerid")
        if MQTT_USER:
            self.client.username_pw_set(MQTT_USER, MQTT_PASSWORD)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_connect_fail = self.on_connect_fail
        self.client.on_message = self.on_message
        self.client.will_set(f"{MQTT_PREFIX}/availability", "offline", qos=1, retain=True)
        self.client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=60)
        self.client.loop_start()

    def status(self):
        with self.lock:
            if self.connection_state == "CONNECTED":
                return "CONNECTED" if self.client and self.client.is_connected() else "DISCONNECTED"
            return self.connection_state

    def ensure_discovery(self, device: str) -> None:
        if self.status() != "CONNECTED":
            return
        key = device_key(device)
        with self.lock:
            if key in self.discovered or self.status() != "CONNECTED":
                return
            cfg = {
                "name": "Speaker ID", "unique_id": f"mww_{INSTANCE_ID}_{key}_speaker_id" if INSTANCE_ID else f"mww_{key}_speaker_id",
                "state_topic": f"{MQTT_PREFIX}/{key}/state",
                "value_template": "{{ value_json.speaker_id }}",
                "json_attributes_topic": f"{MQTT_PREFIX}/{key}/state",
                "icon": "mdi:account-voice",
                "availability_topic": f"{MQTT_PREFIX}/availability",
                "device": {"identifiers": [f"mww_speakerid_{INSTANCE_ID}_{key}" if INSTANCE_ID else f"mww_speakerid_{key}"],
                           "name": f"{device} SpeakerID HA" if INSTANCE_ID == "ha" else f"{device} SpeakerID",
                           "manufacturer": "MWW"},
            }
            topic = (f"homeassistant/sensor/mww_{INSTANCE_ID}_{key}_speaker_id/config"
                     if INSTANCE_ID else f"homeassistant/sensor/mww_{key}_speaker_id/config")
            info = self.client.publish(topic, json.dumps(cfg), qos=1, retain=True)
            if info.rc == 0:
                self.discovered.add(key)

    def publish_family(self, rediscover=False):
        """One voice-independent projection on the existing MQTT connection.

        Non-retained data + repeated snapshots avoid persisted stale values on
        the broker and repair subscription races after discovery or HA restarts.
        """
        with self.family_publish_lock:
            if self.status() != "CONNECTED":
                return False
            try:
                key = f"mww_{INSTANCE_ID}_family_descriptor" if INSTANCE_ID else "mww_family_descriptor"
                topic = f"{MQTT_PREFIX}/descriptor/family/state"
                if rediscover or not self.family_discovered:
                    cfg = {
                        "name": "Family Descriptor", "unique_id": key,
                        "default_entity_id": "sensor.speakerid_ha_family_descriptor" if INSTANCE_ID == "ha" else "sensor.speakerid_family_descriptor",
                        "state_topic": topic, "value_template": "{{ value_json.status }}",
                        "json_attributes_topic": topic,
                        "json_attributes_template": "{{ {'persons': value_json.persons} | to_json }}",
                        "icon": "mdi:account-group",
                        "availability_topic": f"{MQTT_PREFIX}/availability",
                        "expire_after": 60,
                        "device": {"identifiers": [key], "name": "SpeakerID HA" if INSTANCE_ID == "ha" else "SpeakerID",
                                   "manufacturer": "MWW"},
                    }
                    info = self.client.publish(f"homeassistant/sensor/{key}/config", json.dumps(cfg), qos=1, retain=True)
                    self.family_discovered = info.rc == 0
                    if not self.family_discovered:
                        return False
                payload = context_resolver.family_snapshot()
                info = self.client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=1, retain=False)
                return info.rc == 0
            except Exception:
                LOG.warning("Family Descriptor MQTT publication unavailable")
                return False

    def on_message(self, client, userdata, message):
        if message.topic == "homeassistant/status" and message.payload == b"online":
            self.publish_family(rediscover=True)

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code != 0:
            # Paho callback API v2 uses MQTT v5-style reason codes even for
            # protocol v3; the legacy numeric values are handled as well.
            value = getattr(reason_code, "value", reason_code)
            with self.lock:
                self.connection_state = ("AUTHENTICATION_FAILED" if value in (4, 5, 134, 135)
                                         else "CONNECTION_REJECTED")
            LOG.error("MQTT connect rejected: %s", reason_code)
            return
        LOG.info("MQTT connected")
        with self.lock:
            self.connection_state = "CONNECTED"
            self.discovered.clear()
        for device, entry in device_policy.entries().items():
            if entry.get("enabled") is True:
                self.ensure_discovery(device)
        if self.status() == "CONNECTED":
            try:
                client.subscribe("homeassistant/status", qos=1)
            except Exception:
                LOG.warning("HA MQTT birth subscription unavailable")
            self.publish_family(rediscover=True)
            client.publish(f"{MQTT_PREFIX}/availability", "online", qos=1, retain=True)

    def on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        with self.lock:
            # Preserve the specific rejection until a subsequent connection attempt
            # succeeds or fails for a different reason.
            if self.connection_state not in ("AUTHENTICATION_FAILED", "CONNECTION_REJECTED"):
                self.connection_state = "DISCONNECTED"
            self.discovered.clear()

    def on_connect_fail(self, client, userdata):
        with self.lock:
            self.connection_state = "DISCONNECTED"

    def publish(self, device: str, payload: dict):
        if self.status() != "CONNECTED" or not device_policy.is_allowed(device):
            return
        try:
            self.ensure_discovery(device)
            if self.status() != "CONNECTED":
                return
            key = device_key(device)
            info = self.client.publish(f"{MQTT_PREFIX}/{key}/state", json.dumps(payload), qos=1, retain=False)
            if info.rc != 0:
                LOG.warning("MQTT publish failed: %s", info.rc)
        except Exception as exc:
            LOG.warning("MQTT publish unavailable: %s", exc)

    def close(self):
        if self.client:
            try:
                if self.status() == "CONNECTED":
                    info = self.client.publish(f"{MQTT_PREFIX}/availability", "offline", qos=1, retain=True)
                    if info.rc == 0:
                        info.wait_for_publish(timeout=1)
            except Exception as exc:
                LOG.warning("MQTT offline notification unavailable: %s", exc)
            finally:
                try:
                    self.client.disconnect()
                finally:
                    self.client.loop_stop()
                    with self.lock:
                        self.connection_state = "DISCONNECTED"

def refresh_model_descriptor():
    # Observe the legacy source without changing the managed selection.
    # A corrupt registry must not prevent the original verified pair from running.
    path = os.getenv("SPEAKER_MODEL_DESCRIPTOR")
    app.state.model_observation = {}
    app.state.model_descriptor_error = False
    app.state.model_storage = "NOT_STAGED"
    if not path:
        return
    try:
        data = model_descriptor.initialize(Path(path), MODEL, PROFILES)
        observation = data["legacy_observation"]
        app.state.model_observation = {
            "model_id": observation["model_id"],
            "compatibility": observation["state"],
        }
        if observation.get("model_id"):
            try:
                model_descriptor.stage_model(Path(path), MODEL, observation["model_sha256"])
                app.state.model_storage = "MODEL_STAGED"
            except (OSError, ValueError, KeyError, TypeError) as exc:
                app.state.model_storage = "ERROR"
                LOG.warning("Managed model copy unavailable; source retained: %s", exc)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        app.state.model_descriptor_error = True
        LOG.warning("Model descriptor unavailable; existing recognition selection unchanged: %s", exc)


_engine_change_lock = threading.RLock()


def current_runtime():
    manager = getattr(app.state, "bundle_manager", None)
    if manager is not None:
        return manager.active
    return getattr(app.state, "engine", None), None


def reload_engine():
    with _engine_change_lock:
        _reload_engine()


def _reload_engine():
    if current_runtime()[0] is not None:
        return
    refresh_model_descriptor()
    manager = getattr(app.state, "bundle_manager", None)
    if manager is not None:
        try:
            if manager.restore():
                app.state.engine = manager.active[0]
                app.state.model_storage = "MANAGED_ACTIVE" if manager.active[1] else "ERROR"
                if manager.active[1]:
                    app.state.model_descriptor_error = False
                app.state.recognition_error = None
                LOG.info("Managed SpeakerID bundle loaded: %s", manager.state)
                return
        except Exception as exc:
            manager.state, manager.error = "RECOVERY_REQUIRED", str(exc)
            LOG.warning("Managed selection unavailable: %s", exc)
    if not PROFILES.is_file():
        return
    app.state.recognition_error = None
    try:
        engine = Engine()
        app.state.engine = engine
        if manager is not None:
            manager.active = (engine, None)
            manager.state = "UNTRACKED_FALLBACK"
        LOG.info("SpeakerID model loaded, profiles=%s", list(engine.centers))
    except Exception as exc:
        app.state.recognition_error = str(exc)
        LOG.warning("Recognition unavailable; collection continues: %s", exc)
        return
    path = os.getenv("SPEAKER_MODEL_DESCRIPTOR")
    if manager is not None and path and not app.state.model_descriptor_error and app.state.model_observation.get("compatibility") == "HASH_MATCH":
        try:
            bundle = model_descriptor.stage_legacy_bundle(
                Path(path), MODEL, PROFILES, engine.model_sha256, engine.profile_sha256)
            manager.adopt_legacy(engine, bundle)
            app.state.model_storage = "BUNDLE_STAGED"
            LOG.info("Verified legacy bundle staged and selected: %s", bundle["id"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as exc:
            app.state.model_storage = "ERROR"
            manager.error = str(exc)
            LOG.warning("Managed profile copy unavailable; source recognition unchanged: %s", exc)


def activate_bundle(model_id, run_id, expected_active=_UNSPECIFIED):
    with _engine_change_lock:
        manager = getattr(app.state, "bundle_manager", None)
        if manager is None:
            raise RuntimeError("Managed bundle registry unavailable")
        bundle = manager.activate(model_id, run_id, expected_active)
        app.state.engine = manager.active[0]
        app.state.model_storage = "MANAGED_ACTIVE"
        app.state.model_descriptor_error = False
        app.state.recognition_error = None
        return bundle


def rollback_bundle(expected_active=_UNSPECIFIED, expected_previous=_UNSPECIFIED):
    with _engine_change_lock:
        manager = getattr(app.state, "bundle_manager", None)
        if manager is None:
            raise RuntimeError("Managed bundle registry unavailable")
        bundle = manager.rollback(expected_active, expected_previous)
        app.state.engine = manager.active[0]
        app.state.model_storage = "MANAGED_ACTIVE"
        app.state.model_descriptor_error = False
        app.state.recognition_error = None
        return bundle


def activation_status():
    manager = getattr(app.state, "bundle_manager", None)
    if manager is None:
        return {"active": None, "previous": None, "state": "UNAVAILABLE",
                "recognition_ready": current_runtime()[0] is not None, "can_activate": False,
                "can_rollback": False, "registry_matches_runtime": False, "last_transition": None}
    return manager.selection_status()


@app.on_event("startup")
def startup():
    app.state.engine = None
    path = os.getenv("SPEAKER_MODEL_DESCRIPTOR")
    app.state.bundle_manager = BundleManager(path, lambda model, profiles: Engine(model, profiles)) if path else None
    app.state.recognition_error = None
    if MODEL.is_file():
        model_acquisition.state_present()
    reload_engine()
    try:
        app.state.publisher = Publisher()
    except Exception as exc:
        LOG.warning("MQTT unavailable: %s", exc)
        app.state.publisher = None


@app.on_event("shutdown")
def shutdown():
    if getattr(app.state, "publisher", None):
        app.state.publisher.close()


def refresh_family_publication():
    publisher = getattr(app.state, "publisher", None)
    if publisher:
        return publisher.publish_family()
    return False


async def monitor_family_publication():
    # Republish even without voice or edits; repairs discovery/subscription races
    # and keeps the HA expiry timer alive. Lifespan owns cancellation.
    while True:
        await asyncio.sleep(15)
        refresh_family_publication()


@app.get("/health")
def health():
    engine, bundle = current_runtime()
    manager = getattr(app.state, "bundle_manager", None)
    publisher = getattr(app.state, "publisher", None)
    mqtt_state = publisher.status() if publisher else ("ERROR" if MQTT_HOST else "NOT_CONFIGURED")
    return {"status": "ok", "speakers": list(engine.centers) if engine else [],
            "profiles_created_at": engine.profile_created if engine else None,
            "trained_sample_count": getattr(engine, "trained_sample_count", None),
            "recognition_ready": engine is not None,
            "mqtt_enabled": bool(MQTT_HOST),
            "mqtt_connected": mqtt_state == "CONNECTED",
            "mqtt_state": mqtt_state,
            "model_acquisition": "PRESENT" if engine else ("DISABLED" if not MODEL.is_file() and os.getenv("SPEAKER_AUTO_DOWNLOAD", "1") != "1" else model_acquisition.state),
            "model_present": engine is not None or MODEL.is_file(), "profiles_present": engine is not None or PROFILES.is_file(),
            "model_descriptor": {"model_id": bundle["model_id"], "compatibility": "HASH_MATCH"} if bundle else getattr(app.state, "model_observation", {}),
            "active_bundle": {k: bundle[k] for k in ("id", "model_id", "origin")} if bundle else None,
            "activation_state": manager.state if manager else "UNSELECTED",
            "activation_error": manager.error if manager else None,
            "model_descriptor_error": getattr(app.state, "model_descriptor_error", False),
            "model_storage": getattr(app.state, "model_storage", "NOT_STAGED"),
            "model_acquisition_check": dict(model_acquisition.last_check),
            "recognition_error": getattr(app.state, "recognition_error", None)}


@app.post("/identify")
async def identify(req: IdentifyRequest):
    # ID must match the exact relative filename; do not permit arbitrary paths.
    if not re.fullmatch(r"[0-9a-f]{20}", req.sample_id):
        raise HTTPException(422, "invalid sample ID")
    relative = Path(req.file)
    if relative.name != req.file or relative.suffix.lower() != ".wav":
        raise HTTPException(422, "invalid sample name")
    if sha256(req.file.encode("utf-8")).hexdigest()[:20] != req.sample_id:
        raise HTTPException(422, "ID does not match file")
    # The supplied device must match the actual filename metadata.
    from speaker_trainer import device_from_filename
    if device_from_filename(req.file) != req.device or not device_policy.is_allowed(req.device):
        raise HTTPException(422, "unrecognized device")
    if req.temporary and (not storage.ENABLED or not storage.temporary_allowed(req.file)):
        raise HTTPException(404, "Temporary WAV not available")
    if storage.ENABLED and (await asyncio.to_thread(storage.capacity))["state"] == "CRITICAL":
        raise HTTPException(507, "Critical storage protection")
    directory = (SAMPLES.parent / "temporary") if req.temporary else SAMPLES
    wav = (directory / req.file).resolve()
    if not wav.is_relative_to(directory) or not wav.is_file():
        raise HTTPException(404, "WAV not found")
    engine, bundle = current_runtime()
    try:
        if engine is None:
            result = {"speaker_id": "UNKNOWN", "best_candidate": None,
                      "score": None, "margin": None, "scores": {},
                      "threshold": THRESHOLD, "min_margin": MARGIN,
                      "calibrated": False, "processing_ms": 0.0,
                      "recognition_ready": False}
        else:
            result = await asyncio.to_thread(engine.identify, wav)
    except (ValueError, OSError) as exc:
        LOG.warning("Audio rejected %s: %s", req.file, exc)
        raise HTTPException(422, "invalid audio") from exc
    payload = {**result, "device": req.device, "sample_id": req.sample_id,
               "last_speak": datetime.now(timezone.utc).isoformat(),
               "sample_retained": not req.temporary}
    if bundle is not None:
        payload.update(model_id=bundle["model_id"], bundle_id=bundle["id"])
    payload.update(await asyncio.to_thread(context_resolver.automation_context, result["speaker_id"]))
    payload["assist_satellite_entity_id"] = await asyncio.to_thread(device_policy.satellite_entity_id, req.device)
    if getattr(app.state, "publisher", None):
        app.state.publisher.publish(req.device, payload)
    status = {
        "last_speak": payload["last_speak"],
        "device": req.device,
        "speaker_id": result["speaker_id"],
        "score": result["score"],
        "processing_ms": result["processing_ms"],
        "mqtt_configured": bool(MQTT_HOST),
        "model_id": payload.get("model_id"),
        "bundle_id": payload.get("bundle_id"),
        "sample_retained": not req.temporary,
    }
    app.state.last_recognition = status
    if STATUS_FILE is not None and not req.temporary and (not storage.ENABLED or (await asyncio.to_thread(storage.capacity))["state"] != "CRITICAL"):
        # Only non-biometric operational metrics are shared with the Ingress UI.
        # Avoid blocking the recognition response on filesystem errors.
        temporary_path = None
        try:
            STATUS_FILE.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=STATUS_FILE.parent,
                                             prefix=".speakerid-", suffix=".tmp", delete=False) as tmp:
                json.dump(status, tmp)
                temporary_path = tmp.name
            os.replace(temporary_path, STATUS_FILE)
        except OSError as exc:
            LOG.warning("Operational status write failed: %s", exc)
            if temporary_path:
                try:
                    Path(temporary_path).unlink(missing_ok=True)
                except OSError:
                    LOG.warning("Operational status cleanup failed")
    return payload

