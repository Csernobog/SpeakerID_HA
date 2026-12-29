"""Offline storage policy, destructive safeguards and actual transient recognition."""
import asyncio
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

from fastapi import HTTPException
from storage_manager.protection import Guard, Limits, State, MIB
import speakerid_storage as storage
import collector
import speaker_service as service
import training_ui
import training_job_ui
import web_app
import addon_app
from test_family_preferences import request


def rejects(fn, error=ValueError):
    try:
        fn()
    except error:
        return
    raise AssertionError("Expected refusal")


def name(days, device="studysat"):
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y%m%dT%H%M%S_%fZ") + f"_{device}_jarvis.wav"


def record(filename, label="PERSON_A"):
    return sha256(filename.encode()).hexdigest()[:20], {"file": filename, "label": label, "speaker_id": label}


def test():
    limits = Limits(1024*MIB, 1024*MIB)
    g = Guard(limits)
    assert g.assess(0, 4*1024*MIB) == State.NORMAL
    assert g.assess(900*MIB, 4*1024*MIB) == State.WARNING
    assert g.assess(1024*MIB, 4*1024*MIB, 1) == State.PROTECTED
    assert g.assess(0, 255*MIB) == State.CRITICAL
    assert g.assess(0, 300*MIB) == State.CRITICAL
    assert g.assess(0, 400*MIB) == State.PROTECTED
    assert g.assess(0, 1100*MIB) == State.WARNING
    assert g.assess(0, 4*1024*MIB) == State.NORMAL
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        samples = root / "samples"
        pending = samples / "pending"
        pending.mkdir(parents=True)
        labels = samples / "labels.json"
        files = [name(40), name(41), name(42), name(43), name(1), "unknown_date.wav"]
        for n in files:
            (pending / n).write_bytes(n.encode())
        labels.write_text(json.dumps(dict([record(files[1], "UNKNOWN"), record(files[2], "FALSE_TRIGGER")])))
        manifest = root / "models" / "test" / "training_runs" / "run" / "manifest.json"
        manifest.parent.mkdir(parents=True)
        sid, ref = record(files[3])
        manifest.write_text(json.dumps({"training_samples": [{"id": sid, "file": ref["file"]}], "holdout_samples": []}))
        outside = root / "outside.wav"
        outside.write_bytes(b"outside")
        (pending / name(50)).symlink_to(outside)
        disk = SimpleNamespace(free=4*1024*MIB)
        with patch.object(storage, "SAMPLES", samples), patch.object(storage, "ROOT", root), \
             patch.object(storage, "LIMITS", limits), patch.object(storage, "GUARD", Guard(limits)), \
             patch.object(storage, "ENABLED", True), patch.object(storage, "RETENTION", 30), \
             patch.object(storage, "ACTIVE", set()), patch.object(storage, "EXPORT_ACTIVE", None), \
             patch.object(storage, "LAST_REPORT", None), patch.object(storage.shutil, "disk_usage", return_value=disk), \
             patch.object(training_job_ui, "other_model_work", return_value=False), \
             patch.object(service, "SAMPLES", pending), patch.object(service, "STATUS_FILE", root / "status.json"):
            p = storage.preview()
            assert p["groups"]["protected"]["count"] == 4
            assert p["groups"]["eligible"]["count"] == 1
            assert p["groups"]["recent"]["count"] == 1
            assert request(web_app.app, "GET", "/api/storage").json()["groups"] == p["groups"]
            assert request(web_app.app, "POST", "/api/storage/cleanup",
                           {"revision": p["revision"], "confirmed": False}).status_code == 422
            assert request(web_app.app, "POST", "/api/storage/cleanup",
                           {"revision": p["revision"], "confirmed": True}, host="192.0.2.1").status_code == 403
            assert request(addon_app.app, "GET", "/api/storage", host="127.0.0.1").status_code == 404
            with patch.object(training_job_ui, "other_model_work", return_value=True):
                assert request(web_app.app, "POST", "/api/storage/cleanup",
                               {"revision": p["revision"], "confirmed": True}).status_code == 409
            # Export does not change originals; manifest supports reconstruction.
            archive = storage.make_export()
            with zipfile.ZipFile(archive) as z:
                m = json.loads(z.read("manifest.json"))
                assert len(m["files"]) == len(files)
                assert json.loads(z.read("labels.json")) == json.loads(labels.read_text())
                for row in m["files"]:
                    assert sha256(z.read("pending/" + row["name"])).hexdigest() == row["sha256"]
                    assert row["sample_id"] == sha256(row["name"].encode()).hexdigest()[:20]
            rejects(storage.make_export, RuntimeError)
            storage.finish_export(archive)
            assert not archive.exists()
            # Adding a label after preview invalidates the deletion.
            initial = labels.read_text()
            labels.write_text(json.dumps({**json.loads(initial), **dict([record(files[0])])}))
            rejects(lambda: storage.execute(p["revision"]))
            assert (pending / files[0]).exists()
            labels.write_text(initial)
            # Changing file identity/content after preview invalidates deletion.
            (pending / files[0]).write_bytes(b"changed")
            rejects(lambda: storage.execute(p["revision"]))
            p = storage.preview()
            result = request(web_app.app, "POST", "/api/storage/cleanup",
                             {"revision": p["revision"], "confirmed": True}).json()
            assert result["removed"] == 1 and not (pending / files[0]).exists()
            assert all((pending / n).exists() for n in files[1:]) and outside.read_bytes() == b"outside"
            # Malformed or missing labels / historical manifest fail closed.
            labels.write_text("[]")
            rejects(storage.preview)
            labels.unlink()
            rejects(storage.preview, FileNotFoundError)
            labels.write_text(initial)
            manifest.write_text("{}")
            rejects(storage.preview)
            manifest.write_text(json.dumps({"training_samples": [], "holdout_samples": []}))
            # Quota-only protection allows backup while physical space is sufficient.
            with patch.object(storage, "LIMITS", Limits(1, limits.reserve)), \
                 patch.object(storage, "GUARD", Guard(Limits(1, limits.reserve))):
                assert storage.capacity()["state"] == "PROTECTED"
                archive = storage.make_export()
                storage.finish_export(archive)
            # The protected branch preserves the recognition path without retaining audio.
            disk.free = 800*MIB
            assert storage.capacity()["state"] == "PROTECTED"
            rejects(storage.make_export, RuntimeError)
            rejects(lambda: storage.save_sample(name(0), b"\x00\x01", False), RuntimeError)
            payloads = []
            class Req:
                headers = {"content-type": "application/octet-stream", "x-device-id": "studysat", "x-wake-word": "jarvis"}
                async def stream(self):
                    yield b"\x01\x00" * 16000
            engine = SimpleNamespace(identify=lambda wav: {
                "speaker_id": "PERSON_A", "best_candidate": "PERSON_A", "score": .8, "margin": .2,
                "scores": {"PERSON_A": .8}, "threshold": .65, "min_margin": .05,
                "calibrated": False, "processing_ms": 10})
            async def transient():
                with patch.object(service.device_policy, "is_allowed", return_value=True), \
                     patch.object(service.device_policy, "satellite_entity_id", return_value=None), \
                     patch.object(service, "current_runtime", return_value=(engine, None)), \
                     patch.object(service.context_resolver, "automation_context", return_value={"display_name": "A", "preferences": {}}), \
                     patch.object(service.app.state, "publisher", SimpleNamespace(publish=lambda dev,p: payloads.append(p)), create=True):
                    result = await collector.sample(Req())
                    assert result["temporary"] is True
                    await asyncio.gather(*(t for t in asyncio.all_tasks() if t != asyncio.current_task()))
                    assert payloads[-1]["speaker_id"] == "PERSON_A" and not list((samples / "temporary").glob("*.wav"))
                    assert not (root / "status.json").exists()
                    with patch.object(engine, "identify", side_effect=ValueError("bad audio")):
                        assert (await collector.sample(Req()))["temporary"]
                        await asyncio.gather(*(t for t in asyncio.all_tasks() if t != asyncio.current_task()))
                    assert not list((samples / "temporary").glob("*.wav"))
                    # No more than 4 temporary WAVs, even without recognition completion.
                    names = [name(0) for _ in range(storage.MAX_TRANSIENT)]
                    for n in names:
                        assert storage.save_sample(n, b"\x01\x00", True)
                    rejects(lambda: storage.save_sample(name(0), b"\x01\x00", True), RuntimeError)
                    for n in names:
                        storage.release(n)
                    disk.free = 100*MIB
                    try:
                        await collector.sample(Req())
                    except HTTPException as e:
                        assert e.status_code == 507
                    else:
                        raise AssertionError("Critical upload accepted")
                    assert not list((samples / "temporary").glob("*.wav"))
                    disk.free = 4*1024*MIB
                    with patch.object(collector, "notify_speaker", return_value=None):
                        result = await collector.sample(Req())
                        assert not result["temporary"] and (pending / result["filename"]).exists()
                        await asyncio.gather(*(t for t in asyncio.all_tasks() if t != asyncio.current_task()))
            asyncio.run(transient())
    print("STORAGE POLICY, CLEANUP, EXPORT AND TRANSIENT RECOGNITION PASS")


if __name__ == "__main__":
    test()
