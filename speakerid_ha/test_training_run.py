"""Stdlib-only isolated training orchestration tests with a synthetic trainer."""
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import model_descriptor as md
import training_run as tr
import family_descriptor as fd


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        samples = root / "samples" / "pending"
        samples.mkdir(parents=True)
        source = root / "operator.onnx"
        source.write_bytes(b"synthetic model")
        known = md.catalog()
        known[md.LEGACY_ID].update(sha256=sha(source), size_bytes=source.stat().st_size)
        desc = root / "model_descriptor.json"
        family = root / "family_descriptor.json"
        family.write_text(json.dumps({"schema_version": 1, "persons": [fd.person("PERSON_A", "Speaker A", [])]}))
        labels = {}
        for i in range(5):
            name = f"sample-{i}.wav"
            (samples / name).write_bytes(bytes([i]))
            sid = hashlib.sha256(name.encode()).hexdigest()[:20]
            label = "PERSON_A" if i < 4 else "FALSE_TRIGGER"
            labels[sid] = {"file": name, "label": label, "speaker_id": "PERSON_A" if i < 4 else None}
        label_path = root / "samples" / "labels.json"
        label_path.write_text(json.dumps(labels))
        holdout = [list(labels)[3], list(labels)[4]]
        original_labels, original_family = label_path.read_bytes(), family.read_bytes()
        original_samples = {p.name: p.read_bytes() for p in samples.iterdir()}

        with patch.object(md, "_CATALOG", known):
            md.initialize(desc, source, root / "missing.json")
            md.stage_model(desc, source, sha(source))
            before = desc.read_bytes()
            vector = [1.0] + [0.0] * 191

            def trainer(args):
                selected = json.loads(args.labels.read_text())
                assert len(selected) == 3 and not (set(holdout) & selected.keys())
                assert args.cache == md.model_paths(root, md.LEGACY_ID)["cache"]
                assert args.model.read_bytes() == source.read_bytes()
                args.output.write_text(json.dumps({"version": 1, "model_sha256": sha(args.model),
                    "speakers": {"PERSON_A": {"count": 3, "centroid": vector}}}))
                args.output.with_name("training_records.json").write_text(json.dumps({
                    "model_sha256": sha(args.model), "records": [
                        {"id": sid, "speaker": e["label"], "file": e["file"], "embedding": vector}
                        for sid, e in selected.items()]}))

            first = tr.run_training(root, md.LEGACY_ID, holdout, trainer=trainer)
            manifest = json.loads((first / "manifest.json").read_text())
            assert manifest["state"] == "CANDIDATE"
            assert manifest["trained_counts"] == {"PERSON_A": 3}
            assert len(manifest["holdout_samples"]) == 2
            assert manifest["profiles_sha256"] == sha(first / "profiles.json")
            assert not (set(manifest["used_ids"]) & set(holdout))
            first_profile = (first / "profiles.json").read_bytes()
            second = tr.run_training(root, md.LEGACY_ID, holdout, trainer=trainer)
            assert first != second and (first / "profiles.json").read_bytes() == first_profile

            def leaking_trainer(args):
                trainer(args)
                p = args.output.with_name("training_records.json")
                payload = json.loads(p.read_text())
                sid = holdout[0]
                payload["records"].append({"id": sid, "speaker": "PERSON_A",
                                           "file": labels[sid]["file"], "embedding": vector})
                p.write_text(json.dumps(payload))

            try:
                tr.run_training(root, md.LEGACY_ID, holdout, trainer=leaking_trainer)
                raise AssertionError("Holdout leakage accepted")
            except ValueError:
                pass
            failed = [json.loads(p.read_text()) for p in first.parent.glob("*/manifest.json")]
            assert sorted(m["state"] for m in failed) == ["CANDIDATE", "CANDIDATE", "FAILED"]
            assert desc.read_bytes() == before  # active selection was not touched
            assert label_path.read_bytes() == original_labels and family.read_bytes() == original_family
            assert {p.name: p.read_bytes() for p in samples.iterdir()} == original_samples

            def mutating_trainer(args):
                trainer(args)
                (samples / labels[holdout[0]]["file"]).write_bytes(b"changed")
            try:
                tr.run_training(root, md.LEGACY_ID, holdout, trainer=mutating_trainer)
                raise AssertionError("Changed WAV accepted")
            except ValueError:
                pass
            assert sum(json.loads(p.read_text())["state"] == "FAILED"
                       for p in first.parent.glob("*/manifest.json")) == 2
    print("TRAINING RUN PASS")


if __name__ == "__main__":
    test()
