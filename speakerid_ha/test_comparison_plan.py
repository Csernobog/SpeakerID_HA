"""Portable shared split and two-model training manifest regression."""
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import comparison_plan as cp
import family_descriptor as fd
import model_descriptor as md
import training_run as tr
import training_jobs as tj


def test():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        samples = root / "samples" / "pending"
        samples.mkdir(parents=True)
        family = {"schema_version": 1, "persons": [fd.person(name, name, [])
                  for name in ("PERSON_A", "PERSON_B", "PERSON_C", "PERSON_D")]}
        (root / "family_descriptor.json").write_text(json.dumps(family))
        labels = {}

        def add(name, label, content):
            (samples / name).write_bytes(content)
            sid = hashlib.sha256(name.encode()).hexdigest()[:20]
            labels[sid] = {"file": name, "label": label, "speaker_id": label}
            return sid

        for person, count in (("PERSON_A", 10), ("PERSON_B", 5), ("PERSON_C", 3)):
            for i in range(count):
                add(f"{person}-{i}.wav", person, f"{person}-{i}".encode())
        duplicate = add("duplicate.wav", "PERSON_A", b"PERSON_A-0")
        add("unknown.wav", "UNKNOWN", b"unknown")
        add("false.wav", "FALSE_TRIGGER", b"false")
        label_path = root / "samples" / "labels.json"
        label_path.write_text(json.dumps(labels))
        original = label_path.read_bytes()
        plan = cp.create(root)
        pid = plan["id"]
        frozen = cp.load(root, pid)
        train = frozen["training_samples"]
        test_rows = frozen["holdout_samples"]
        assert plan["training_count"] + plan["holdout_count"] == 19
        assert {r["label"] for r in test_rows} == {"PERSON_A", "PERSON_B"}
        assert not {r["wav_sha256"] for r in train} & {r["wav_sha256"] for r in test_rows}
        assert not {r["id"] for r in train} & {r["id"] for r in test_rows}
        assert label_path.read_bytes() == original
        assert cp.list_plans(root) == [plan]
        assert cp.inputs(root, pid)[2:] == (train, test_rows)
        # Duplicate groups are kept together and conflicting labels rejected.
        conflict = add("wrong-label.wav", "PERSON_B", b"PERSON_A-0")
        label_path.write_text(json.dumps(labels))
        try:
            cp.create(root)
        except ValueError as exc:
            assert "different people" in str(exc)
        else:
            raise AssertionError("Conflicting identical audio accepted")
        labels.pop(conflict)
        # Capture new labels after freezing: the plan still uses its saved data.
        labels[duplicate]["label"] = "UNKNOWN"
        labels[duplicate]["speaker_id"] = "UNKNOWN_0001"
        add("new.wav", "PERSON_C", b"new")
        label_path.write_text(json.dumps(labels))
        assert cp.inputs(root, pid)[2:] == (train, test_rows)

        catalog = md.catalog()
        descriptor = root / "model_descriptor.json"
        sources = {}
        for mid in catalog:
            source = root / (mid + ".onnx")
            source.write_bytes(mid.encode())
            catalog[mid].update(sha256=md.sha256_file(source), size_bytes=source.stat().st_size)
            sources[mid] = source
        with patch.object(md, "_CATALOG", catalog):
            md.initialize(descriptor, sources[md.LEGACY_ID], root / "missing.json")
            for mid, source in sources.items():
                md.stage_model(descriptor, source, md.sha256_file(source))
            before = descriptor.read_bytes()
            vector = [1.0] + [0.0] * 191

            def trainer(args):
                rows = json.loads(args.labels.read_text())
                assert set(rows) == {r["id"] for r in train}
                from collections import Counter
                counts = Counter(e["label"] for e in rows.values())
                model_sha = md.sha256_file(args.model)
                args.output.write_text(json.dumps({"version": 1, "model_sha256": model_sha,
                    "speakers": {p: {"count": n, "centroid": vector} for p,n in counts.items() if n >= 3}}))
                args.output.with_name("training_records.json").write_text(json.dumps({
                    "model_sha256": model_sha, "records": [
                        {"id": sid, "speaker": e["label"], "file": e["file"], "embedding": vector}
                        for sid, e in rows.items()]}))

            manifests = []
            for mid in catalog:
                path = tr.run_training(root, mid, trainer=trainer, plan_id=pid)
                m = json.loads((path / "manifest.json").read_text())
                assert m["state"] == "CANDIDATE" and m["comparison_plan_id"] == pid
                assert not set(m["used_ids"]) & {r["id"] for r in test_rows}
                manifests.append(m)
            assert manifests[0]["training_samples"] == manifests[1]["training_samples"] == train
            assert manifests[0]["holdout_samples"] == manifests[1]["holdout_samples"] == test_rows
            assert manifests[0]["model_sha256"] != manifests[1]["model_sha256"]
            assert descriptor.read_bytes() == before
            jobs = tj.TrainingJobs(root)
            with patch.object(jobs, "_command", side_effect=OSError("test command")) as command:
                try:
                    jobs.start(md.LEGACY_ID, plan_id=pid)
                except OSError:
                    pass
                else:
                    raise AssertionError("Expected fixture start failure")
                job = command.call_args.args[0]
                assert job["comparison_plan_id"] == pid
                assert job["holdout_count"] == len(test_rows)
                assert "--comparison-plan" in tj.TrainingJobs(root)._command(job, Path("holdout.json"))
            for kwargs in ({"exclude_ids": [test_rows[0]["id"]], "plan_id": pid}, {"plan_id": "../bad"}):
                try:
                    tr.run_training(root, md.LEGACY_ID, trainer=trainer, **kwargs)
                except ValueError:
                    pass
                else:
                    raise AssertionError("Invalid comparison accepted")
            # Sample modification, even after a completed first training, invalidates a plan.
            (samples / test_rows[0]["file"]).write_bytes(b"changed")
            try:
                tr.run_training(root, md.CORRECTED_ID, trainer=trainer, plan_id=pid)
            except ValueError:
                pass
            else:
                raise AssertionError("Changed holdout accepted")
        # A tampered plan cannot be read under its original content ID.
        frozen["holdout_samples"].pop()
        cp.path_for(root, pid).write_text(json.dumps(frozen))
        try:
            cp.load(root, pid)
        except ValueError:
            pass
        else:
            raise AssertionError("Tampered plan accepted")
        assert cp.list_plans(root) == []
        # Fewer than four distinct audios must not create a misleading test set.
        assert not cp.split([{"id": str(i), "label": "PERSON_A", "wav_sha256": str(i)} for i in range(3)])[1]
    print("COMPARISON PLAN PASS")


if __name__ == "__main__":
    test()
