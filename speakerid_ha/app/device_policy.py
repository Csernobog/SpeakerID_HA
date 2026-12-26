"""Persistent per-satellite capture allow-list; HA discovery is advisory, never authorization."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path
from urllib.request import Request, urlopen

LOG = logging.getLogger("liora.speakerid.policy")
POLICY_FILE = Path(os.environ.get("SPEAKER_DEVICE_POLICY_FILE", "/data/device_policy.json"))
LOCK = threading.RLock()
DEVICE_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,47}\Z")
ENTITY_RE = re.compile(r"assist_satellite\.[a-z0-9_]+\Z")
MAX_DISCOVERY = 100


def valid_device(device: str) -> bool:
    return isinstance(device, str) and DEVICE_RE.fullmatch(device) is not None


def _initial() -> dict:
    # Existing persisted policies are retained; new installations deny all.
    return {"version": 1, "entries": {}}


def _load() -> dict:
    if not POLICY_FILE.exists():
        return _initial()
    data = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
    if data.get("version") != 1 or not isinstance(data.get("entries"), dict):
        raise ValueError("Invalid SpeakerID device policy")
    return data


def _save(data: dict) -> None:
    POLICY_FILE.parent.mkdir(parents=True, exist_ok=True)
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=POLICY_FILE.parent,
                                     prefix=".device-policy-", delete=False) as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        tmp = Path(handle.name)
    os.replace(tmp, POLICY_FILE)


def initialize() -> None:
    with LOCK:
        if not POLICY_FILE.exists():
            _save(_initial())
            LOG.info("Initialized empty per-device allowlist; explicit permission required")


def is_allowed(device: str) -> bool:
    if not valid_device(device):
        return False
    with LOCK:
        try:
            return _load()["entries"].get(device, {}).get("enabled") is True
        except (OSError, ValueError, TypeError) as error:
            LOG.error("Cannot read device policy, rejecting sample: %s", error)
            return False


def entries() -> dict:
    with LOCK:
        return dict(_load()["entries"])



def satellite_entity_id(device: str) -> str | None:
    """Exact configured Assist Satellite source, never guessed from firmware ID.

    Read the atomic policy snapshot; absent, disabled, malformed or ambiguous
    bindings must not route a recognition to a different satellite.
    """
    if not valid_device(device):
        return None
    try:
        # Atomic replace makes reading safe without taking the editor lock.
        mapping = _load()["entries"]
        record = mapping.get(device)
        if not isinstance(record, dict) or record.get("enabled") is not True:
            return None
        entity = record.get("entity_id")
        if not isinstance(entity, str) or not ENTITY_RE.fullmatch(entity):
            return None
        if any(other != device and isinstance(entry, dict)
               and entry.get("enabled") is True and entry.get("entity_id") == entity
               for other, entry in mapping.items()):
            return None
        return entity
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        LOG.warning("Satellite source binding unavailable")
        return None


def discover_satellites() -> list:
    """Get HA entity states using the server-side Supervisor credential only."""
    token = os.environ.get("SUPERVISOR_TOKEN", "")
    if not token:
        raise RuntimeError("SUPERVISOR_TOKEN unavailable; enable homeassistant_api")
    request = Request("http://supervisor/core/api/states",
                      headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
    with urlopen(request, timeout=8) as response:
        payload = json.load(response)
    if not isinstance(payload, list):
        raise RuntimeError("Home Assistant states endpoint returned invalid data")
    satellites = []
    for state in payload:
        entity_id = state.get("entity_id", "") if isinstance(state, dict) else ""
        if ENTITY_RE.fullmatch(entity_id):
            attrs = state.get("attributes") or {}
            name = attrs.get("friendly_name", entity_id) if isinstance(attrs, dict) else entity_id
            satellites.append({"entity_id": entity_id, "name": str(name)[:120],
                               "state": str(state.get("state", "unknown"))[:50]})
    return sorted(satellites, key=lambda x: x["name"].casefold())[:MAX_DISCOVERY]


def set_permission(entity_id: str, device_id: str, enabled: bool, satellites: list) -> dict:
    if not ENTITY_RE.fullmatch(entity_id):
        raise ValueError("Invalid assist_satellite entity ID")
    if not valid_device(device_id):
        raise ValueError("Invalid firmware X-Device-ID (letters, digits, _ or -, max 48)")
    if entity_id not in {s["entity_id"] for s in satellites}:
        raise ValueError("Satellite is not present in current HA discovery")
    if not isinstance(enabled, bool):
        raise ValueError("enabled must be a boolean")
    with LOCK:
        data = _load()
        mapping = data["entries"]
        for existing_device, record in mapping.items():
            if existing_device != device_id and record.get("entity_id") == entity_id:
                # A changed firmware ID must not leave the old alias enabled.
                record["enabled"] = False
                record["entity_id"] = None
        owner = mapping.get(device_id, {}).get("entity_id")
        if owner and owner != entity_id:
            raise ValueError("Firmware device ID already assigned to another satellite")
        mapping[device_id] = {"enabled": enabled, "entity_id": entity_id}
        _save(data)
        return {"device_id": device_id, "entity_id": entity_id, "enabled": enabled}
