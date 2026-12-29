"""Automation context and actual recognition/MQTT payload regression, offline."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import context_resolver as context
import family_descriptor as family
import family_preferences as prefs
import speaker_service as service
from test_mqtt_state import FakeClient


def test():
    with tempfile.TemporaryDirectory() as folder, patch.object(family, "FILE", Path(folder) / "family.json"):
        root = Path(folder)
        person_a = family.person("PERSON_A", "Speaker A", ["Alex"])
        person_b = family.person("PERSON_B", "Speaker B", [])
        disabled = family.person("DISABLED", "Disabled", [])
        disabled["speaker_id"]["enabled"] = False
        data = {"schema_version": 1, "persons": [person_a, person_b, disabled]}
        family.save(data)
        assert context.automation_context("PERSON_A") == {"display_name": "Speaker A", "preferences": {}}
        assert context.automation_context("UNKNOWN") == context.empty_context()
        assert context.automation_context("MISSING") == context.empty_context()
        assert context.automation_context("DISABLED") == context.empty_context()
        for key, kind, domain, enabled in [
            ("calendar_entity", "entity", "calendar", True),
            ("preferred_room", "area", "", True),
            ("own_target", "entity", "calendar", True),
            ("unpublished_own", "entity", "calendar", False),
            ("unpublished", "entity", "calendar", False),
            ("bad_value", "entity", "calendar", True),
            ("deleted", "entity", "calendar", True),
            ("profile_image", "string", "", True),
            ("private_email", "string", "", False),
            ("bad_string", "string", "", True),
        ]:
            prefs.upsert_definition(key, key, "description", "global note", kind, domain, enabled, True)
        targets = lambda kind: [{"id": a} for a in ("calendar.person_a", "calendar.person_b", "study")]
        for who, value in [("PERSON_A", "calendar.person_a"), ("PERSON_B", "calendar.person_b")]:
            prefs.assignment(who, "calendar_entity", value, "secret note", True, targets)
        prefs.assignment("PERSON_A", "preferred_room", "study", "room note", True, targets)
        prefs.assignment("PERSON_A", "own_target", "calendar.person_a", "private note", False, targets)
        prefs.assignment("PERSON_A", "unpublished", "calendar.person_a", "note", True, targets)
        prefs.assignment("PERSON_A", "unpublished_own", "calendar.person_a", "note", False, targets)
        # Strings are passed through as data without target discovery.
        def no_discovery(kind):
            raise AssertionError("Unexpected HA discovery for string")
        image = "/local/Árvíztűrő kép.png?x=1&y=2"
        prefs.assignment("PERSON_A", "profile_image", image, "private note", False, no_discovery)
        prefs.assignment("PERSON_B", "profile_image", "person_b@example.com", "", True, no_discovery)
        prefs.assignment("PERSON_A", "private_email", "person_a@example.com", "", True, no_discovery)
        data = family.load()
        data["persons"][0]["preferences"].update(
            bad_string={"value": " ", "shared_with_family": True},
            bad_value={"value": "light.office", "shared_with_family": True},
            deleted={"value": "calendar.person_a", "shared_with_family": True},
            arbitrary={"value": "calendar.person_a", "shared_with_family": True})
        data["retired_preference_ids"].append("deleted")
        family.save(data)

        def result(speaker_id):
            return {"speaker_id": speaker_id, "best_candidate": "PERSON_A", "score": .8,
                    "margin": .2, "scores": {"PERSON_A": .8}, "threshold": .65,
                    "min_margin": .05, "calibrated": False, "processing_ms": 10.1}

        with patch.object(service, "MQTT_HOST", ""):
            publisher = service.Publisher()
        client = FakeClient()
        client.connected = True
        publisher.client = client
        publisher.connection_state = "CONNECTED"
        # No discovery/network requests; use the real MQTT serialization.
        bundle = {"model_id": "test_model", "id": "test_bundle"}
        engine = SimpleNamespace(identify=lambda wav: result("PERSON_A"))
        # Real persistent policy fixture, including exact HA mappings.
        bindings = {"studysat": "assist_satellite.studysat_fixture",
                    "kitchensat": "assist_satellite.kitchensat_fixture"}
        policy_path = root / "policy.json"
        policy_path.write_text(json.dumps({"version": 1, "entries": {
            device: {"enabled": True, "entity_id": entity}
            for device, entity in bindings.items()}}))
        with patch.object(service.device_policy, "POLICY_FILE", policy_path), \
             patch.object(service, "SAMPLES", root), patch.object(service, "STATUS_FILE", root / "status.json"), \
             patch.object(service, "current_runtime", return_value=(engine, bundle)), \
             patch.object(service.app.state, "publisher", publisher, create=True), \
             patch.object(service.device_policy, "is_allowed", return_value=True):
            def identify(device, speaker):
                engine.identify = lambda wav: result(speaker)
                name = f"20261222T090000_000000Z_{device}_jarvis.wav"
                (root / name).write_bytes(b"fixture")
                req = service.IdentifyRequest(sample_id=sha256(name.encode()).hexdigest()[:20], file=name, device=device)
                response = asyncio.run(service.identify(req))
                topic, raw, opts = client.messages[-1]
                assert topic.endswith(f"/{device}/state") and opts["retain"] is False
                assert json.loads(raw) == response
                assert response["model_id"] == "test_model" and response["bundle_id"] == "test_bundle"
                assert all(response[k] == v for k, v in result(speaker).items())
                assert response["sample_id"] == req.sample_id and response["device"] == device and response["last_speak"]
                assert response["assist_satellite_entity_id"] == bindings[device]
                assert "preferences" not in json.loads(service.STATUS_FILE.read_text())
                return response

            a = identify("studysat", "PERSON_A")
            assert a["display_name"] == "Speaker A"
            assert a["preferences"] == {"calendar_entity": "calendar.person_a", "preferred_room": "study", "own_target": "calendar.person_a", "profile_image": image}
            b = identify("kitchensat", "PERSON_B")
            assert b["display_name"] == "Speaker B" and b["preferences"] == {"calendar_entity": "calendar.person_b", "profile_image": "person_b@example.com"}
            assert identify("studysat", "PERSON_B")["preferences"] == {"calendar_entity": "calendar.person_b", "profile_image": "person_b@example.com"}
            unknown = identify("studysat", "UNKNOWN")
            assert unknown["preferences"] == {} and unknown["display_name"] is None
            assert identify("studysat", "MISSING")["display_name"] is None
            assert identify("studysat", "DISABLED")["preferences"] == {}
            prefs.assignment("PERSON_A", "calendar_entity", "calendar.person_b", "", True, targets)
            assert identify("studysat", "PERSON_A")["preferences"]["calendar_entity"] == "calendar.person_b"
            prefs.assignment("PERSON_A", "calendar_entity", "calendar.person_b", "", False, targets)
            assert identify("studysat", "PERSON_A")["preferences"]["calendar_entity"] == "calendar.person_b"
            # Global publication remains decisive, with sharing on or off.
            prefs.upsert_definition("calendar_entity", "Calendar", "", "", "entity", "calendar", False, False)
            assert "calendar_entity" not in identify("studysat", "PERSON_A")["preferences"]
            assert "calendar_entity" not in identify("kitchensat", "PERSON_B")["preferences"]
            prefs.upsert_definition("calendar_entity", "Calendar", "", "", "entity", "calendar", True, False)
            assert identify("studysat", "PERSON_A")["preferences"]["calendar_entity"] == "calendar.person_b"
            # Sharing metadata, including a missing legacy flag, is not exported.
            data = family.load()
            data["persons"][0]["preferences"]["calendar_entity"].pop("shared_with_family")
            family.save(data)
            assert identify("studysat", "PERSON_A")["preferences"]["calendar_entity"] == "calendar.person_b"
            prefs.assignment("PERSON_A", "profile_image", "new value", "", True, no_discovery)
            assert identify("studysat", "PERSON_A")["preferences"]["profile_image"] == "new value"
            prefs.upsert_definition("profile_image", "Image", "", "", "string", "", False, False)
            assert "profile_image" not in identify("studysat", "PERSON_A")["preferences"]
            prefs.upsert_definition("profile_image", "Image", "", "", "string", "", True, False)
            prefs.assignment("PERSON_A", "profile_image", None, "", False, no_discovery)
            assert "profile_image" not in identify("studysat", "PERSON_A")["preferences"]
            # Collection-only responses must clear context as well.
            with patch.object(service, "current_runtime", return_value=(None, None)):
                name = "20261222T090001_000000Z_studysat_jarvis.wav"
                (root / name).write_bytes(b"fixture")
                req = service.IdentifyRequest(sample_id=sha256(name.encode()).hexdigest()[:20], file=name, device="studysat")
                unavailable = asyncio.run(service.identify(req))
                assert unavailable["speaker_id"] == "UNKNOWN" and unavailable["preferences"] == {}
                assert unavailable["display_name"] is None and unavailable["recognition_ready"] is False
                assert unavailable["assist_satellite_entity_id"] == bindings["studysat"]
                assert json.loads(client.messages[-1][1]) == unavailable
            family.FILE.write_text("invalid json")
            assert identify("studysat", "PERSON_A")["display_name"] is None
            assert identify("studysat", "PERSON_A")["preferences"] == {}
    print("AUTOMATION CONTEXT PASS")


if __name__ == "__main__":
    test()
