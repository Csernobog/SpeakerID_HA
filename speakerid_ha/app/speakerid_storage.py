"""SpeakerID policy adapter for reusable storage primitives."""
from __future__ import annotations
import asyncio
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
import shutil
import threading
import time
import uuid
import wave

from storage_manager.protection import Guard, Limits, State, MIB
from storage_manager.inventory import inventory
from storage_manager import cleanup, export

LOG = logging.getLogger("speakerid.storage")
LOCK = threading.RLock()
SAMPLES = Path(os.getenv("MWW_SAMPLE_DIR", "/data/samples")).resolve()
ROOT = SAMPLES.parent
LIMITS = Limits(int(os.getenv("SPEAKER_WAV_QUOTA_MB", "1024")) * MIB,
                int(os.getenv("SPEAKER_FREE_RESERVE_MB", "1024")) * MIB)
GUARD = Guard(LIMITS)
RETENTION = int(os.getenv("SPEAKER_RETENTION_DAYS", "30"))
AUTO = os.getenv("SPEAKER_AUTO_CLEANUP", "0") == "1"
ENABLED = os.getenv("SPEAKER_STORAGE_ENABLED", "0") == "1"
MAX_TRANSIENT = 4
ACTIVE = set()
IN_FLIGHT = set()
CAPTURE = re.compile(r"^(\d{8}T\d{6}_\d{6}Z)_[A-Za-z][A-Za-z0-9_-]{0,47}_[A-Za-z0-9_-]+\.wav$")
LAST_REPORT = None
EXPORT_ACTIVE = None


def capacity(incoming=0):
    """Call under LOCK where admission and file creation must be atomic."""
    with LOCK:
        try:
            used = sum(i.size for i in inventory(SAMPLES / "pending", ".wav"))
            free = shutil.disk_usage(ROOT).free
            state = GUARD.assess(used, free, incoming)
        except (OSError, ValueError):
            used, free, state = None, None, State.CRITICAL
            GUARD.state = state
        return {"state": state.name, "wav_bytes": used, "free_bytes": free,
                "quota_bytes": LIMITS.quota, "reserve_bytes": LIMITS.reserve,
                "critical_bytes": LIMITS.critical, "retention_days": RETENTION,
                "auto_cleanup": AUTO}


def require_heavy():
    if ENABLED and capacity()["state"] in ("PROTECTED", "CRITICAL"):
        raise RuntimeError("Storage protection: operation blocked")


def require_space(amount=0):
    """Guard growth from background workers, including separate training process."""
    if ENABLED and shutil.disk_usage(ROOT).free - amount <= LIMITS.reserve:
        raise OSError("Storage reserve reached")


def temporary_allowed(name):
    with LOCK:
        return name in ACTIVE


def release(name):
    with LOCK:
        (SAMPLES / "temporary" / name).unlink(missing_ok=True)
        ACTIVE.discard(name)


def release_pending(name):
    with LOCK:
        IN_FLIGHT.discard(name)


def save_sample(name, pcm, recognition_ready):
    """Return temporary flag. Never write into pending above its limit."""
    with LOCK:
        status = capacity(len(pcm) + 44)
        state = status["state"]
        if state == "CRITICAL":
            raise RuntimeError("Critical storage protection: sample rejected")
        temporary = state == "PROTECTED"
        if temporary and (not recognition_ready or len(inventory(SAMPLES / "temporary", ".wav")) >= MAX_TRANSIENT):
            raise RuntimeError("Storage protection: temporary recognition unavailable or busy")
        folder = SAMPLES / ("temporary" if temporary else "pending")
        if folder.is_symlink() or SAMPLES.is_symlink() or not CAPTURE.fullmatch(name):
            raise ValueError("Invalid sample destination")
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        # Exclusive creation; clean a partially written WAV on I/O failure.
        file = path.open("xb")
        try:
            with file:
                with wave.open(file, "wb") as out:
                    out.setnchannels(1)
                    out.setsampwidth(2)
                    out.setframerate(16000)
                    out.writeframes(pcm)
                file.flush()
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        if temporary:
            ACTIVE.add(name)
        else:
            IN_FLIGHT.add(name)
        return temporary


