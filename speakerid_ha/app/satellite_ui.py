"""Ingress-only satellite discovery and permission management."""
from __future__ import annotations

from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

import device_policy

router = APIRouter(tags=["SpeakerID satellites"])


class PermissionUpdate(BaseModel):
    entity_id: str
    device_id: str
    enabled: bool


@router.get("/api/satellites")
def satellites():
    try:
        found = device_policy.discover_satellites()
    except Exception as exc:
        # Keep the working collector running even when Core is restarting.
        return {"satellites": [], "permissions": device_policy.entries(),
                "discovery_error": str(exc)}
    return {"satellites": found, "permissions": device_policy.entries(), "discovery_error": None}


@router.post("/api/satellites/permission")
def permission(update: PermissionUpdate):
    try:
        found = device_policy.discover_satellites()
        return device_policy.set_permission(update.entity_id, update.device_id, update.enabled, found)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(503, "HA satellite discovery is unavailable; no permission changes saved") from exc


@router.get("/satellites", response_class=HTMLResponse)
def satellites_page():
    return HTMLResponse((Path(__file__).parent / "satellites.html").read_text(encoding="utf-8"))
