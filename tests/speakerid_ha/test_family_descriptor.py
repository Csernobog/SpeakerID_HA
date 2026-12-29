import json
import tempfile
from pathlib import Path
from unittest.mock import patch
import family_descriptor as family

def test():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        profiles = root / "profiles.json"
        profiles.write_text(json.dumps({"speakers": {"PERSON_A": {}, "PERSON_B": {}, "PERSON_C": {}}}))
        labels = root / "labels.json"
        labels.write_text(json.dumps({"a": {"label": "PETER", "speaker_id": "PETER"}, "b": {"label": "UNKNOWN", "speaker_id": "UNKNOWN_0001"}}))
        with patch.object(family, "FILE", root / "fresh.json"):
            family.initialize(root / "missing.json")
            assert family.ids() == set()
        with patch.object(family, "FILE", root / "family.json"):
            family.initialize(profiles, labels)
            assert family.ids() == {"PERSON_A", "PERSON_B", "PERSON_C", "PETER"}
            family.upsert("TEST", "Teszt", ["teszt"], True)
            family.upsert("PERSON_A", "Speaker A alt", ["speaker_a"], False)
            family.initialize(profiles, labels)
            assert "TEST" in family.ids()
            assert family.load()["persons"][0]["display_name"] == "Speaker A alt"
            for bad in ("PERSON_A", "UNKNOWN", "FALSE_TRIGGER", "ALL", "UNKNOWN_0001", "../bad"):
                try:
                    family.upsert(bad, "Test", [], True)
                except ValueError:
                    pass
                else:
                    raise AssertionError("Invalid or duplicate ID accepted")
    print("FAMILY DESCRIPTOR PASS")

if __name__ == "__main__":
    test()