def _read(path):
    if path.is_symlink():
        raise ValueError("Unsafe metadata path")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid sample metadata")
    return data


def _reference(entry_id, filename):
    if (not isinstance(filename, str) or Path(filename).is_absolute()
            or ".." in Path(filename).parts or Path(filename).suffix.lower() != ".wav"
            or sha256(filename.encode()).hexdigest()[:20] != entry_id):
        raise ValueError("Invalid sample reference")
    return filename


def _labels(path):
    data = _read(path)
    for sid, item in data.items():
        if not isinstance(item, dict) or not isinstance(item.get("label"), str) or not item["label"]:
            raise ValueError("Invalid label metadata")
        _reference(sid, item.get("file"))
    return data


def protected_names():
    path = SAMPLES / "labels.json"
    labels = _labels(path)
    protected = {r["file"] for r in labels.values()} | IN_FLIGHT
    # A cleared current label does not release a historical training/holdout WAV.
    for directory in (ROOT / "models", ROOT / "comparison_plans"):
        if directory.is_symlink():
            raise ValueError("Unsafe metadata directory")
        if directory.exists():
            for folder, dirs, files in os.walk(directory, followlinks=False):
                if any((Path(folder) / name).is_symlink() for name in dirs):
                    raise ValueError("Unsafe metadata directory")
    for pattern in ("models/*/training_runs/*/manifest.json", "comparison_plans/*.json"):
        for path in ROOT.glob(pattern):
            if any(parent.is_symlink() for parent in path.parents if parent != ROOT.parent):
                raise ValueError("Unsafe metadata directory")
            data = _read(path)
            for key in ("training_samples", "holdout_samples"):
                rows = data.get(key)
                if not isinstance(rows, list):
                    raise ValueError("Invalid historical sample metadata")
                for row in rows:
                    if not isinstance(row, dict):
                        raise ValueError("Invalid historical sample reference")
                    protected.add(_reference(row.get("id"), row.get("file")))
    return protected, labels


def snapshot():
    items = inventory(SAMPLES / "pending", ".wav")
    protected, labels = protected_names()
    cutoff = datetime.now(timezone.utc) - timedelta(days=RETENTION)
    groups = defaultdict(list)
    for item in items:
        match = CAPTURE.fullmatch(item.name)
        if item.name in protected or not match:
            groups["protected"].append(item)
            continue
        try:
            captured = datetime.strptime(match.group(1), "%Y%m%dT%H%M%S_%fZ").replace(tzinfo=timezone.utc)
        except ValueError:
            groups["protected"].append(item)
            continue
        groups["eligible" if RETENTION > 0 and captured < cutoff else "recent"].append(item)
    return items, groups, labels


def preview():
    with LOCK:
        items, groups, _ = snapshot()
        eligible = groups["eligible"]
        return {**capacity(), "groups": {key: {"count": len(groups[key]), "bytes": sum(i.size for i in groups[key])}
                                         for key in ("protected", "recent", "eligible")},
                "revision": cleanup.revision(eligible, RETENTION), "last_cleanup": LAST_REPORT}


def execute(expected):
    global LAST_REPORT
    with LOCK:
        _, groups, _ = snapshot()
        eligible = groups["eligible"]
        if cleanup.revision(eligible, RETENTION) != expected:
            raise ValueError("Cleanup preview changed; preview again")
        # Caller holds label and model-job admission locks; no mutable label can race.
        allowed = {item.name for item in eligible}
        result = cleanup.remove(SAMPLES / "pending", eligible, lambda i: i.name in allowed)
        LAST_REPORT = {**result, "at": datetime.now(timezone.utc).isoformat()}
        LOG.info("Storage cleanup: %s", LAST_REPORT)
        return LAST_REPORT


def startup():
    """Only our private temporary files may be removed on a fresh process start."""
    if not ENABLED:
        return
    with LOCK:
        folder = SAMPLES / "temporary"
        if not folder.is_symlink():
            for item in inventory(folder, ".wav"):
                if CAPTURE.fullmatch(item.name):
                    (folder / item.name).unlink(missing_ok=True)
        # Empty labels are safe to initialize only for a genuinely empty library.
        path = SAMPLES / "labels.json"
        if not path.exists() and not inventory(SAMPLES / "pending", ".wav"):
            if capacity()["state"] != "CRITICAL":
                try:
                    with path.open("x", encoding="utf-8") as file:
                        file.write("{}\n")
                except FileExistsError:
                    pass
        folder = ROOT / "sample_exports"
        if not folder.is_symlink():
            for item in inventory(folder, ".zip"):
                if re.fullmatch(r"dataset-[a-f0-9]{32}\.zip", item.name):
                    (folder / item.name).unlink(missing_ok=True)


