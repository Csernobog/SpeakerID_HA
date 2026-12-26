"""Evaluate two immutable training candidates on the same frozen holdout."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import statistics
import tempfile
import time
import wave

import comparison_plan as plans
import speakerid_storage as storage
import model_descriptor as models
import recognition_scoring as scoring
import training_run as training


def verified_candidate(root, plan_id, model_id, run_id, expected):
    if not training.valid_run_id(run_id):
        raise ValueError("Invalid candidate run ID")
    known, paths = training.model_for_run(root, model_id)
    directory = paths["training_runs"] / run_id
    manifest_path = directory / "manifest.json"
    manifest = json.loads(training.read_json(manifest_path))
    family, labels, train, holdout = expected
    if (manifest.get("schema_version") != 1 or manifest.get("state") != "CANDIDATE"
            or manifest.get("model_id") != model_id or manifest.get("run_id") != run_id
            or manifest.get("model_sha256") != known["sha256"]
            or manifest.get("comparison_plan_id") != plan_id
            or manifest.get("training_samples") != train or manifest.get("holdout_samples") != holdout):
        raise ValueError("Candidate does not match the comparison plan")
    # Verify both snapshots and the actual records, not only the requested split.
    for name, value, key in (("labels.json", labels, "labels_snapshot_sha256"),
                             ("family_descriptor.json", family, "family_snapshot_sha256")):
        path = directory / name
        if models.sha256_file(path) != manifest.get(key) or json.loads(training.read_json(path)) != value:
            raise ValueError("Candidate input snapshot mismatch")
    validation = training.validate_candidate(directory, known, train)
    if any(manifest.get(k) != v for k, v in validation.items()):
        raise ValueError("Candidate artifact validation failed")
    return {"model_id": model_id, "run_id": run_id, "known": known,
            "directory": directory, "model": paths["model"], "manifest": manifest,
            "manifest_sha256": models.sha256_file(manifest_path)}


def native_scorer(candidate, threshold, margin):
    """Own extractor, never reload or access the active recognition engine."""
    from speaker_trainer import Extractor, normalize, read_wav
    profiles = json.loads(training.read_json(candidate["directory"] / "profiles.json"))
    centers = {name: normalize(p["centroid"]) for name, p in profiles["speakers"].items()}
    extractor = Extractor(candidate["model"], 1)

    def recognize(wav):
        start = time.perf_counter()
        result = scoring.classify_embedding(extractor(read_wav(wav)), centers, threshold, margin)
        result["processing_ms"] = round((time.perf_counter() - start) * 1000, 1)
        return result
    return recognize


def summarize(rows):
    counts = Counter(r["outcome"] for r in rows)
    n = len(rows)
    times = [r["processing_ms"] for r in rows if r["outcome"] != "ERROR"]
    return {"total": n, "correct": counts["CORRECT"], "wrong_person": counts["WRONG_PERSON"],
            "unknown": counts["UNKNOWN"], "errors": counts["ERROR"],
            "accuracy": counts["CORRECT"] / n if n else None,
            "mean_ms": round(statistics.mean(times), 1) if times else None,
            "median_ms": round(statistics.median(times), 1) if times else None}


def evaluate(root, plan_id, refs, threshold=0.65, margin=0.05, scorer_factory=None, report_id=None):
    root = Path(root).resolve()
    report_id = training.new_run_id() if report_id is None else report_id
    if not training.valid_run_id(report_id):
        raise ValueError("Invalid report ID")
    destination = root / "comparison_reports" / (report_id + ".json")
    if destination.exists():
        raise ValueError("Report already exists")
    if not math.isfinite(threshold) or not math.isfinite(margin):
        raise ValueError("Invalid recognition thresholds")
    if len(refs) != 2 or refs[0] == refs[1]:
        raise ValueError("Select two distinct candidate runs")
    expected = plans.inputs(root, plan_id)
    family, _, _, holdout = expected
    if not holdout:
        raise ValueError("Comparison has no holdout samples")
    candidates = [verified_candidate(root, plan_id, mid, rid, expected) for mid, rid in refs]
    if scorer_factory is None:
        scorer_factory = native_scorer
    reports = []
    samples = root / "samples" / "pending"
    for candidate in candidates:
        recognize = scorer_factory(candidate, threshold, margin)
        rows = []
        manifest = candidate["manifest"]
        allowed = set(manifest["profile_speakers"])
        for index, row in enumerate(holdout, 1):
            path = training.sample_path(samples, row["file"])
            if models.sha256_file(path) != row["wav_sha256"]:
                raise ValueError("Holdout audio changed")
            result = {"id": row["id"], "expected": row["label"]}
            try:
                prediction = recognize(path)
                speaker = prediction["speaker_id"]
                elapsed = prediction["processing_ms"]
                if speaker not in allowed | {"UNKNOWN"} or not math.isfinite(elapsed) or elapsed < 0:
                    raise ValueError("Invalid recognition result")
                outcome = ("CORRECT" if speaker == row["label"] else "UNKNOWN" if speaker == "UNKNOWN"
                           else "WRONG_PERSON")
                result.update(predicted=speaker, outcome=outcome, processing_ms=elapsed,
                              score=prediction.get("score"), margin=prediction.get("margin"))
            except (OSError, ValueError, RuntimeError, wave.Error, EOFError) as exc:
                result.update(predicted=None, outcome="ERROR", processing_ms=None, error=str(exc)[:300])
            rows.append(result)
            if index % 20 == 0 or index == len(holdout):
                print(f"Evaluated {candidate['model_id']} {candidate['run_id']} {index}/{len(holdout)}", flush=True)
        del recognize
        reports.append({"model_id": candidate["model_id"], "run_id": candidate["run_id"],
                        "model_sha256": candidate["known"]["sha256"],
                        "profiles_sha256": manifest["profiles_sha256"],
                        "manifest_sha256": candidate["manifest_sha256"],
                        "trained_counts": manifest["trained_counts"],
                        "profile_speakers": manifest["profile_speakers"],
                        "overall": summarize(rows),
                        "persons": [{"id": p["id"], "name": p["display_name"],
                                     "profile_present": p["id"] in allowed,
                                     **summarize([r for r in rows if r["expected"] == p["id"]])}
                                    for p in family["persons"]],
                        "samples": rows})
    # Ensure no data or model mutation while evaluation was in progress.
    if plans.inputs(root, plan_id) != expected:
        raise ValueError("Comparison inputs changed during evaluation")
    for candidate in candidates:
        again = verified_candidate(root, plan_id, candidate["model_id"], candidate["run_id"], expected)
        if again["manifest_sha256"] != candidate["manifest_sha256"]:
            raise ValueError("Candidate changed during evaluation")
    paired = [(a, b) for a, b in zip(reports[0]["samples"], reports[1]["samples"])
              if a["outcome"] != "ERROR" and b["outcome"] != "ERROR"]
    used_sets = [set(c["manifest"]["used_ids"]) for c in candidates]
    report = {"schema_version": 1, "report_id": report_id, "created_at": training.now(),
              "comparison_plan_id": plan_id, "threshold": threshold, "min_margin": margin,
              "calibrated": False, "holdout_count": len(holdout),
              "same_actual_training_samples": used_sets[0] == used_sets[1],
              "paired_valid_count": len(paired),
              "paired_correct": [sum(pair[i]["outcome"] == "CORRECT" for pair in paired) for i in range(2)],
              "results": reports,
              "limitations": ["Known-person labeled holdout only; no verified unknown-person false-accept rate.",
                              "Exact WAV overlap excluded, not a session-independent external test.",
                              "Imported legacy profiles not evaluated without separate training provenance.",
                              "If actual training membership differs, model-only effect cannot be isolated."]}
    directory = root / "comparison_reports"
    directory.mkdir(parents=True, exist_ok=True)
    # Publish complete report atomically, never replace an existing report.
    with tempfile.TemporaryDirectory(dir=directory, prefix=".evaluation-") as tmp:
        staged = Path(tmp) / "report.json"
        storage.require_space(len(json.dumps(report).encode()) * 2)
        training.write_json(staged, report)
        os.link(staged, destination)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("/data"))
    parser.add_argument("--comparison-plan", required=True)
    parser.add_argument("--report-id")
    parser.add_argument("--candidate", nargs=2, action="append", required=True, metavar=("MODEL_ID", "RUN_ID"))
    parser.add_argument("--threshold", type=float, default=float(os.getenv("SPEAKER_THRESHOLD", "0.65")))
    parser.add_argument("--margin", type=float, default=float(os.getenv("SPEAKER_MARGIN", "0.05")))
    args = parser.parse_args()
    saved = evaluate(args.data, args.comparison_plan, args.candidate, args.threshold, args.margin, report_id=args.report_id)
    print(f"COMPARISON SAVED: {saved}", flush=True)


if __name__ == "__main__":
    main()
