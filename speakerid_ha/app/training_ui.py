"""MWW Capture v1: review/listen/label UI for WAV samples.

Mount in existing FastAPI collector:
    from training_ui import router as training_router
    app.include_router(training_router)

The caller's current working directory should be the collector's project folder,
or set MWW_SAMPLE_DIR and MWW_LABEL_FILE environment variables explicitly.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from threading import RLock
import family_descriptor as family
import json
import os
import re

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

router = APIRouter(tags=["MWW training"])

BASE_DIR = Path(__file__).resolve().parent
SAMPLE_DIR = Path(os.getenv("MWW_TRAINING_SAMPLE_DIR", os.getenv("MWW_SAMPLE_DIR", str(BASE_DIR / "samples" / "pending")))).resolve()
LABEL_FILE = Path(os.getenv("MWW_LABEL_FILE", str(BASE_DIR / "samples" / "labels.json"))).resolve()
LOCK = RLock()
SYSTEM_LABELS = {"UNKNOWN", "FALSE_TRIGGER"}


class LabelRequest(BaseModel):
    label: str
    note: str = ""


def _files() -> dict[str, Path]:
    """Only WAVs under the configured pending folder; never trust a URL as a path."""
    result = {}
    if not SAMPLE_DIR.exists():
        return result
    for f in SAMPLE_DIR.rglob("*.wav"):
        p = f.resolve()
        if not p.is_file() or not p.is_relative_to(SAMPLE_DIR):
            continue
        relative = p.relative_to(SAMPLE_DIR).as_posix()
        sample_id = sha256(relative.encode("utf-8")).hexdigest()[:20]
        result[sample_id] = p
    return result


def _load() -> dict:
    if not LABEL_FILE.exists():
        return {}
    try:
        data = json.loads(LABEL_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError) as e:
        raise HTTPException(500, f"Cannot read label database: {e}")


def _save(data: dict) -> None:
    LABEL_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = LABEL_FILE.with_name(LABEL_FILE.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, LABEL_FILE)


def _sample(sample_id: str) -> Path:
    path = _files().get(sample_id)
    if path is None:
        raise HTTPException(404, "Sample not found")
    return path


@router.get("/training", response_class=HTMLResponse)
def training_page():
    return HTMLResponse((BASE_DIR / "training.html").read_text(encoding="utf-8"), headers={"Cache-Control": "no-cache"})


@router.get("/api/training/samples")
def list_samples():
    with LOCK:
        labels = _load()
        files = _files()
        items = []
        for sample_id, path in files.items():
            stat = path.stat()
            entry = labels.get(sample_id, {})
            items.append({
                "id": sample_id,
                "file": path.relative_to(SAMPLE_DIR).as_posix(),
                "size_bytes": stat.st_size,
                "created_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                "label": entry.get("label"),
                "speaker_id": entry.get("speaker_id"),
                "note": entry.get("note", ""),
                "labeled_at": entry.get("labeled_at"),
                "audio_url": f"api/training/audio/{sample_id}",
            })
    items.sort(key=lambda x: x["created_at"], reverse=True)
    return {"samples": items, "count": len(items)}


@router.get("/api/training/audio/{sample_id}")
def play_sample(sample_id: str):
    return FileResponse(_sample(sample_id), media_type="audio/wav", filename="sample.wav", content_disposition_type="inline")


@router.post("/api/training/label/{sample_id}")
def label_sample(sample_id: str, body: LabelRequest):
    if len(body.note) > 500:
        raise HTTPException(422, "Note too long (max 500 characters)")
    with LOCK:
        if body.label not in family.ids() | SYSTEM_LABELS:
            raise HTTPException(422, "Unknown label")
        path = _sample(sample_id)
        labels = _load()
        existing = labels.get(sample_id, {})
        # Generate a non-biometric sequential placeholder, NOT a voice-cluster identity.
        speaker_id = None
        if body.label == "UNKNOWN":
            speaker_id = existing.get("speaker_id") if existing.get("label") == "UNKNOWN" else None
            if not speaker_id:
                numbers = [int(v[8:]) for v in (x.get("speaker_id") or "" for x in labels.values())
                           if re.fullmatch(r"UNKNOWN_\d+", v)]
                speaker_id = f"UNKNOWN_{max(numbers, default=0) + 1:04d}"
        elif body.label not in SYSTEM_LABELS:
            speaker_id = body.label
        labels[sample_id] = {
            "file": path.relative_to(SAMPLE_DIR).as_posix(),
            "label": body.label,
            "speaker_id": speaker_id,
            "note": body.note.strip(),
            "labeled_at": datetime.now(timezone.utc).isoformat(),
        }
        _save(labels)
        return {"status": "ok", "id": sample_id, **labels[sample_id]}


@router.delete("/api/training/label/{sample_id}")
def clear_label(sample_id: str):
    with LOCK:
        _sample(sample_id)
        labels = _load()
        labels.pop(sample_id, None)
        _save(labels)
    return {"status": "ok", "id": sample_id}
