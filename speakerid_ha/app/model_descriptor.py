"""Model identity and non-destructive legacy inspection (no activation)."""
from __future__ import annotations

from copy import deepcopy
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import speakerid_storage as storage

# Both HA listeners share this process. Serialize read/modify/write registry
# transactions, including background recognition bootstrapping and manual downloads.
_REGISTRY_LOCK = threading.RLock()


def _registry_locked(fn):
    @wraps(fn)
    def locked(*args, **kwargs):
        with _REGISTRY_LOCK:
            return fn(*args, **kwargs)
    return locked


SCHEMA_VERSION = 1
LEGACY_ID = "campplus_legacy"
CORRECTED_ID = "campplus_pooling_fix"
LEGACY_SHA = "f682b514c05d947ee3fa91cd6ec6c5c7543479a128373fa29b1faedccd21fd11"
CORRECTED_SHA = "e6af4d4c444f3dab01d991bb9b7d5af98eb979e329f6c8880a19d5553561ed25"
UPSTREAM_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/"
                "speaker-recongition-models/3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx")
LEGACY_URL = ("https://huggingface.co/protocolvoice/asr-models/resolve/"
              "5c38f63a48b67384745d7abbe02a4e539ac47868/speaker_embedding_camplus.onnx")

# Only this reviewed catalog establishes known model identities. The URL itself
# is not proof of identity or version; the full digest is authoritative.
_CATALOG = {
    LEGACY_ID: {
        "id": LEGACY_ID, "version": "legacy", "sha256": LEGACY_SHA,
        "size_bytes": 28281138, "adapter": "campplus_sherpa_onnx",
        "embedding_dimension": 192, "source_url": LEGACY_URL,
        "status": "reference",
    },
    CORRECTED_ID: {
        "id": CORRECTED_ID, "version": "pooling-fix-2026-11-19",
        "sha256": CORRECTED_SHA, "size_bytes": 28281139,
        "adapter": "campplus_sherpa_onnx", "embedding_dimension": 192,
        "source_url": UPSTREAM_URL, "status": "candidate",
        "upstream_change": "https://github.com/k2-fsa/sherpa-onnx/pull/4237",
    },
}


def catalog():
    """Return a copy, so callers cannot mutate the trusted catalog."""
    return deepcopy(_CATALOG)


def identify_digest(digest):
    """Unknown hashes are not assumed to be updates."""
    return next((deepcopy(model) for model in _CATALOG.values()
                 if model["sha256"] == digest), None)


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def model_paths(root, model_id):
    """Return isolated locations; do not create or alter any files here."""
    if model_id not in _CATALOG:
        raise ValueError("Unknown model ID")
    directory = Path(root) / "models" / model_id
    return {"directory": directory, "model": directory / "model.onnx",
            "cache": directory / "cache", "profiles": directory / "profiles",
            "training_runs": directory / "training_runs"}


def inspect_pair(model, profiles):
    """Inspect on-disk files, without importing an engine or claiming readiness.

    A hash match only proves provenance compatibility, not centroid validity,
    engine initialization or successful recognition.
    """
    model, profiles = Path(model), Path(profiles)
    result = {"model_path": str(model), "profiles_path": str(profiles),
              "model_sha256": None, "model_id": None, "profile_model_sha256": None}
    if not model.is_file():
        result["state"] = "MODEL_MISSING"
        return result
    digest = sha256_file(model)
    result["model_sha256"] = digest
    known = identify_digest(digest)
    if known is None:
        result["state"] = "UNKNOWN_MODEL"
        return result
    if model.stat().st_size != known["size_bytes"]:
        result["state"] = "MODEL_SIZE_MISMATCH"
        return result
    result["model_id"] = known["id"]
    if not profiles.is_file():
        result["state"] = "MODEL_ONLY"
        return result
    try:
        data = json.loads(profiles.read_text(encoding="utf-8"))
        if (not isinstance(data, dict) or data.get("version") != 1
                or not isinstance(data.get("speakers"), dict) or not data["speakers"]):
            raise ValueError("Invalid profiles")
        result["profile_model_sha256"] = data.get("model_sha256")
        if not isinstance(result["profile_model_sha256"], str):
            raise ValueError("Invalid profile hash")
    except (OSError, ValueError):
        result["state"] = "INVALID_PROFILES"
        return result
    result["state"] = ("HASH_MATCH" if digest == result["profile_model_sha256"]
                       else "PROFILE_MISMATCH")
    return result


