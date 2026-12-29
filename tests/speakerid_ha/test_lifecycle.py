"""Lifecycle capability and inventory regression tests."""
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
import os
import lifecycle
import family_descriptor
import device_policy

def test():
    assert lifecycle.capability([], [], False) == "SETUP_REQUIRED"
    assert lifecycle.capability(["a"], [], False) == "COLLECTING"
    assert lifecycle.capability(["a"], ["PERSON_A"], False) == "MAPPING_AVAILABLE"
    assert lifecycle.capability(["a"], ["PERSON_A", "NEW"], True) == "FULL_CONTEXT"
    people = [{"labeled": 10}]
    assert lifecycle.training_readiness(29, 29, [], False)["labeling_due"] is False
    assert lifecycle.training_readiness(30, 30, [], False)["state"] == "LABELING_REQUIRED"
    assert lifecycle.training_readiness(30, 0, people, False)["state"] == "READY_TO_TRAIN"
    assert lifecycle.training_readiness(30, 0, people, True)["state"] == "RETRAIN_AVAILABLE"
    assert lifecycle.training_readiness(30, 0, people, False, 30, 11)["quantity_goal_met"] is False
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        with patch.object(family_descriptor, "FILE", root/"family.json"), patch.object(device_policy, "POLICY_FILE", root/"policy.json"), patch.dict(os.environ, {"MWW_SAMPLE_DIR": str(root), "MWW_LABEL_FILE": str(root/"labels.json")}):
            family_descriptor.initialize(root/"missing.json")
            device_policy.initialize()
            assert lifecycle.snapshot({})["capability"] == "SETUP_REQUIRED"
            family_descriptor.upsert("PERSON_A", "Speaker A", [], True)
            (root/"pending").mkdir()
            (root/"pending"/"a.wav").touch()
            (root/"pending"/"b.wav").touch()
            (root/"labels.json").write_text(json.dumps({"a":{"file":"a.wav","label":"PERSON_A"},"missing":{"file":"missing.wav","label":"PERSON_A"}}))
            data = lifecycle.snapshot({})
            assert data["samples"]["total"] == 2
            assert data["samples"]["labeled"] == 1
            assert data["samples"]["unlabeled"] == 1
            assert data["persons"][0]["labeled"] == 1
    print("LIFECYCLE PASS")

if __name__ == "__main__":
    test()
