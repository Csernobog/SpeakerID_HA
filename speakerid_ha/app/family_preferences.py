"""Dynamic preference catalog and assignments, stored atomically with the family."""
import hashlib
import json
import re
from urllib.request import Request, urlopen
import os

import family_descriptor as family

KEY = re.compile(r"[a-z][a-z0-9_]{0,63}")
ENTITY = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
AREA = re.compile(r"[a-z0-9_][a-z0-9_-]{0,127}")
STRING_MAX_LENGTH = 2048
STRING_INVALID = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]")


def catalog(data):
    definitions = data.setdefault("preference_definitions", {})
    retired = data.setdefault("retired_preference_ids", [])
    if not isinstance(definitions, dict) or not isinstance(retired, list):
        raise ValueError("Invalid preference catalog")
    return definitions, retired


def text(value, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError("Invalid preference text")
    return value.strip()


def definition(key, label, description, notes, kind, domain, publish):
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise ValueError("Invalid preference ID")
    if kind not in ("entity", "area", "string") or not isinstance(domain, str):
        raise ValueError("Invalid target kind/domain")
    if domain and (kind != "entity" or not KEY.fullmatch(domain)):
        raise ValueError("Invalid entity domain")
    if type(publish) is not bool:
        raise ValueError("Invalid publication setting")
    return {"id": key, "label": text(label, 120, True), "description": text(description, 1000),
            "notes": text(notes, 1000), "kind": kind, "domain": domain,
            "publish": publish}


def upsert_definition(key, label, description, notes, kind, domain, publish, create):
    new = definition(key, label, description, notes, kind, domain, publish)
    with family.LOCK:
        data = family.load()
        definitions, retired = catalog(data)
        existing = definitions.get(key)
        if create:
            if (key in definitions or key in retired
                    or any(key in p.get("preferences", {}) for p in data["persons"])):
                raise ValueError("Preference ID already used or reserved by existing metadata")
            definitions[key] = new
        else:
            if existing is None:
                raise ValueError("Preference not found")
            if (existing["kind"], existing["domain"]) != (kind, domain):
                raise ValueError("Target kind and domain cannot change after creation")
            existing.update(new)
        family.save(data)
        return definitions[key]


def _person(data, person_id):
    existing = next((p for p in data["persons"] if p["id"] == person_id), None)
    if existing is None:
        raise ValueError("Person not found")
    prefs = existing.setdefault("preferences", {})
    if not isinstance(prefs, dict):
        raise ValueError("Invalid person preferences")
    return prefs


def valid_target(spec, value):
    if not isinstance(value, str):
        return False
    if spec["kind"] == "string":
        # Opaque single-line user text; preserve the exact value, not a HA ID.
        return (len(value) <= STRING_MAX_LENGTH and bool(value.strip())
                and STRING_INVALID.search(value) is None)
    if len(value) > 255:
        return False
    if spec["kind"] == "area":
        return bool(AREA.fullmatch(value))
    if spec["kind"] == "entity":
        return bool(ENTITY.fullmatch(value)) and (not spec["domain"] or value.split(".")[0] == spec["domain"])
    return False


def assignment(person_id, key, value, note, shared_with_family, discover):
    note = text(note, 1000)
    if type(shared_with_family) is not bool:
        raise ValueError("Invalid sharing setting")
    with family.LOCK:
        data = family.load()
        definitions, _ = catalog(data)
        if key not in definitions:
            raise ValueError("Preference not found")
        spec = definitions[key]
        prefs = _person(data, person_id)
        if value is None:
            prefs.pop(key, None)
            family.save(data)
            return None
        if not valid_target(spec, value):
            if spec["kind"] == "string":
                raise ValueError(f"String must be non-blank, single-line text up to {STRING_MAX_LENGTH} characters")
            raise ValueError("Target does not match preference type/domain")
        previous = prefs.get(key)
        # Preserve a still-assigned target through HA downtime or rename;
        # new assignments must be selected from current discovery.
        if spec["kind"] != "string" and (not isinstance(previous, dict) or previous.get("value") != value):
            targets = discover(spec["kind"])
            if value not in {target["id"] for target in targets}:
                raise ValueError("Target not found in current HA discovery")
        updated = dict(previous) if isinstance(previous, dict) else {}
        updated.update(value=value, note=note, shared_with_family=shared_with_family)
        prefs[key] = updated
        family.save(data)
        return updated


def _preview(data, key):
    definitions, _ = catalog(data)
    if key not in definitions:
        raise ValueError("Preference not found")
    affected = [{"id": p["id"], "display_name": p["display_name"]}
                for p in data["persons"] if key in p.get("preferences", {})]
    # Bind confirmation to exact definition and affected assignments, not just count.
    snapshot = [definitions[key], [(p["id"], p["preferences"][key])
                for p in data["persons"] if key in p.get("preferences", {})]]
    revision = hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return {"id": key, "affected": affected, "revision": revision}


def deletion_preview(key):
    with family.LOCK:
        return _preview(family.load(), key)


def delete_definition(key, revision, confirmed):
    with family.LOCK:
        data = family.load()
        preview = _preview(data, key)
        if confirmed is not True or revision != preview["revision"]:
            raise ValueError("Deletion requires a current preview and explicit confirmation")
        definitions, retired = catalog(data)
        del definitions[key]
        retired.append(key)
        for p in data["persons"]:
            p.get("preferences", {}).pop(key, None)
        family.save(data)
        return {"deleted": key, "affected": len(preview["affected"])}


def _ha(path, body=None):
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise RuntimeError("HA discovery unavailable")
    req = Request("http://supervisor/core/api/" + path,
                  data=json.dumps(body).encode() if body is not None else None,
                  headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urlopen(req, timeout=8) as response:
        return json.load(response)


def discover_targets(kind):
    if kind == "entity":
        raw = _ha("states")
        if not isinstance(raw, list):
            raise RuntimeError("Invalid HA discovery response")
        result = []
        for state in raw:
            if not isinstance(state, dict):
                continue
            entity = state.get("entity_id")
            if isinstance(entity, str) and ENTITY.fullmatch(entity):
                attrs = state.get("attributes") or {}
                name = attrs.get("friendly_name", entity) if isinstance(attrs, dict) else entity
                result.append({"id": entity, "name": str(name)[:120],
                               "unavailable": state.get("state") in ("unavailable", "unknown")})
    elif kind == "area":
        # REST template returns only stable area IDs and display names.
        raw = _ha("template", {"template": "{% set ns = namespace(items=[]) %}{% for a in areas() %}{% set ns.items = ns.items + [{'id': a, 'name': area_name(a)}] %}{% endfor %}{{ ns.items | to_json }}"})
        if not isinstance(raw, list):
            raise RuntimeError("Invalid HA area discovery response")
        result = [{"id": a["id"], "name": str(a.get("name") or a["id"])[:120]}
                  for a in raw if isinstance(a, dict) and isinstance(a.get("id"), str) and AREA.fullmatch(a["id"])]
    else:
        raise ValueError("Invalid target kind")
    return sorted(result, key=lambda a: (a["name"].casefold(), a["id"]))