def load(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION
            or "active_bundle" not in data
            or not isinstance(data.get("legacy_observation"), (dict, type(None)))):
        raise ValueError("Invalid or unsupported model descriptor")
    return data


def _save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".model-descriptor-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


@_registry_locked
def initialize(path, legacy_model, legacy_profiles):
    """Create/update an observation record, preserving existing bundle state.

    No files are relocated, no model is
    downloaded, no profile is selected, and recognition is not changed.
    """
    path = Path(path)
    exists = path.exists()
    data = load(path) if exists else {
        "schema_version": SCHEMA_VERSION, "active_bundle": None,
        "legacy_observation": None,
    }
    observation = inspect_pair(legacy_model, legacy_profiles)
    if not exists or data["legacy_observation"] != observation:
        data["legacy_observation"] = observation
        _save(path, data)
    return data


def _copy_verified(source, target, expected):
    """Publish a verified, immutable copy, never replace an existing target."""
    source, target = Path(source), Path(target)
    if target.exists():
        if not target.is_file() or sha256_file(target) != expected:
            raise ValueError(f"Existing managed file conflicts: {target.name}")
        return
    storage.require_space(source.stat().st_size)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=target.parent, prefix=".model-import-")
    try:
        with os.fdopen(fd, "wb") as out, source.open("rb") as src:
            shutil.copyfileobj(src, out)
            out.flush()
            os.fsync(out.fileno())
        if sha256_file(temp) != expected:
            raise ValueError("Source changed during copy or failed hash validation")
        try:
            os.link(temp, target)
        except FileExistsError:
            if not target.is_file() or sha256_file(target) != expected:
                raise ValueError(f"Concurrent managed file conflicts: {target.name}")
    finally:
        Path(temp).unlink(missing_ok=True)


def _registry_maps(data):
    for key in ("installed_models", "legacy_bundles"):
        if key in data and not isinstance(data[key], dict):
            raise ValueError(f"Invalid model descriptor {key}")
        data.setdefault(key, {})


@_registry_locked
def stage_model(descriptor, source, digest):
    """Store an approved model separately, even before profiles exist."""
    descriptor, source = Path(descriptor), Path(source)
    known = identify_digest(digest)
    if known is None or source.stat().st_size != known["size_bytes"]:
        raise ValueError("Cannot stage an unknown or invalid model")
    data = load(descriptor)
    _registry_maps(data)
    root = descriptor.parent
    paths = model_paths(root, known["id"])
    _copy_verified(source, paths["model"], digest)
    entry = {"model_id": known["id"], "sha256": digest,
             "file": paths["model"].relative_to(root).as_posix()}
    if data["installed_models"].get(known["id"]) != entry:
        data["installed_models"][known["id"]] = entry
        _save(descriptor, data)
    return entry


@_registry_locked
def stage_legacy_bundle(descriptor, model, profiles, model_digest, profile_digest):
    """Copy the exact pair initialized by the engine; never activate the copy."""
    descriptor, model, profiles = Path(descriptor), Path(model), Path(profiles)
    data = load(descriptor)
    _registry_maps(data)
    observation = inspect_pair(model, profiles)
    if (observation["state"] != "HASH_MATCH"
            or observation["model_sha256"] != model_digest
            or sha256_file(profiles) != profile_digest):
        raise ValueError("Legacy pair changed or is not compatible")
    known = identify_digest(model_digest)
    root = descriptor.parent
    paths = model_paths(root, known["id"])
    # Full content hash identifies an immutable profile generation.
    bundle_id = f"{known['id']}-legacy-{profile_digest}"
    target = paths["profiles"] / f"legacy-{profile_digest}" / "profiles.json"
    _copy_verified(model, paths["model"], model_digest)
    _copy_verified(profiles, target, profile_digest)
    model_entry = {"model_id": known["id"], "sha256": model_digest,
                   "file": paths["model"].relative_to(root).as_posix()}
    bundle = {"id": bundle_id, "model_id": known["id"],
              "model_sha256": model_digest, "profile_sha256": profile_digest,
              "model_file": model_entry["file"],
              "profiles_file": target.relative_to(root).as_posix(),
              "origin": "legacy_import"}
    changed = (data["installed_models"].get(known["id"]) != model_entry
               or data["legacy_bundles"].get(bundle_id) != bundle)
    if changed:
        data["installed_models"][known["id"]] = model_entry
        data["legacy_bundles"][bundle_id] = bundle
        _save(descriptor, data)
    return bundle