def make_export():
    global EXPORT_ACTIVE
    # Caller holds the label/model admission locks for an immutable label snapshot.
    with LOCK:
        if EXPORT_ACTIVE is not None:
            raise RuntimeError("Another dataset export is active")
        if capacity()["state"] == "CRITICAL":
            raise RuntimeError("Critical storage protection: export blocked")
        items, _, labels = snapshot()
        required = sum(i.size for i in items) + len(json.dumps(labels).encode()) * 2 + len(items) * 1024 + MIB
        if shutil.disk_usage(ROOT).free - required <= LIMITS.reserve:
            raise RuntimeError("Not enough free space for dataset export")
        folder = ROOT / "sample_exports"
        if folder.is_symlink():
            raise ValueError("Unsafe export directory")
        folder.mkdir(exist_ok=True)
        path = folder / ("dataset-" + uuid.uuid4().hex + ".zip")
        EXPORT_ACTIVE = path
    try:
        # Cleanup cannot run while the caller owns the job/label locks; new
        # captures may proceed, but are not part of this point-in-time archive.
        export.export_zip(path, SAMPLES / "pending", items, {"labels.json": labels},
                          lambda amount: require_space(amount + MIB),
                          file_id=lambda name: sha256(name.encode()).hexdigest()[:20])
        return path
    except BaseException:
        finish_export(path)
        raise


def finish_export(path):
    global EXPORT_ACTIVE
    with LOCK:
        if path == EXPORT_ACTIVE:
            try:
                path.unlink(missing_ok=True)
            finally:
                EXPORT_ACTIVE = None


def monitor_step(last_notice, last_cleanup):
    import labeling_notification
    import ui_localization
    import training_job_ui as ui
    import training_ui
    state = capacity()["state"]
    now = time.monotonic()
    if state in ("PROTECTED", "CRITICAL"):
        # Stop existing growth-producing jobs without closing their managers.
        ui.jobs.stop()
        ui.evaluations.stop()
        ui.acquisition.cancel()
    if AUTO and RETENTION and (last_cleanup is None or now - last_cleanup >= 86400):
        try:
            with ui.exclusive_start(), training_ui.LOCK:
                if ui.other_model_work() or EXPORT_ACTIVE is not None:
                    raise RuntimeError("Storage cleanup busy")
                execute(preview()["revision"])
            last_cleanup = now
        except (OSError, ValueError, RuntimeError):
            LOG.warning("Automatic cleanup deferred")
            # Retry later, but do not flood logs for corrupted metadata.
            last_cleanup = now - 86400 + 300
    state = capacity()["state"]
    token = os.getenv("SUPERVISOR_TOKEN")
    language = ui_localization.selected() or "hu"
    if token and (last_notice is None or state != last_notice[0] or
                  (state != "NORMAL" and (len(last_notice) < 3 or last_notice[2] != language)) or
                  (state != "NORMAL" and now - last_notice[1] >= 86400)):
        messages = ui_localization.notification_words(language)
        try:
            if state == "NORMAL" and last_notice is None:
                labeling_notification._send(token, "dismiss", {"notification_id": "liora_speakerid_storage"})
            else:
                labeling_notification._send(token, "create", {"notification_id": "liora_speakerid_storage",
                    "title": "LIORA SpeakerID – " + messages[state + "_title"], "message": messages[state]})
            last_notice = (state, now, language)
        except Exception:
            LOG.warning("Storage notification unavailable")
    return last_notice, last_cleanup


async def monitor():
    if not ENABLED:
        return
    notice = auto = None
    while True:
        try:
            notice, auto = await asyncio.to_thread(monitor_step, notice, auto)
        except Exception:
            LOG.warning("Storage monitor unavailable")
        await asyncio.sleep(10)
