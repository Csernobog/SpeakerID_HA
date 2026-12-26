"""ESP32 LAN-facing application: only PCM sample upload and health are public.

The recognizer's /identify handler is only for the in-container collector
notification, never a public API. The GUI is a separate Ingress-only listener.
"""
from contextlib import asynccontextmanager
import asyncio
import os
import logging
import labeling_notification
import model_acquisition
import speakerid_storage as storage
from fastapi import Request
from fastapi.responses import JSONResponse
from collector import app
import speaker_service

# Register only the two API routes, NOT the recognizer's entire FastAPI router.
# FastAPI's include_router() copies startup handlers and merges lifespan contexts,
# which can initialize Engine/Publisher twice and cause an MQTT client-ID collision.
app.add_api_route("/health", speaker_service.health, methods=["GET"])
app.add_api_route("/identify", speaker_service.identify, methods=["POST"])

# Initialize the recognizer exactly once via FastAPI/Starlette lifespan.
# Preserve the collector's existing lifespan rather than overriding it blindly.
# Unlike the removed FastAPI.add_event_handler(), lifespan is supported in
# the current FastAPI release deployed by HAOS.
collector_lifespan = app.router.lifespan_context


@asynccontextmanager
async def speakerid_lifespan(application):
    async with collector_lifespan(application):
        try:
            storage.startup()
        except (OSError, ValueError):
            logging.getLogger(__name__).warning("Storage startup maintenance unavailable")
        speaker_service.startup()
        reminder = asyncio.create_task(labeling_notification.monitor())
        storage_monitor = asyncio.create_task(storage.monitor())
        family_publication = asyncio.create_task(speaker_service.monitor_family_publication())
        acquisition = asyncio.create_task(model_acquisition.monitor(speaker_service.MODEL, speaker_service.reload_engine)) if speaker_service.current_runtime()[0] is None and not speaker_service.MODEL.is_file() and os.getenv("SPEAKER_AUTO_DOWNLOAD", "1") == "1" else None
        try:
            yield
        finally:
            tasks = [reminder, family_publication, storage_monitor] + ([acquisition] if acquisition else [])
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            speaker_service.shutdown()


app.router.lifespan_context = speakerid_lifespan

@app.middleware("http")
async def restrict_esp32_port(request: Request, call_next):
    path = request.url.path
    public = (request.method == "POST" and path == "/api/speaker/sample") or (
        request.method == "GET" and path == "/health"
    )
    internal = path == "/identify" and request.method == "POST" and (
        request.client is not None and request.client.host in ("127.0.0.1", "::1")
    )
    if not (public or internal):
        return JSONResponse({"detail": "Not available on sample collector port"}, status_code=404)
    return await call_next(request)

