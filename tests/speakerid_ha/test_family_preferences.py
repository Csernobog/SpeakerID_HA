"""Portable persistence, API and discovery regression with no live HA."""
import asyncio
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from types import SimpleNamespace
import family_descriptor as family
import family_preferences as prefs
import addon_app
import web_app


def request(app, method, path, body=None, host="172.30.32.2"):
    """Minimal HTTP ASGI fixture without adding runtime test dependencies."""
    async def run():
        messages = []
        sent = False
        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": json.dumps(body).encode() if body is not None else b"", "more_body": False}
            await asyncio.Event().wait()
        async def send(message):
            messages.append(message)
        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
                 "http_version": "1.1", "method": method, "scheme": "http",
                 "path": path, "raw_path": path.encode(), "root_path": "",
                 "query_string": b"", "headers": [(b"content-type", b"application/json")],
                 "client": (host, 12345), "server": ("test", 8099)}
        await app(scope, receive, send)
        return SimpleNamespace(status_code=next(m["status"] for m in messages if m["type"] == "http.response.start"),
                               json=lambda: json.loads(b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")))
    return asyncio.run(run())

def rejects(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Expected validation failure")


def test():
    with tempfile.TemporaryDirectory() as folder, patch.object(family, "FILE", Path(folder) / "family.json"):
        original = {"schema_version": 1, "persons": [family.person("PERSON_A", "Speaker A", ["Alex"]),
                    family.person("PERSON_B", "Speaker B", [])], "extension": {"keep": True}}
        original["persons"][0]["preferences"]["future"] = {"private": "keep"}
        family.FILE.write_text(json.dumps(original))
        assert family.load()["preference_definitions"] == {}
        assert json.loads(family.FILE.read_text()) == original
        d = prefs.upsert_definition("calendar_entity", "Calendar", "", "private note", "entity", "calendar", True, True)
        assert not family.load()["persons"][1]["preferences"]
        rejects(lambda: prefs.upsert_definition("calendar_entity", "x", "", "", "entity", "calendar", False, True))
        rejects(lambda: prefs.upsert_definition("calendar_entity", "x", "", "", "area", "", False, False))
        rejects(lambda: prefs.upsert_definition("bad.id", "x", "", "", "entity", "", False, True))
        prefs.upsert_definition("preferred_room", "Room", "", "", "area", "", False, True)
        targets = lambda kind: [{"id": "calendar.person_a" if kind == "entity" else "study"}]
        rejects(lambda: prefs.assignment("PERSON_A", d["id"], "light.person_a", "", False, targets))
        rejects(lambda: prefs.assignment("PERSON_A", d["id"], "calendar.missing", "", False, targets))
        a = prefs.assignment("PERSON_A", d["id"], "calendar.person_a", "note", False, targets)
        assert a == {"value": "calendar.person_a", "note": "note", "shared_with_family": False}
        prefs.assignment("PERSON_B", "preferred_room", "study", "room note", True, targets)
        rejects(lambda: prefs.assignment("PERSON_B", "preferred_room", "calendar.person_a", "", False, targets))
        data = family.load()
        data["persons"][0]["preferences"][d["id"]]["future_meta"] = 42
        family.save(data)
        family.upsert("PERSON_A", "Speaker A alt", ["speaker_a"], False)
        family.initialize(Path(folder)/"missing")
        a = prefs.assignment("PERSON_A", d["id"], "calendar.person_a", "updated", True,
                             lambda kind: (_ for _ in ()).throw(RuntimeError("offline")))
        assert a["future_meta"] == 42 and a["shared_with_family"]
        before = family.load()
        preview = prefs.deletion_preview(d["id"])
        assert preview["affected"] == [{"id": "PERSON_A", "display_name": "Speaker A alt"}]
        rejects(lambda: prefs.delete_definition(d["id"], preview["revision"], False))
        assert family.load() == before
        prefs.assignment("PERSON_A", d["id"], "calendar.person_a", "changed", False, targets)
        rejects(lambda: prefs.delete_definition(d["id"], preview["revision"], True))
        prefs.delete_definition(d["id"], prefs.deletion_preview(d["id"])["revision"], True)
        assert d["id"] not in family.load()["persons"][0]["preferences"]
        assert family.load()["persons"][0]["preferences"]["future"] == {"private": "keep"}
        assert family.load()["extension"] == original["extension"]
        rejects(lambda: prefs.upsert_definition(*("calendar_entity", "Calendar", "", "", "entity", "calendar", False, True)))
        prefs.assignment("PERSON_B", "preferred_room", None, "", False, targets)
        assert "preferred_room" in family.load()["preference_definitions"]
        assert family.load()["persons"][1]["preferences"] == {}
        # Actual Ingress and collector apps, without starting their runtime lifespans.
        def get(path):
            return request(web_app.app, "GET", path)
        def put(path, body):
            return request(web_app.app, "PUT", path, body)
        assert request(web_app.app, "GET", "/api/family", host="192.0.2.1").status_code == 403
        assert request(addon_app.app, "GET", "/api/family", host="192.0.2.1").status_code == 404
        assert request(addon_app.app, "PUT", "/api/family/assignment", {}, host="127.0.0.1").status_code == 404
        with patch.object(prefs, "discover_targets", side_effect=targets):
            assert get("/family").status_code == 200
            assert get("/api/family").json()["preference_definitions"]["preferred_room"]["kind"] == "area"
            assert get("/api/family/targets/area").json() == [{"id": "study"}]
            assignment_body = {"person_id": "PERSON_B", "preference_id": "preferred_room", "value": "study"}
            assert put("/api/family/assignment", assignment_body).json()["shared_with_family"] is False
            assert put("/api/family/assignment", {**assignment_body, "shared_with_family": "true"}).status_code == 422
            assert get("/api/family/preferences/preferred_room/delete-preview").status_code == 200
        with patch.object(prefs, "discover_targets", side_effect=RuntimeError("offline")):
            assert put("/api/family/assignment", {**assignment_body, "value": "other"}).status_code == 503
        # Generic strings do not require HA availability, even for new assignments.
        definition_body = {"id": "profile_image", "label": "Profile image", "kind": "string"}
        def post(path, body):
            return request(web_app.app, "POST", path, body)
        assert post("/api/family/preferences", {**definition_body, "domain": "light"}).status_code == 422
        assert post("/api/family/preferences", definition_body).json()["publish"] is False
        assert put("/api/family/preferences", {**definition_body, "kind": "area"}).status_code == 422
        string_body = {"person_id": "PERSON_A", "preference_id": "profile_image"}
        value = " /local/Árvíztűrő kép.png?x=1&mail=person_a@example.com#fotó "
        with patch.object(prefs, "discover_targets", side_effect=RuntimeError("offline")) as discover:
            assert put("/api/family/assignment", {**string_body, "value": value, "note": "note"}).json() == {
                "value": value, "note": "note", "shared_with_family": False}
            assert put("/api/family/assignment", {**string_body, "value": "person_a@example.com",
                                                  "shared_with_family": True}).json()["value"] == "person_a@example.com"
            assert get("/api/family/targets/string").status_code == 422
            for invalid in ("", "   ", "a\nb", "a\x00b", "a\ud800b", "x" * (prefs.STRING_MAX_LENGTH + 1), 42, {}):
                assert put("/api/family/assignment", {**string_body, "value": invalid}).status_code == 422
            family.initialize(Path(folder)/"missing")
            persisted = get("/api/family").json()["persons"][0]["preferences"]["profile_image"]
            assert persisted == {"value": "person_a@example.com", "note": "", "shared_with_family": True}
            assert put("/api/family/assignment", {**string_body, "value": "x" * prefs.STRING_MAX_LENGTH}).status_code == 200
            assert put("/api/family/assignment", {**string_body, "value": None}).json() is None
            assert "profile_image" not in family.load()["persons"][0]["preferences"]
            assert "profile_image" in family.load()["preference_definitions"]
            discover.assert_not_called()
        with patch.object(prefs, "_ha", return_value=[
            {"entity_id": "calendar.test", "state": "unavailable", "attributes": {"friendly_name": "Test", "secret": "never return"}}]):
            assert prefs.discover_targets("entity") == [{"id": "calendar.test", "name": "Test", "unavailable": True}]
        with patch.object(prefs, "_ha", return_value=[{"id": "study", "name": "Study"}]) as ha:
            assert prefs.discover_targets("area") == [{"id": "study", "name": "Study"}]
            assert ha.call_args.args[0] == "template"
    print("FAMILY PREFERENCES PASS")


if __name__ == "__main__":
    test()
