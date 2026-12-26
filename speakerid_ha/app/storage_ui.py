"""Ingress-only storage management. No public collector endpoints."""
from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, StrictBool
from starlette.background import BackgroundTask

import speakerid_storage as storage
import training_job_ui as jobs
import training_ui

router = APIRouter(tags=["Storage"])


@router.get("/storage", response_class=HTMLResponse)
def page():
    return HTMLResponse(Path(__file__).with_name("storage.html").read_text(encoding="utf-8"))


@router.get("/api/storage")
def status():
    try:
        with training_ui.LOCK:
            return storage.preview()
    except (OSError, ValueError, KeyError, TypeError):
        return {**storage.capacity(), "error": "Sample metadata unavailable; cleanup blocked"}


class CleanupRequest(BaseModel):
    revision: str
    confirmed: StrictBool


@router.post("/api/storage/cleanup")
def clean(body: CleanupRequest):
    if not body.confirmed:
        raise HTTPException(422, "Explicit confirmation required")
    try:
        with jobs.exclusive_start(), training_ui.LOCK:
            if jobs.other_model_work() or storage.EXPORT_ACTIVE is not None:
                raise RuntimeError("Training, evaluation or export is active")
            return storage.execute(body.revision)
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(409, "Preview changed or sample metadata invalid; no new cleanup approved") from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(503, "Storage unavailable") from exc


@router.post("/api/storage/export")
def dataset_export():
    try:
        with jobs.exclusive_start(), training_ui.LOCK:
            if jobs.other_model_work():
                raise RuntimeError("Model operation active")
            path = storage.make_export()
    except (RuntimeError, ValueError, OSError, TypeError, KeyError) as exc:
        raise HTTPException(409, "Dataset export unavailable: check storage and sample metadata") from exc

    def chunks():
        try:
            with path.open("rb") as stream:
                while data := stream.read(65536):
                    yield data
        finally:
            storage.finish_export(path)
    return StreamingResponse(chunks(), media_type="application/zip",
                             headers={"Content-Disposition": "attachment; filename=speakerid-dataset.zip",
                                      "Cache-Control": "no-store", "Content-Length": str(path.stat().st_size)},
                             background=BackgroundTask(storage.finish_export, path))
