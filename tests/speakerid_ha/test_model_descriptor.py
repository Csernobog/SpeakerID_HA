"""Stdlib-only descriptor regressions, without touching live data."""
import hashlib
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import model_descriptor as m


def test():
    assert m.identify_digest(m.LEGACY_SHA)["id"] == m.LEGACY_ID
    assert m.identify_digest(m.CORRECTED_SHA)["id"] == m.CORRECTED_ID
    assert m.identify_digest("0" * 64) is None
    copy = m.catalog()
    copy[m.LEGACY_ID]["sha256"] = "changed"
    assert m.identify_digest(m.LEGACY_SHA)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        descriptor = root / "model_descriptor.json"
        legacy = root / "legacy.onnx"
        profiles = root / "profiles.json"
        a = m.model_paths(root, m.LEGACY_ID)
        b = m.model_paths(root, m.CORRECTED_ID)
        assert all(a[k] != b[k] for k in a)
        assert not a["directory"].exists()
        try:
            m.model_paths(root, "../escape")
            raise AssertionError("Invalid ID accepted")
        except ValueError:
            pass

        fresh = m.initialize(descriptor, legacy, profiles)
        assert fresh["active_bundle"] is None
        assert fresh["legacy_observation"]["state"] == "MODEL_MISSING"
        assert m.load(descriptor) == fresh

        old = b"legacy-test-model"
        new = b"corrected-test-model"
        digest_old, digest_new = [hashlib.sha256(x).hexdigest() for x in (old, new)]
        fixture = m.catalog()
        fixture[m.LEGACY_ID].update(sha256=digest_old, size_bytes=len(old))
        fixture[m.CORRECTED_ID].update(sha256=digest_new, size_bytes=len(new))

        with patch.object(m, "_CATALOG", fixture):
            legacy.write_bytes(old)
            assert m.inspect_pair(legacy, profiles)["state"] == "MODEL_ONLY"
            profiles.write_text("{", encoding="utf-8")
            assert m.inspect_pair(legacy, profiles)["state"] == "INVALID_PROFILES"
            private = {"version": 1, "model_sha256": digest_old,
                       "speakers": {"PERSON_A": {"centroid": [1.0]}}}
            profiles.write_text(json.dumps(private), encoding="utf-8")
            original_profiles = profiles.read_bytes()
            reg = m.initialize(descriptor, legacy, profiles)
            assert reg["legacy_observation"]["state"] == "HASH_MATCH"
            assert reg["legacy_observation"]["model_id"] == m.LEGACY_ID
            assert reg["active_bundle"] is None  # not actual recognition readiness
            before = descriptor.stat().st_mtime_ns
            assert m.initialize(descriptor, legacy, profiles) == reg
            assert descriptor.stat().st_mtime_ns == before
            assert legacy.read_bytes() == old
            assert profiles.read_bytes() == original_profiles
            # Stage the approved model, then exact profile generation.
            entry = m.stage_model(descriptor, legacy, digest_old)
            assert (root / entry["file"]).read_bytes() == old
            profile_digest = hashlib.sha256(original_profiles).hexdigest()
            bundle = m.stage_legacy_bundle(descriptor, legacy, profiles, digest_old, profile_digest)
            assert (root / bundle["profiles_file"]).read_bytes() == original_profiles
            assert m.load(descriptor)["active_bundle"] is None
            assert m.load(descriptor)["legacy_bundles"][bundle["id"]] == bundle
            before = descriptor.stat().st_mtime_ns
            assert m.stage_legacy_bundle(descriptor, legacy, profiles, digest_old, profile_digest) == bundle
            assert descriptor.stat().st_mtime_ns == before

            # A second valid generation never overwrites the first one.
            private["created_at"] = "new-generation"
            profiles.write_text(json.dumps(private), encoding="utf-8")
            second = m.stage_legacy_bundle(descriptor, legacy, profiles, digest_old,
                                           m.sha256_file(profiles))
            assert second["id"] != bundle["id"]
            assert (root / bundle["profiles_file"]).read_bytes() == original_profiles
            profiles.write_bytes(original_profiles)

            legacy.write_bytes(new)
            wrong = m.initialize(descriptor, legacy, profiles)
            assert wrong["legacy_observation"]["model_id"] == m.CORRECTED_ID
            assert wrong["legacy_observation"]["state"] == "PROFILE_MISMATCH"
            assert profiles.read_bytes() == original_profiles
            corrected = m.stage_model(descriptor, legacy, digest_new)
            assert (root / corrected["file"]).read_bytes() == new
            assert (root / entry["file"]).read_bytes() == old
            try:
                m.stage_legacy_bundle(descriptor, legacy, profiles, digest_new, profile_digest)
                raise AssertionError("Mismatched profile imported")
            except ValueError:
                pass
            assert not b["profiles"].exists()
            # Never repair or overwrite a conflicting managed file behind the operator.
            (root / corrected["file"]).write_bytes(b"conflict")
            try:
                m.stage_model(descriptor, legacy, digest_new)
                raise AssertionError("Conflicting target overwritten")
            except ValueError:
                pass
            assert (root / corrected["file"]).read_bytes() == b"conflict"
            assert legacy.read_bytes() == new
            assert profiles.read_bytes() == original_profiles
            legacy.write_bytes(b"unknown-model")
            assert m.inspect_pair(legacy, profiles)["state"] == "UNKNOWN_MODEL"

            # Reject an unsupported registry rather than clobbering it.
            descriptor.write_text('{"schema_version": 99}', encoding="utf-8")
            before = descriptor.read_bytes()
            try:
                m.initialize(descriptor, legacy, profiles)
                raise AssertionError("Unsupported descriptor accepted")
            except ValueError:
                pass
            assert descriptor.read_bytes() == before

    print("MODEL DESCRIPTOR PASS")


if __name__ == "__main__":
    test()
