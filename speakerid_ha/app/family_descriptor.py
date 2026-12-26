"""Persistent person registry; existing speaker IDs are immutable."""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from threading import RLock

FILE = Path(os.getenv("SPEAKER_FAMILY_FILE", "/data/family_descriptor.json"))
LOCK = RLock()
RESERVED = {"UNKNOWN", "FALSE_TRIGGER", "ALL", "PENDING"}

def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Z][A-Z0-9_-]{0,47}", value) and value not in RESERVED and not value.startswith("UNKNOWN_")

def person(id, display_name, aliases):
    if not valid_id(id):
        raise ValueError("Invalid or reserved person ID")
    if not isinstance(display_name, str) or not display_name.strip() or len(display_name) > 120:
        raise ValueError("Invalid display name")
    if not isinstance(aliases, list) or len(aliases) > 30 or any(not isinstance(a, str) or not a.strip() or len(a)>120 for a in aliases):
        raise ValueError("Invalid aliases")
    return {"id": id, "display_name": display_name.strip(), "aliases": list(dict.fromkeys(a.strip() for a in aliases)), "speaker_id": {"enabled": True}, "preferences": {}}

def load(path=None):
    data = json.loads(Path(path or FILE).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("persons"), list):
        raise ValueError("Invalid family descriptor")
    seen = set()
    for p in data["persons"]:
        person(p["id"], p["display_name"], p["aliases"])
        if p["id"] in seen:
            raise ValueError("Duplicate person ID")
        seen.add(p["id"])
    data.setdefault("preference_definitions", {})
    data.setdefault("retired_preference_ids", [])
    data.setdefault("standalone_ha_access", False)
    data.setdefault("retired_person_ids", [])
    return data

def save(data):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=FILE.parent, prefix=".family-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(name, FILE)
    finally:
        Path(name).unlink(missing_ok=True)

def initialize(profiles, labels=None):
    with LOCK:
        if FILE.exists():
            load()
            return
        ids = []
        if Path(profiles).is_file():
            try:
                data = json.loads(Path(profiles).read_text(encoding="utf-8"))
                ids = [i for i in data.get("speakers", {}) if valid_id(i)]
            except (OSError, ValueError, TypeError, AttributeError):
                import logging
                logging.getLogger(__name__).warning("Cannot seed family from profiles; continuing without profile seed")
        if labels and Path(labels).exists():
            for e in json.loads(Path(labels).read_text(encoding="utf-8")).values():
                label = e.get("label")
                if valid_id(label) and label == e.get("speaker_id") and label not in ids:
                    ids.append(label)
        save({"schema_version": 1, "persons": [person(i, i.title(), [i.lower()]) for i in ids],
              "preference_definitions": {}, "retired_preference_ids": []})

def ids(path=None):
    return {p["id"] for p in load(path)["persons"]}

def upsert(id, display_name, aliases, create):
    with LOCK:
        data = load()
        new = person(id, display_name, aliases)
        existing = next((p for p in data["persons"] if p["id"] == id), None)
        if create and (existing is not None or id in data["retired_person_ids"]):
            raise ValueError("Person already exists")
        if not create and existing is None:
            raise ValueError("Person not found")
        if existing is None:
            data["persons"].append(new)
        else:
            existing.update(display_name=new["display_name"], aliases=new["aliases"])
        save(data)
        return new if existing is None else existing


def set_standalone_ha_access(enabled):
    if type(enabled) is not bool:
        raise ValueError("Invalid standalone HA access setting")
    with LOCK:
        data = load()
        data["standalone_ha_access"] = enabled
        save(data)
        return enabled


def person_delete_preview(id, blockers):
    with LOCK:
        data = load()
        existing = next((p for p in data["persons"] if p["id"] == id), None)
        if existing is None:
            raise ValueError("Person not found")
        digest = hashlib.sha256(json.dumps(existing, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        return {"id": id, "revision": digest, "blockers": blockers, "assignments": len(existing.get("preferences", {}))}


def delete_person(id, revision, confirmed, blockers):
    with LOCK:
        preview = person_delete_preview(id, blockers)
        if confirmed is not True or revision != preview["revision"] or blockers:
            raise ValueError("Deletion blocked or current confirmation required")
        data = load()
        data["persons"] = [p for p in data["persons"] if p["id"] != id]
        data["retired_person_ids"].append(id)
        save(data)
        return {"deleted": id}
