"""Offline tests: valid download, rejected hash, existing model preservation."""
import hashlib
import io
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
import model_acquisition as m
import model_descriptor as descriptor

def test():
    assert m.URL == descriptor.LEGACY_URL
    assert m.EXPECTED == descriptor.LEGACY_SHA
    payload = b"test-model"
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder)/"model.onnx"
        with patch.object(m, "MODEL_DIR", target.parent), patch.object(m, "EXPECTED", hashlib.sha256(payload).hexdigest()), patch.object(m, "urlopen", side_effect=lambda *a, **k: io.BytesIO(payload)):
            m.acquire(target, threading.Event())
            assert target.read_bytes() == payload
            target.write_bytes(b"existing")
            m.acquire(target, threading.Event())
            assert target.read_bytes() == b"existing"
            target.unlink()
            with patch.object(m, "EXPECTED", "invalid"):
                m.acquire(target, threading.Event())
                assert not target.exists()
                assert not list(target.parent.iterdir())
                assert m.state == "RETRY_PENDING"
                assert m.last_check["observed_sha256"] == hashlib.sha256(payload).hexdigest()
                assert m.last_check["expected_sha256"] == "invalid"
                assert m.last_check["observed_model_id"] is None
                with patch.object(descriptor, "identify_digest", return_value={"id": descriptor.CORRECTED_ID}):
                    m.acquire(target, threading.Event())
                    assert m.last_check["observed_model_id"] == descriptor.CORRECTED_ID
                    assert not target.exists()
                    assert not list(target.parent.iterdir())
            stop = threading.Event()
            stop.set()
            m.acquire(target, stop)
            assert not target.exists()
            assert not list(target.parent.iterdir())
    print("MODEL ACQUISITION PASS")

if __name__ == "__main__":
    test()

