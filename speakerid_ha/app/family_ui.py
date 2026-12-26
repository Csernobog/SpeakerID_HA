from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
import family_descriptor as family
from speaker_service import refresh_family_publication

router = APIRouter(tags=["Family Descriptor"])

class PersonRequest(BaseModel):
    id: str
    display_name: str
    aliases: list[str] = []

@router.get("/family", response_class=HTMLResponse)
def page():
    return HTMLResponse((Path(__file__).parent / "family.html").read_text(encoding="utf-8"))

@router.get("/api/family")
def get_family():
    return family.load()

@router.post("/api/family")
def create(body: PersonRequest):
    return change(body, True)

@router.put("/api/family")
def update(body: PersonRequest):
    return change(body, False)

def change(body, create):
    try:
        result = family.upsert(body.id, body.display_name, body.aliases, create)
        refresh_family_publication()
        return result
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# All routes below inherit the existing Ingress-only security boundary.
from pydantic import StrictBool, StrictStr
import family_preferences as preferences


class StandaloneAccessRequest(BaseModel):
    enabled: StrictBool


@router.put("/api/family/standalone")
def set_standalone_access(body: StandaloneAccessRequest):
    try:
        enabled = family.set_standalone_ha_access(body.enabled)
        return {"enabled": enabled, "mqtt_queued": refresh_family_publication()}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class DefinitionRequest(BaseModel):
    id: str
    label: str
    description: str = ""
    notes: str = ""
    kind: str
    domain: str = ""
    publish: StrictBool = False


class AssignmentRequest(BaseModel):
    person_id: str
    preference_id: str
    value: StrictStr | None
    note: str = ""
    shared_with_family: StrictBool = False


class DeletionRequest(BaseModel):
    revision: str
    confirmed: StrictBool


def change_definition(body, create):
    try:
        result = preferences.upsert_definition(body.id, body.label, body.description, body.notes,
                                             body.kind, body.domain, body.publish, create)
        refresh_family_publication()
        return result
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/api/family/preferences")
def create_definition(body: DefinitionRequest):
    return change_definition(body, True)


@router.put("/api/family/preferences")
def edit_definition(body: DefinitionRequest):
    return change_definition(body, False)


@router.get("/api/family/preferences/{key}/delete-preview")
def preview_definition(key: str):
    try:
        return preferences.deletion_preview(key)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/api/family/preferences/{key}/delete")
def delete_definition(key: str, body: DeletionRequest):
    try:
        result = preferences.delete_definition(key, body.revision, body.confirmed)
        refresh_family_publication()
        return result
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.put("/api/family/assignment")
def set_assignment(body: AssignmentRequest):
    try:
        result = preferences.assignment(body.person_id, body.preference_id, body.value,
                                      body.note, body.shared_with_family, preferences.discover_targets)
        refresh_family_publication()
        return result
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(503, "HA target discovery or storage unavailable; no changes saved") from exc


@router.get("/api/family/targets/{kind}")
def targets(kind: str):
    if kind not in ("entity", "area"):
        raise HTTPException(422, "Invalid target kind")
    try:
        return preferences.discover_targets(kind)
    except Exception as exc:
        raise HTTPException(503, "HA target discovery unavailable") from exc

# Deletion is deliberately conservative: no destructive WAV/model operations,
# no reuse of a retired stable identity, and no removal while any model work runs.
def _person_blockers(id):
    import json
    import training_ui
    import training_job_ui
    import speaker_service
    blockers = []
    if training_job_ui.other_model_work() or training_job_ui.activation_busy.is_set():
        blockers.append("Model operation is active")
    if speaker_service.health().get("speakers") and id in speaker_service.health()["speakers"]:
        blockers.append("Person is in the active recognition profile")
    label_path = training_ui.LABEL_FILE
    if label_path.exists():
        labels = json.loads(label_path.read_text(encoding="utf-8"))
        if not isinstance(labels, dict):
            raise ValueError("Invalid labels database")
        if any(id in (v.get("label"), v.get("speaker_id")) for v in labels.values()):
            blockers.append("Person has labeled samples; relabel explicitly before deleting")
    root = training_job_ui.descriptor.parent
    paths = list((root / "models").rglob("profiles.json"))
    paths.extend((root / "models").glob("*/training_runs/*/manifest.json"))
    paths.extend((root / "comparison_plans").glob("*.json"))
    if speaker_service.PROFILES.exists():
        paths.append(speaker_service.PROFILES)
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Invalid historical training metadata")
        if (id in data.get("speakers", {}) or id in data.get("profile_speakers", [])
                or any(row.get("label") == id for key in ("training_samples", "holdout_samples") for row in data.get(key, []))):
            blockers.append("Person is referenced by stored profiles or training history")
            break
    return blockers


def _person_delete_action(id, body=None):
    import training_ui
    import training_job_ui
    import speakerid_storage
    try:
        with training_job_ui.exclusive_start(), training_ui.LOCK, family.LOCK:
            blockers = _person_blockers(id)
            if body is None:
                return family.person_delete_preview(id, blockers)
            speakerid_storage.require_space(8192)
            result = family.delete_person(id, body.revision, body.confirmed, blockers)
            refresh_family_publication()
            return result
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    except (RuntimeError, OSError) as exc:
        raise HTTPException(409, "Person deletion unavailable: model work or storage") from exc


@router.get("/api/family/person/{id}/delete-preview")
def preview_person(id: str):
    return _person_delete_action(id)


@router.post("/api/family/person/{id}/delete")
def delete_person(id: str, body: DeletionRequest):
    return _person_delete_action(id, body)
