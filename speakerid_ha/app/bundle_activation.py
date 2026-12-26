"""Transactional model/profile activation, with a retained rollback bundle."""
from __future__ import annotations

import json
import logging
from pathlib import Path
import re
import threading

import model_descriptor as models
import training_run as training

LOG = logging.getLogger(__name__)


def _registered(data, bundle):
    if not isinstance(bundle, dict) or not isinstance(bundle.get("id"), str):
        raise ValueError("Invalid bundle")
    key = {"legacy_import": "legacy_bundles", "training_run": "candidate_bundles"}.get(bundle.get("origin"))
    if not key or data.get(key, {}).get(bundle["id"]) != bundle:
        raise ValueError("Bundle is not registered")


@models._registry_locked
def stage_candidate(descriptor, model_id, run_id):
    descriptor = Path(descriptor)
    root = descriptor.parent
    if not training.valid_run_id(run_id):
        raise ValueError("Invalid candidate run ID")
    known, paths = training.model_for_run(root, model_id)
    directory = paths["training_runs"] / run_id
    manifest = json.loads(training.read_json(directory / "manifest.json"))
    if (manifest.get("schema_version") != 1 or manifest.get("state") != "CANDIDATE"
            or manifest.get("model_id") != model_id or manifest.get("run_id") != run_id
            or manifest.get("model_sha256") != known["sha256"]):
        raise ValueError("Not a completed candidate")
    validated = training.validate_candidate(directory, known, manifest["training_samples"])
    if any(manifest.get(k) != v for k, v in validated.items()):
        raise ValueError("Candidate artifacts changed")
    digest = validated["profiles_sha256"]
    target = paths["profiles"] / f"run-{run_id}-{digest}" / "profiles.json"
    models._copy_verified(directory / "profiles.json", target, digest)
    bundle = {"id": f"{model_id}-run-{run_id}-{digest}", "model_id": model_id,
              "model_sha256": known["sha256"], "profile_sha256": digest,
              "model_file": paths["model"].relative_to(root).as_posix(),
              "profiles_file": target.relative_to(root).as_posix(),
              "origin": "training_run", "run_id": run_id}
    data = models.load(descriptor)
    entries = data.setdefault("candidate_bundles", {})
    if not isinstance(entries, dict):
        raise ValueError("Invalid candidate bundle registry")
    if bundle["id"] in entries and entries[bundle["id"]] != bundle:
        raise ValueError("Conflicting bundle registry entry")
    if entries.get(bundle["id"]) != bundle:
        entries[bundle["id"]] = bundle
        models._save(descriptor, data)
    return bundle


