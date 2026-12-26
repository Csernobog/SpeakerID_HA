"""Optional background model acquisition. Never overwrite an installed model."""
import asyncio
import hashlib
import logging
import os
from pathlib import Path
import tempfile
from urllib.request import urlopen
import threading
import speakerid_storage as storage
import model_descriptor

LOG = logging.getLogger(__name__)
NAME = "3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx"
URL = model_descriptor.LEGACY_URL
EXPECTED = model_descriptor.LEGACY_SHA
MODEL_DIR = Path("/data/models")
state = "NOT_STARTED"
last_check = {}

def acquire(target, stop):
    global state, last_check
    if target.is_file():
        state = "PRESENT"
        return
    if target.parent != MODEL_DIR:
        state = "OPERATOR_MODEL_REQUIRED"
        return
    state = "DOWNLOADING"
    last_check = {}
    temp = None
    try:
        storage.require_heavy()
        digest = hashlib.sha256()
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as out:
            temp = Path(out.name)
            with urlopen(URL, timeout=5) as response:
                total = 0
                while not stop.is_set():
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > 128 * 1024 * 1024:
                        raise ValueError("Model exceeds size limit")
                    digest.update(chunk)
                    storage.require_heavy()
                    storage.require_space(len(chunk))
                    out.write(chunk)
        if stop.is_set():
            return
        observed = digest.hexdigest()
        known = model_descriptor.identify_digest(observed)
        last_check = {"expected_sha256": EXPECTED, "observed_sha256": observed,
                      "observed_model_id": known["id"] if known else None}
        if observed != EXPECTED:
            identity = known["id"] if known else "unknown"
            raise ValueError(f"Downloaded model SHA256 mismatch: expected={EXPECTED}, "
                             f"observed={observed}, identity={identity}")
        try:
            os.link(temp, target)
        except FileExistsError:
            pass
        state = "PRESENT"
    except Exception as exc:
        state = "RETRY_PENDING"
        LOG.warning("Model acquisition failed: %s", exc)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)

async def monitor(target, reload_engine):
    stop = threading.Event()
    try:
        while not target.is_file():
            await asyncio.to_thread(acquire, target, stop)
            if not target.is_file():
                await asyncio.sleep(300)
        state_present()
        await asyncio.to_thread(reload_engine)
    finally:
        stop.set()

def state_present():
    global state
    state = "PRESENT"

