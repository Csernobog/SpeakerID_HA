"""Minimal local-only PCM collector; saves 16 kHz/16-bit mono WAV."""
from datetime import datetime, timezone
from pathlib import Path
import os
import asyncio
import json
import logging
from hashlib import sha256
from urllib.request import Request as UrlRequest, urlopen
import re
import wave
from fastapi import FastAPI, HTTPException, Request
import device_policy
import speakerid_storage as storage

app = FastAPI(title='MWW sample collector v1')
# The original Raspberry Pi collector keeps its training routes.
# In the HA App the public ESP32 listener exposes only the upload API;
# the separate Ingress listener owns all user-facing training operations.
if os.getenv("MWW_ENABLE_TRAINING", "1") == "1":
    from training_ui import router as training_router
    app.include_router(training_router)
ROOT = Path(os.environ.get('MWW_SAMPLE_DIR', './samples')).resolve()
MAX_PCM = 16000 * 2 * 5
SPEAKER_SERVICE_URL = os.getenv('SPEAKER_SERVICE_URL', 'http://127.0.0.1:8125/identify')
LOG = logging.getLogger('mww.collector')

def safe_name(s):
    return re.sub(r'[^a-zA-Z0-9_-]', '_', s)[:48] or 'unknown'

def notify_speaker(filename: str, device: str) -> None:
    """Best-effort sidecar notification; never interfere with WAV collection."""
    payload = json.dumps({
        'sample_id': sha256(filename.encode('utf-8')).hexdigest()[:20],
        'file': filename,
        'device': device,
    }).encode('utf-8')
    req = UrlRequest(
        SPEAKER_SERVICE_URL,
        data=payload,
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    try:
        with urlopen(req, timeout=8) as response:
            response.read()
    except Exception as exc:
        LOG.warning('SpeakerID notification failed for %s: %s', filename, exc)


async def recognize_pending(name, device):
    try:
        await asyncio.to_thread(notify_speaker, name, device)
    finally:
        storage.release_pending(name)


async def recognize_temporary(name, device):
    # Same engine and payload as the normal loopback route; wait for its
    # completion (not an HTTP timeout) before unlinking the transient WAV.
    import speaker_service
    try:
        await speaker_service.identify(speaker_service.IdentifyRequest(
            sample_id=sha256(name.encode()).hexdigest()[:20], file=name,
            device=device, temporary=True))
    except Exception:
        LOG.warning("Temporary recognition failed")
    finally:
        try:
            storage.release(name)
        except OSError:
            LOG.warning("Temporary sample cleanup failed")


@app.post('/api/speaker/sample')
async def sample(request: Request):
    if request.headers.get('content-type', '').split(';')[0] != 'application/octet-stream':
        raise HTTPException(415, 'Expected raw PCM bytes')
    # Deny unauthorized devices before buffering PCM or creating a WAV file.
    raw_device = request.headers.get('x-device-id', '')
    if not device_policy.is_allowed(raw_device):
        raise HTTPException(403, "Device not enabled for this collector")
    name = raw_device
    if storage.ENABLED and (await asyncio.to_thread(storage.capacity))["state"] == "CRITICAL":
        raise HTTPException(507, "Critical storage protection")
    # Bound input memory even if a client supplies an incorrect Content-Length.
    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > MAX_PCM:
            raise HTTPException(400, "Invalid PCM length")
        chunks.extend(chunk)
    pcm = bytes(chunks)
    if not (0 < len(pcm) <= MAX_PCM) or len(pcm) % 2:
        raise HTTPException(400, 'Invalid PCM length')
    word = safe_name(request.headers.get('x-wake-word', 'unknown'))
    date = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ')
    filename = f'{date}_{name}_{word}.wav'
    if storage.ENABLED:
        import speaker_service
        try:
            temporary = await asyncio.to_thread(storage.save_sample, filename, pcm,
                                                 speaker_service.current_runtime()[0] is not None)
        except (RuntimeError, OSError):
            raise HTTPException(507, "Storage protection: sample not saved")
        except ValueError:
            raise HTTPException(422, "Invalid sample destination")
        asyncio.create_task(recognize_temporary(filename, name) if temporary
                            else recognize_pending(filename, name))
        return {"status": "ok", "filename": filename, "samples": len(pcm)//2,
                "temporary": temporary}
    folder = ROOT / 'pending'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'{date}_{name}_{word}.wav'
    with wave.open(str(path), 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(pcm)
    # The WAV is already closed; schedule recognition without delaying the ESP response.
    asyncio.create_task(asyncio.to_thread(notify_speaker, path.name, name))
    return {'status': 'ok', 'filename': path.name, 'samples': len(pcm)//2}