def verify_bundle(descriptor, bundle):
    descriptor = Path(descriptor)
    root = descriptor.parent
    data = models.load(descriptor)
    _registered(data, bundle)
    known, paths = training.model_for_run(root, bundle["model_id"])
    digest = bundle.get("profile_sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("Invalid profile hash")
    if bundle["origin"] == "legacy_import":
        tag = "legacy-" + digest
    else:
        rid = bundle.get("run_id")
        if not training.valid_run_id(rid):
            raise ValueError("Invalid bundle run ID")
        tag = f"run-{rid}-{digest}"
    profile = paths["profiles"] / tag / "profiles.json"
    if (bundle["id"] != f"{bundle['model_id']}-{tag}"
            or bundle.get("model_sha256") != known["sha256"]
            or bundle.get("model_file") != paths["model"].relative_to(root).as_posix()
            or bundle.get("profiles_file") != profile.relative_to(root).as_posix()
            or not profile.is_file() or models.sha256_file(profile) != digest):
        raise ValueError("Bundle file identity mismatch")
    payload = json.loads(training.read_json(profile))
    if (payload.get("version") != 1 or payload.get("model_sha256") != known["sha256"]
            or not isinstance(payload.get("speakers"), dict) or not payload["speakers"]):
        raise ValueError("Invalid bundle profiles")
    for p in payload["speakers"].values():
        if not training.vector_valid(p.get("centroid"), known["embedding_dimension"]):
            raise ValueError("Invalid bundle centroid")
    return paths["model"], profile, set(payload["speakers"])


@models._registry_locked
def select(descriptor, expected, bundle, previous, reason):
    """CAS update: write selection only after the new engine is initialized."""
    data = models.load(descriptor)
    if data["active_bundle"] != expected:
        raise RuntimeError("Active bundle changed")
    _registered(data, bundle)
    if previous is not None:
        _registered(data, previous)
    data.update(active_bundle=bundle, previous_bundle=previous,
                last_transition={"reason": reason, "at": training.now()})
    models._save(descriptor, data)


_UNSPECIFIED = object()


def bundle_summary(bundle):
    if bundle is None:
        return None
    return {k: bundle.get(k) for k in ("id", "model_id", "origin", "run_id",
                                        "model_sha256", "profile_sha256")}


def list_candidates(descriptor):
    """Metadata index only; activation verifies the complete artifacts."""
    root = Path(descriptor).parent
    data = models.load(descriptor)
    installed = data.get("installed_models", {})
    results = []
    for mid in models.catalog():
        if mid not in installed:
            continue
        for path in models.model_paths(root, mid)["training_runs"].glob("*/manifest.json"):
            try:
                m = json.loads(training.read_json(path))
                rid = path.parent.name
                if (training.valid_run_id(rid) and m.get("schema_version") == 1
                        and m.get("state") == "CANDIDATE" and m.get("model_id") == mid
                        and m.get("run_id") == rid and m.get("model_sha256") == models.catalog()[mid]["sha256"]
                        and isinstance(m.get("profile_speakers"), list) and m["profile_speakers"]):
                    results.append({"model_id": mid, "run_id": rid,
                                    "completed_at": m.get("completed_at"),
                                    "profile_speakers": m["profile_speakers"],
                                    "trained_counts": m["trained_counts"],
                                    "comparison_plan_id": m.get("comparison_plan_id")})
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                LOG.warning("Ignoring invalid activation candidate %s", path)
    return sorted(results, key=lambda r: r["run_id"], reverse=True)


class BundleManager:
    def __init__(self, descriptor, factory):
        self.descriptor = Path(descriptor)
        self.factory = factory
        self.lock = threading.RLock()
        self.active = (None, None)
        self.state = "UNSELECTED"
        self.error = None

    def _initialized(self, bundle):
        model, profiles, speakers = verify_bundle(self.descriptor, bundle)
        engine = self.factory(model, profiles)
        if (engine.model_sha256 != bundle["model_sha256"]
                or engine.profile_sha256 != bundle["profile_sha256"]
                or set(engine.centers) != speakers):
            raise ValueError("Initialized engine identity mismatch")
        # Reject changes while the native engine was loading.
        verify_bundle(self.descriptor, bundle)
        return engine

    def restore(self):
        """Startup: try selected bundle, then previous verified bundle."""
        with self.lock:
            data = models.load(self.descriptor)
            selected = data["active_bundle"]
            if selected is None:
                return False
            try:
                engine = self._initialized(selected)
                self.active = (engine, selected)
                self.state, self.error = "ACTIVE", None
                return True
            except Exception as exc:
                self.state, self.error = "RECOVERY_REQUIRED", str(exc)
                LOG.warning("Active bundle unavailable: %s", exc)
            previous = data.get("previous_bundle")
            if previous is not None:
                try:
                    engine = self._initialized(previous)
                    try:
                        select(self.descriptor, selected, previous, None, "STARTUP_RECOVERY")
                    except Exception as exc:
                        # Keep valid recognition available, but don't claim a
                        # persisted selection if the atomic registry write failed.
                        self.active = (engine, None)
                        self.state, self.error = "UNTRACKED_FALLBACK", str(exc)
                        return True
                    self.active = (engine, previous)
                    self.state = "RECOVERED_PREVIOUS"
                    return True
                except Exception as exc:
                    LOG.warning("Previous bundle unavailable: %s", exc)
            return False

    def adopt_legacy(self, engine, bundle):
        """After original-file engine boot, record its verified staged duplicate."""
        with self.lock:
            self.active = (engine, None)
            self.state = "UNTRACKED_FALLBACK"
            _, _, speakers = verify_bundle(self.descriptor, bundle)
            if (engine.model_sha256 != bundle["model_sha256"]
                    or engine.profile_sha256 != bundle["profile_sha256"]
                    or set(engine.centers) != speakers):
                raise ValueError("Legacy engine differs from staged bundle")
            current = models.load(self.descriptor)["active_bundle"]
            select(self.descriptor, current, bundle, None, "LEGACY_BOOTSTRAP")
            self.active = (engine, bundle)
            self.state, self.error = "ACTIVE", None

    def _switch(self, bundle, reason):
        data = models.load(self.descriptor)
        old_engine, old_bundle = self.active
        if old_engine is not None and (old_bundle is None or old_bundle != data["active_bundle"]):
            raise RuntimeError("Running engine has no verified rollback bundle")
        # Validate/initialize before committing. Old engine remains available.
        new_engine = self._initialized(bundle)
        previous = old_bundle
        if previous is not None:
            try:
                verify_bundle(self.descriptor, previous)
            except Exception:
                if reason != "USER_ROLLBACK":
                    raise
                # Recover to the previously verified pair even if the currently
                # loaded pair has since been damaged on disk.
                previous = None
        select(self.descriptor, data["active_bundle"], bundle, previous, reason)
        self.active = (new_engine, bundle)
        self.state, self.error = "ACTIVE", None
        return bundle

    def _check_expected(self, expected_active):
        if expected_active is not _UNSPECIFIED and expected_active != (
                self.active[1]["id"] if self.active[1] else None):
            raise RuntimeError("Active bundle changed; refresh the page")

    def selection_status(self):
        # Do not lock across native initialization: health must still be readable.
        engine, active = self.active
        data = models.load(self.descriptor)
        previous = data.get("previous_bundle")
        tracked = active is not None and active == data["active_bundle"]
        return {"active": bundle_summary(active), "previous": bundle_summary(previous),
                "state": self.state, "recognition_ready": engine is not None,
                "can_activate": engine is None or tracked,
                "can_rollback": previous is not None and (engine is None or tracked),
                "registry_matches_runtime": tracked or (engine is None and data["active_bundle"] is None),
                "last_transition": data.get("last_transition")}

    def activate(self, model_id, run_id, expected_active=_UNSPECIFIED):
        with self.lock:
            self._check_expected(expected_active)
            bundle = stage_candidate(self.descriptor, model_id, run_id)
            if self.active[1] == bundle:
                if models.load(self.descriptor)["active_bundle"] != bundle:
                    raise RuntimeError("Active bundle changed")
                verify_bundle(self.descriptor, bundle)
                return bundle
            return self._switch(bundle, "USER_ACTIVATION")

    def rollback(self, expected_active=_UNSPECIFIED, expected_previous=_UNSPECIFIED):
        with self.lock:
            self._check_expected(expected_active)
            previous = models.load(self.descriptor).get("previous_bundle")
            if expected_previous is not _UNSPECIFIED and expected_previous != (previous["id"] if previous else None):
                raise RuntimeError("Previous bundle changed; refresh the page")
            if previous is None:
                raise ValueError("No previous bundle available")
            return self._switch(previous, "USER_ROLLBACK")
