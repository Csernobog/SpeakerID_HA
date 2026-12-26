"""Portable subprocess lifecycle tests; no native model or live app data."""
import json
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

import model_descriptor as md
import training_jobs as tj

WORKER = """
import json, sys, time
from pathlib import Path
root, mid, run = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
path = root / 'models' / mid / 'training_runs' / run / 'manifest.json'
path.parent.mkdir(parents=True)
data = dict(state='TRAINING', model_id=mid, run_id=run)
path.write_text(json.dumps(data))
print('Processed 2/3; cache hits 1', flush=True)
while not (root / 'finish').exists():
    time.sleep(.02)
data['state'] = 'CANDIDATE'
path.write_text(json.dumps(data))
"""


def until(predicate):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(.025)
    raise AssertionError("Training worker did not reach expected state")


def test():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        model = root / "source.onnx"
        model.write_bytes(b"fixture")
        catalog = md.catalog()
        catalog[md.LEGACY_ID].update(sha256=md.sha256_file(model), size_bytes=model.stat().st_size)
        desc = root / "model_descriptor.json"
        with patch.object(md, "_CATALOG", catalog):
            md.initialize(desc, model, root / "missing")
            md.stage_model(desc, model, md.sha256_file(model))
            original = desc.read_bytes()
            jobs = tj.TrainingJobs(root)
            assert jobs.status()["job"]["state"] == "IDLE"

            def command(job, holdout):
                return [sys.executable, "-c", WORKER, str(root), job["model_id"], job["run_id"]]

            with patch.object(jobs, "_command", side_effect=command):
                try:
                    job = jobs.start(md.LEGACY_ID)
                    assert job["state"] == "RUNNING"
                    try:
                        jobs.start(md.LEGACY_ID)
                        raise AssertionError("Concurrent job allowed")
                    except RuntimeError:
                        pass
                    until(lambda: jobs.status()["progress"] is not None)
                    assert jobs.status()["progress"] == {"processed": 2, "total": 3, "cache_hits": 1}
                    (root / "finish").touch()
                    until(lambda: jobs.status()["job"]["state"] == "CANDIDATE")
                    assert jobs.status()["job"]["run_id"] == job["run_id"]
                    (root / "finish").unlink()

                    cancelled = jobs.start(md.LEGACY_ID)
                    until(lambda: jobs.status()["progress"] is not None)
                    assert jobs.stop()
                    until(lambda: jobs.status()["job"]["state"] == "CANCELLED")
                    manifest = json.loads(jobs._manifest(cancelled).read_text())
                    assert manifest["state"] == "CANCELLED"

                    interrupted = jobs.start(md.LEGACY_ID)
                    until(lambda: jobs.status()["progress"] is not None)
                    jobs.shutdown()
                    until(lambda: jobs.status()["job"]["state"] == "INTERRUPTED")
                    assert json.loads(jobs._manifest(interrupted).read_text())["state"] == "INTERRUPTED"
                    try:
                        jobs.start(md.LEGACY_ID)
                        raise AssertionError("Start accepted during shutdown")
                    except RuntimeError:
                        pass
                finally:
                    jobs.shutdown()
            # Simulate persisted RUNNING after unexpected process termination.
            stale = dict(interrupted, state="RUNNING")
            jobs._write(stale)
            manifest = jobs._manifest(stale)
            data = json.loads(manifest.read_text())
            data["state"] = "TRAINING"
            manifest.write_text(json.dumps(data))
            recovered = tj.TrainingJobs(root)
            recovered.recover()
            assert recovered.status()["job"]["state"] == "INTERRUPTED"
            assert json.loads(manifest.read_text())["state"] == "INTERRUPTED"
            assert desc.read_bytes() == original
    print("TRAINING JOBS PASS")


if __name__ == "__main__":
    test()
