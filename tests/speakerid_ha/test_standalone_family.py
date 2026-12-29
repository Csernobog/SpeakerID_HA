"""Standalone projection, actual authorized UI API and MQTT publisher offline test."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import context_resolver as context
import family_descriptor as family
import family_preferences as prefs
import speaker_service as service
import web_app
import addon_app
from test_family_preferences import request
from test_mqtt_state import FakeClient


def test():
    with tempfile.TemporaryDirectory() as folder, patch.object(family, "FILE", Path(folder) / "family.json"):
        a = family.person("PERSON_A", "Speaker A", ["Alex"])
        b = family.person("PERSON_B", "Speaker B", [])
        b["speaker_id"]["enabled"] = False  # standalone independent of voice
        data = {"schema_version": 1, "persons": [a, b]}
        family.save(data)
        assert family.load()["standalone_ha_access"] is False
        for key, kind, domain, enabled in [
            ("calendar", "entity", "calendar", True),
            ("room", "area", "", True),
            ("image", "string", "", True),
            ("private", "string", "", False),
            ("invalid", "string", "", True),
            ("retired", "string", "", True),
        ]:
            prefs.upsert_definition(key, key, "private description", "private note", kind, domain, enabled, True)
        targets = lambda kind: [{"id": "calendar.person_a" if kind == "entity" else "study"}]
        for who, key, value in [
            ("PERSON_A", "calendar", "calendar.person_a"), ("PERSON_A", "room", "study"),
            ("PERSON_A", "image", "/local/Árvíztűrő.png"), ("PERSON_B", "image", "/local/person_b.png"),
            ("PERSON_A", "private", "never publish"),
        ]:
            prefs.assignment(who, key, value, "secret assignment note", False, targets)
        data = family.load()
        data["persons"][0]["preferences"].update(invalid={"value": ""},
                                                   retired={"value": "hidden"},
                                                   unknown={"value": "hidden"})
        data["retired_preference_ids"].append("retired")
        family.save(data)

        with patch.object(service, "MQTT_HOST", ""), patch.object(service, "INSTANCE_ID", "ha"):
            publisher = service.Publisher()
            client = FakeClient()
            publisher.client = client
            client.connected = True
            with patch.object(service.app.state, "publisher", publisher, create=True), \
                 patch.object(service.device_policy, "entries", return_value={}):
                def state():
                    messages = [m for m in client.messages if m[0].endswith("/descriptor/family/state")]
                    assert messages and messages[-1][2]["retain"] is False
                    return json.loads(messages[-1][1])
                def api(method, path, body=None, host="172.30.32.2"):
                    return request(web_app.app, method, path, body, host=host)
                publisher.on_connect(client, None, None, 0, None)
                cfg = next(json.loads(m[1]) for m in client.messages if m[0].endswith("family_descriptor/config"))
                assert cfg["default_entity_id"] == "sensor.speakerid_ha_family_descriptor"
                assert cfg["expire_after"] == 60 and cfg["availability_topic"].endswith("/availability")
                assert client.subscriptions == [("homeassistant/status", {"qos": 1})]
                assert state() == {"status": "disabled", "persons": {}}
                endpoint = "/api/family/standalone"
                assert api("PUT", endpoint, {"enabled": True}, host="192.0.2.1").status_code == 403
                assert request(addon_app.app, "PUT", endpoint, {"enabled": True}, host="127.0.0.1").status_code == 404
                assert api("PUT", endpoint, {"enabled": "true"}).status_code == 422
                assert api("PUT", endpoint, {"enabled": True}).json() == {"enabled": True, "mqtt_queued": True}
                expected = {"PERSON_A": {"calendar": "calendar.person_a", "room": "study", "image": "/local/Árvíztűrő.png"},
                            "PERSON_B": {"image": "/local/person_b.png"}}
                assert state() == {"status": "ready", "persons": expected}
                assert context.automation_context("PERSON_A")["preferences"] == expected["PERSON_A"]
                assert context.automation_context("PERSON_B") == context.empty_context()
                assert context.automation_context("UNKNOWN") == context.empty_context()
                # No discovery/network request for String or recognition needed.
                assert api("PUT", "/api/family/assignment", {"person_id": "PERSON_A", "preference_id": "image", "value": "new"}).status_code == 200
                assert state()["persons"]["PERSON_A"]["image"] == "new"
                assert api("PUT", "/api/family/preferences", {"id": "image", "label": "image", "kind": "string", "publish": False}).status_code == 200
                assert "image" not in state()["persons"]["PERSON_A"] and "PERSON_B" not in state()["persons"]
                assert api("PUT", "/api/family/preferences", {"id": "image", "label": "image", "kind": "string", "publish": True}).status_code == 200
                assert api("PUT", "/api/family/assignment", {"person_id": "PERSON_A", "preference_id": "image", "value": None}).status_code == 200
                assert "image" not in state()["persons"]["PERSON_A"]
                preview = prefs.deletion_preview("room")
                assert api("POST", "/api/family/preferences/room/delete", {"revision": preview["revision"], "confirmed": True}).status_code == 200
                assert "room" not in state()["persons"]["PERSON_A"]
                # HA birth, offline settings changes and reconnect.
                count = len(client.messages)
                publisher.on_message(client, None, SimpleNamespace(topic="homeassistant/status", payload=b"online"))
                assert len(client.messages) == count + 2
                client.connected = False
                publisher.on_disconnect(client, None, None, 1, None)
                assert api("PUT", endpoint, {"enabled": False}).json() == {"enabled": False, "mqtt_queued": False}
                client.connected = True
                publisher.on_connect(client, None, None, 0, None)
                assert state() == {"status": "disabled", "persons": {}}
                assert context.automation_context("PERSON_A")["preferences"] == {"calendar": "calendar.person_a"}
                assert family.load()["standalone_ha_access"] is False
                family.set_standalone_ha_access(True)
                publisher.publish_family()
                assert state()["status"] == "ready"
                family.FILE.write_text("invalid json")
                publisher.publish_family()
                assert state() == {"status": "error", "persons": {}}
                publisher.close()
                assert client.messages[-1][1] == "offline"
    print("STANDALONE FAMILY PASS")


if __name__ == "__main__":
    test()
