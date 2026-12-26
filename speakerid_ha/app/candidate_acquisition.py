"""Explicit, isolated model installation. No recognition reload or activation."""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path
import tempfile
import threading
from urllib.request import urlopen

import speakerid_storage as storage
import model_descriptor as models

LOG = logging.getLogger(__name__)


class CandidateAcquisition:
    def __init__(self, descriptor):
        self.descriptor = Path(descriptor)
        self.lock = threading.RLock()
        self.worker = None
        self.stop_event = threading.Event()
        self.closing = False
        self.job = {"state": "IDLE"}

    def status(self):
        with self.lock:
            return dict(self.job)

    def start(self, model_id):
        catalog = models.catalog()
        if model_id not in catalog:
            raise ValueError("Unknown model ID")
        with self.lock:
            if self.closing or self.worker is not None:
                raise RuntimeError("Model acquisition busy or shutting down")
            # Refuse a missing or corrupted registry, rather than reset it.
            models.load(self.descriptor)
            expected = catalog[model_id]
            self.stop_event.clear()
            self.job = {"state": "DOWNLOADING", "model_id": model_id,
                        "expected_sha256": expected["sha256"],
                        "total_bytes": expected["size_bytes"], "received_bytes": 0}
            self.worker = threading.Thread(target=self._download,
                                           args=(expected,), daemon=True)
            self.worker.start()
            return dict(self.job)

    def _check_stop(self):
        if self.stop_event.is_set():
            raise InterruptedError("Model acquisition cancelled")

    def _download(self, model):
        target = models.model_paths(self.descriptor.parent, model["id"])["model"]
        temp = None
        try:
            self._check_stop()
            if target.exists():
                # No network or overwrite when a managed file already exists.
                source = target
                observed = models.sha256_file(source)
                received = source.stat().st_size
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                # Remove leftovers from a killed earlier download, only in this
                # managed directory and only with this worker's private prefix.
                for stale in target.parent.glob(".candidate-download-*"):
                    if stale.is_file():
                        stale.unlink()
                digest = hashlib.sha256()
                received = 0
                with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".candidate-download-",
                                                 delete=False) as out:
                    temp = Path(out.name)
                    with urlopen(model["source_url"], timeout=5) as response:
                        read = getattr(response, "read1", response.read)
                        while True:
                            self._check_stop()
                            chunk = read(65536)
                            if not chunk:
                                break
                            received += len(chunk)
                            if received > 128 * 1024 * 1024:
                                raise ValueError("Model exceeds download size limit")
                            digest.update(chunk)
                            storage.require_space(len(chunk))
                            out.write(chunk)
                            with self.lock:
                                self.job["received_bytes"] = received
                    out.flush()
                    os.fsync(out.fileno())
                observed = digest.hexdigest()
                source = temp
            known = models.identify_digest(observed)
            with self.lock:
                self.job.update(observed_sha256=observed,
                                observed_model_id=known["id"] if known else None,
                                received_bytes=received)
                self._check_stop()
                if observed != model["sha256"] or received != model["size_bytes"]:
                    raise ValueError("Model SHA256 or size mismatch")
                # The verified file and its registry entry are published only
                # here. stage_model never selects or replaces active profiles.
                models.stage_model(self.descriptor, source, observed)
                self.job["state"] = "INSTALLED"
        except InterruptedError:
            with self.lock:
                self.job["state"] = "CANCELLED"
        except Exception as exc:
            LOG.warning("Candidate acquisition failed (%s): %s", model["id"], exc)
            with self.lock:
                self.job.update(state="CANCELLED" if self.stop_event.is_set() else "FAILED",
                                error="Model verification or download failed")
        finally:
            try:
                if temp is not None:
                    temp.unlink(missing_ok=True)
            except OSError as exc:
                LOG.warning("Cannot clean up candidate temporary file: %s", exc)
            finally:
                with self.lock:
                    self.worker = None

    def cancel(self):
        with self.lock:
            if self.job["state"] != "DOWNLOADING":
                return False
            self.stop_event.set()
            return True

    def recover(self):
        with self.lock:
            if self.worker is not None:
                raise RuntimeError("Model acquisition still running")
            self.closing = False
            self.job = {"state": "IDLE"}

    def shutdown(self):
        with self.lock:
            self.closing = True
            self.stop_event.set()
            worker = self.worker
        if worker is not None:
            # No late commit: the stop flag is checked under the same lock as
            # installation. If DNS/network hangs, do not block service shutdown.
            worker.join(timeout=6)
