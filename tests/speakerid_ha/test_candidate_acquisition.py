"""Offline model selection, verification, installation and cancellation regression."""
import hashlib
import io
from pathlib import Path
import tempfile
import threading
import time
from unittest.mock import patch

import candidate_acquisition as acquisition
import model_descriptor as models


def wait(job):
    deadline = time.monotonic() + 5
    while job.worker is not None and time.monotonic() < deadline:
        time.sleep(.01)
    assert job.worker is None, "download did not finish"
    return job.status()


def test():
    legacy = b"legacy-model"
    corrected = b"corrected-model"
    catalog = models.catalog()
    for mid, content in ((models.LEGACY_ID, legacy), (models.CORRECTED_ID, corrected)):
        catalog[mid].update(sha256=hashlib.sha256(content).hexdigest(),
                            size_bytes=len(content))
    with tempfile.TemporaryDirectory() as folder, patch.object(models, "_CATALOG", catalog):
        root = Path(folder)
        descriptor = root / "model_descriptor.json"
        original, profiles = root / "legacy.onnx", root / "profiles.json"
        original.write_bytes(legacy)
        profiles.write_text('{"untouched":true}')
        models.initialize(descriptor, original, profiles)
        data = models.load(descriptor)
        data["active_bundle"] = {"reference": "keep"}
        models._save(descriptor, data)
        models.stage_model(descriptor, original, catalog[models.LEGACY_ID]["sha256"])
        baseline = descriptor.read_bytes()
        target = models.model_paths(root, models.CORRECTED_ID)["model"]
        job = acquisition.CandidateAcquisition(descriptor)
        try:
            job.start("../bad")
        except ValueError:
            pass
        else:
            raise AssertionError("unknown model accepted")

        for content, identity in ((b"unexpected", None), (legacy, models.LEGACY_ID)):
            with patch.object(acquisition, "urlopen", return_value=io.BytesIO(content)):
                job.start(models.CORRECTED_ID)
                state = wait(job)
            assert state["state"] == "FAILED", state
            assert state["observed_model_id"] == identity
            assert not target.exists() and descriptor.read_bytes() == baseline
            assert not list(target.parent.glob(".candidate-download-*"))

        with patch.object(acquisition, "urlopen", side_effect=OSError("network down")):
            job.start(models.CORRECTED_ID)
            assert wait(job)["state"] == "FAILED"
        assert descriptor.read_bytes() == baseline

        entered = threading.Event()
        release = threading.Event()

        class SlowResponse(io.BytesIO):
            def read1(self, count):
                entered.set()
                assert release.wait(5)
                return super().read1(count)

        with patch.object(acquisition, "urlopen", return_value=SlowResponse(corrected)):
            job.start(models.CORRECTED_ID)
            assert entered.wait(3)
            try:
                job.start(models.LEGACY_ID)
            except RuntimeError:
                pass
            else:
                raise AssertionError("concurrent download accepted")
            assert job.cancel()
            release.set()
            assert wait(job)["state"] == "CANCELLED"
        assert not target.exists() and descriptor.read_bytes() == baseline

        with patch.object(acquisition, "urlopen", return_value=io.BytesIO(corrected)) as fetch:
            job.start(models.CORRECTED_ID)
            assert wait(job)["state"] == "INSTALLED"
            fetch.assert_called_once_with(catalog[models.CORRECTED_ID]["source_url"], timeout=5)
        assert target.read_bytes() == corrected
        data = models.load(descriptor)
        assert set(data["installed_models"]) == {models.LEGACY_ID, models.CORRECTED_ID}
        assert data["active_bundle"] == {"reference": "keep"}
        assert original.read_bytes() == legacy and profiles.read_text() == '{"untouched":true}'
        assert not list(target.parent.glob(".candidate-download-*"))

        # Repeated request is an offline verified no-op.
        baseline = descriptor.read_bytes()
        with patch.object(acquisition, "urlopen", side_effect=AssertionError("unexpected network")):
            job.start(models.CORRECTED_ID)
            assert wait(job)["state"] == "INSTALLED"
        assert descriptor.read_bytes() == baseline
        # A conflicting managed file cannot be silently replaced or registered anew.
        target.write_bytes(b"bad")
        with patch.object(acquisition, "urlopen", side_effect=AssertionError("unexpected network")):
            job.start(models.CORRECTED_ID)
            assert wait(job)["state"] == "FAILED"
        assert target.read_bytes() == b"bad" and descriptor.read_bytes() == baseline
        # Shutdown while network is blocked, then ensure no late publication.
        target.unlink()
        entered.clear()
        release.clear()
        with patch.object(acquisition, "urlopen", return_value=SlowResponse(corrected)):
            job.start(models.CORRECTED_ID)
            assert entered.wait(3)
            shutdown = threading.Thread(target=job.shutdown)
            shutdown.start()
            assert job.stop_event.wait(3)
            release.set()
            shutdown.join(7)
            assert wait(job)["state"] == "CANCELLED"
        assert not target.exists() and descriptor.read_bytes() == baseline
        job.recover()
        assert job.status()["state"] == "IDLE"

        # Distinct writer transactions must preserve both registry entries.
        original2 = root / "corrected.onnx"
        original2.write_bytes(corrected)
        data = models.load(descriptor)
        data["installed_models"] = {}
        models._save(descriptor, data)
        errors = []
        def stage(mid, source):
            try:
                models.stage_model(descriptor, source, catalog[mid]["sha256"])
            except Exception as exc:
                errors.append(exc)
        threads = [threading.Thread(target=stage, args=(mid, source))
                   for mid, source in ((models.LEGACY_ID, original), (models.CORRECTED_ID, original2))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors, errors
        assert set(models.load(descriptor)["installed_models"]) == {models.LEGACY_ID, models.CORRECTED_ID}
    print("CANDIDATE ACQUISITION PASS")


if __name__ == "__main__":
    test()
