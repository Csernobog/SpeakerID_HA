"""Container smoke test: recognition lifecycle runs once, without private models."""
import asyncio
import os
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import addon_app
import speaker_service
import model_descriptor


async def test():
    with patch.dict(os.environ, {"SPEAKER_AUTO_DOWNLOAD": "0", "SUPERVISOR_TOKEN": ""}):
        await isolated_test()


async def isolated_test():
    count = {"start": 0, "stop": 0}

    def start():
        count["start"] += 1

    def stop():
        count["stop"] += 1

    with patch.object(speaker_service, "startup", start), patch.object(speaker_service, "shutdown", stop):
        async with addon_app.app.router.lifespan_context(addon_app.app):
            assert count == {"start": 1, "stop": 0}, count
        assert count == {"start": 1, "stop": 1}, count

    assert len([r for r in addon_app.app.routes if getattr(r, "path", None) == "/identify"]) == 1
    assert len([r for r in addon_app.app.routes if getattr(r, "path", None) == "/health"]) == 1
    with patch.object(speaker_service, "Engine", side_effect=FileNotFoundError("missing profiles")), patch.object(speaker_service, "MQTT_HOST", ""):
        async with addon_app.app.router.lifespan_context(addon_app.app):
            health = speaker_service.health()
            assert health["status"] == "ok"
            assert health["recognition_ready"] is False
            assert health["speakers"] == []
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        descriptor = root / "model_descriptor.json"
        model = root / "model.onnx"
        profiles = root / "profiles.json"
        with patch.dict(os.environ, {"SPEAKER_MODEL_DESCRIPTOR": str(descriptor)}), patch.object(speaker_service, "MODEL", model), patch.object(speaker_service, "PROFILES", profiles), patch.object(speaker_service, "MQTT_HOST", ""):
            async with addon_app.app.router.lifespan_context(addon_app.app):
                assert descriptor.is_file()
                assert speaker_service.health()["model_descriptor"]["compatibility"] == "MODEL_MISSING"
                model.write_bytes(b"unrecognized test model")
                speaker_service.reload_engine()  # same callback as acquisition completion
                assert speaker_service.health()["model_descriptor"]["compatibility"] == "UNKNOWN_MODEL"
                assert not speaker_service.health()["recognition_ready"]
            descriptor.write_text('{"schema_version": 99}')
            profiles.write_text("{}")
            with patch.object(speaker_service, "Engine", return_value=SimpleNamespace(centers={"PERSON_A": None}, profile_created=None)):
                async with addon_app.app.router.lifespan_context(addon_app.app):
                    assert speaker_service.health()["model_descriptor_error"]
                    assert speaker_service.health()["recognition_ready"]
                    assert descriptor.read_text() == '{"schema_version": 99}'
            # Use a reviewed-catalog fixture and a mocked initialized engine.
            descriptor.unlink()
            payload = model.read_bytes()
            digest = hashlib.sha256(payload).hexdigest()
            fixture = model_descriptor.catalog()
            fixture[model_descriptor.LEGACY_ID].update(sha256=digest, size_bytes=len(payload), embedding_dimension=1)
            profiles.write_text(json.dumps({"version": 1, "model_sha256": digest,
                                            "speakers": {"PERSON_A": {"centroid": [1.0]}}}))
            raw = profiles.read_bytes()
            engine = SimpleNamespace(centers={"PERSON_A": None}, profile_created=None,
                                     model_sha256=digest, profile_sha256=hashlib.sha256(raw).hexdigest())
            with patch.object(model_descriptor, "_CATALOG", fixture), patch.object(speaker_service, "Engine", return_value=engine):
                async with addon_app.app.router.lifespan_context(addon_app.app):
                    assert speaker_service.health()["model_storage"] == "BUNDLE_STAGED"
                    assert speaker_service.health()["recognition_ready"]
                    registry = model_descriptor.load(descriptor)
                    bundle = next(iter(registry["legacy_bundles"].values()))
                    assert registry["active_bundle"] == bundle
                    assert speaker_service.health()["active_bundle"]["id"] == bundle["id"]
                    assert (root / bundle["profiles_file"]).read_bytes() == raw
                    assert profiles.read_bytes() == raw and model.read_bytes() == payload
                # Managed selection boots independently of the original /config files.
                model.unlink()
                profiles.unlink()
                async with addon_app.app.router.lifespan_context(addon_app.app):
                    health = speaker_service.health()
                    assert health["recognition_ready"] and health["model_present"] and health["profiles_present"]
                    assert health["active_bundle"]["id"] == bundle["id"]
                    assert health["model_storage"] == "MANAGED_ACTIVE"
                model.write_bytes(payload)
                profiles.write_bytes(raw)
                (root / bundle["model_file"]).write_bytes(b"conflict")
                async with addon_app.app.router.lifespan_context(addon_app.app):
                    assert speaker_service.health()["model_storage"] == "ERROR"
                    assert speaker_service.health()["recognition_ready"]
                    assert (root / bundle["model_file"]).read_bytes() == b"conflict"
                    assert model.read_bytes() == payload
    print("SINGLE RECOGNIZER LIFESPAN AND COLLECTION-ONLY PASS")


if __name__ == "__main__":
    asyncio.run(test())

