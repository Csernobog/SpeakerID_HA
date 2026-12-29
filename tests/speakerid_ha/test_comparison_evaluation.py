"""Portable comparison metrics, real decision rule, synthetic inference fixtures."""
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

import comparison_evaluation as ce
import comparison_plan as cp
import family_descriptor as fd
import model_descriptor as md
import recognition_scoring as rs
import training_run as tr


def test():
    # Boundaries must be decided on raw scores, not rounded status fields.
    assert rs.decide({"PERSON_A": .64999, "PERSON_B": .1}, .65, .05)["speaker_id"] == "UNKNOWN"
    assert rs.decide({"PERSON_A": .75, "PERSON_B": .72}, .65, .05)["speaker_id"] == "UNKNOWN"
    assert rs.decide({"PERSON_A": .75, "PERSON_B": .60}, .65, .05)["speaker_id"] == "PERSON_A"
    assert rs.decide({"PERSON_A": .65}, .65, .05)["speaker_id"] == "PERSON_A"
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        samples = root / "samples" / "pending"
        samples.mkdir(parents=True)
        people = ("PERSON_A", "PERSON_B", "PERSON_C")
        (root / "family_descriptor.json").write_text(json.dumps({
            "schema_version": 1, "persons": [fd.person(p, p, []) for p in people]}))
        labels = {}
        for p, count in (("PERSON_A", 10), ("PERSON_B", 10), ("PERSON_C", 3)):
            for i in range(count):
                filename = f"{p}-{i}.wav"
                (samples / filename).write_bytes(filename.encode())
                sid = hashlib.sha256(filename.encode()).hexdigest()[:20]
                labels[sid] = {"file": filename, "label": p, "speaker_id": p}
        (root / "samples" / "labels.json").write_text(json.dumps(labels))
        plan = cp.create(root)
        pid = plan["id"]
        assert plan["holdout_count"] == 4
        catalog = md.catalog()
        sources = {}
        for mid in catalog:
            source = root / (mid + ".onnx")
            source.write_bytes(mid.encode())
            catalog[mid].update(sha256=md.sha256_file(source), size_bytes=source.stat().st_size)
            sources[mid] = source
        descriptor = root / "model_descriptor.json"
        with patch.object(md, "_CATALOG", catalog):
            md.initialize(descriptor, sources[md.LEGACY_ID], root / "missing.json")
            for mid, source in sources.items():
                md.stage_model(descriptor, source, md.sha256_file(source))
            before = descriptor.read_bytes()
            vector = [1.0] + [0.0] * 191
            def trainer(args):
                from collections import Counter
                rows = json.loads(args.labels.read_text())
                counts = Counter(e["label"] for e in rows.values())
                model_sha = md.sha256_file(args.model)
                args.output.write_text(json.dumps({"version": 1, "model_sha256": model_sha,
                    "speakers": {p: {"count": n, "centroid": vector} for p,n in counts.items() if n >= 3}}))
                args.output.with_name("training_records.json").write_text(json.dumps({
                    "model_sha256": model_sha, "records": [
                        {"id": sid, "speaker": e["label"], "file": e["file"], "embedding": vector}
                        for sid, e in rows.items()]}))
            refs = [(mid, tr.run_training(root, mid, trainer=trainer, plan_id=pid).name)
                    for mid in catalog]
            fallback_ref = (md.LEGACY_ID, tr.run_training(root, md.LEGACY_ID, trainer=trainer).name)
            def scorer(candidate, threshold, margin):
                counter = iter(range(4))
                def recognize(path):
                    n = next(counter)
                    label = path.stem.split("-")[0]
                    other = "PERSON_A" if label == "PERSON_B" else "PERSON_B"
                    if candidate["model_id"] == md.LEGACY_ID:
                        if n == 3:
                            raise ValueError("fixture bad audio")
                        scores = ({label: .8, other: .2} if n == 0 else
                                  {other: .8, label: .2} if n == 1 else {label: .4, other: .3})
                    else:
                        scores = {label: .9, other: .1}
                    result = rs.decide(scores, threshold, margin)
                    result["processing_ms"] = 100.0+n
                    return result
                return recognize

            report = json.loads(ce.evaluate(root, pid, refs, scorer_factory=scorer).read_text())
            assert report["same_actual_training_samples"] is True
            assert report["paired_valid_count"] == 3
            assert report["paired_correct"] == [1,3]
            a,b = report["results"]
            assert a["overall"] == {"total":4,"correct":1,"wrong_person":1,"unknown":1,"errors":1,
                                    "accuracy":.25,"mean_ms":101.0,"median_ms":101.0}
            assert b["overall"]["accuracy"] == 1.0
            assert b["persons"][2]["accuracy"] is None and b["persons"][2]["total"] == 0
            assert [r["id"] for r in a["samples"]] == [r["id"] for r in b["samples"]]
            assert descriptor.read_bytes() == before
            def fewer_samples_trainer(args):
                trainer(args)
                record_path = args.output.with_name("training_records.json")
                payload = json.loads(record_path.read_text())
                removed = next(r for r in payload["records"] if r["speaker"] == "PERSON_A")
                payload["records"].remove(removed)
                record_path.write_text(json.dumps(payload))
                profiles = json.loads(args.output.read_text())
                profiles["speakers"]["PERSON_A"]["count"] -= 1
                args.output.write_text(json.dumps(profiles))
            reduced = tr.run_training(root, md.CORRECTED_ID, trainer=fewer_samples_trainer, plan_id=pid)
            comparison = ce.evaluate(root, pid, [refs[0], (md.CORRECTED_ID, reduced.name)], scorer_factory=scorer)
            assert json.loads(comparison.read_text())["same_actual_training_samples"] is False
            for badrefs in ([refs[0], refs[0]],[refs[0],fallback_ref]):
                try:
                    ce.evaluate(root, pid, badrefs, scorer_factory=scorer)
                except ValueError:
                    pass
                else:
                    raise AssertionError("Invalid comparison accepted")
            path = md.model_paths(root, refs[0][0])["training_runs"] / refs[0][1] / "profiles.json"
            original = path.read_bytes()
            path.write_bytes(original+b" ")
            try:
                ce.evaluate(root,pid,refs,scorer_factory=scorer)
            except ValueError:
                pass
            else:
                raise AssertionError("Changed profiles accepted")
            path.write_bytes(original)
            held = cp.load(root,pid)["holdout_samples"][0]
            (samples/held["file"]).write_bytes(b"modified")
            try:
                ce.evaluate(root,pid,refs,scorer_factory=scorer)
            except ValueError:
                pass
            else:
                raise AssertionError("Changed WAV accepted")
            assert len(list((root/"comparison_reports").glob("*.json"))) == 2
    print("COMPARISON EVALUATION PASS")


if __name__ == "__main__":
    test()
