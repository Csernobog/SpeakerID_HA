"""Ingress-only SpeakerID control panel: never mount on the public ESP32 collector."""
from __future__ import annotations

import json
import os
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
import lifecycle
import speaker_service
from training_ui import router as training_router
from satellite_ui import router as satellite_router
import training_job_ui

app = FastAPI(title="LIORA SpeakerID - HA Ingress", lifespan=training_job_ui.lifespan)
app.include_router(training_job_ui.router)
app.include_router(training_router)
app.include_router(satellite_router)
from family_ui import router as family_router
app.include_router(family_router)
from storage_ui import router as storage_router
app.include_router(storage_router)
STATUS_FILE = Path(os.getenv("SPEAKER_STATUS_FILE", "/data/status/last_recognition.json"))
SUPERVISOR_PROXY = "172.30.32.2"


def normalize_ingress_path(path: str) -> str:
    """Normalize double leading slashes produced by some Supervisor Ingress entries.

    Rewrite only the internal ASGI request scope, never redirect the browser:
    redirecting to / would discard the HA /api/hassio_ingress/<token>/ prefix.
    """
    if path.startswith("//"):
        return "/" + path.lstrip("/")
    return path


@app.middleware("http")
async def require_ingress(request: Request, call_next):
    # A browser must access these endpoints through HA Supervisor Ingress,
    # never by using the ESP32 collector's unauthenticated LAN port.
    if not request.client or request.client.host != SUPERVISOR_PROXY:
        return JSONResponse({"detail": "Ingress access required"}, status_code=403)
    original_path = request.scope.get("path", "/")
    path = normalize_ingress_path(original_path)
    if path != original_path:
        request.scope["path"] = path
        request.scope["raw_path"] = path.encode("utf-8")
    return await call_next(request)

from revamp_ui import router as revamp_router
app.include_router(revamp_router)

@app.get("/", response_class=HTMLResponse)
def index():
    return HTMLResponse(Path(__file__).with_name("ui").joinpath("shell.html").read_text(encoding="utf-8"), headers={"Cache-Control": "no-cache"})

@app.get("/api/app-health")
def app_health():
    import speakerid_storage
    return speakerid_storage.capacity()

@app.get("/api/status")
def status():
    latest = getattr(speaker_service.app.state, "last_recognition", None)
    if latest is not None:
        return latest
    try:
        return json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "no recognition yet", "speaker_id": None}


@app.get("/api/lifecycle")
def lifecycle_status():
    return lifecycle.snapshot(speaker_service.health())

