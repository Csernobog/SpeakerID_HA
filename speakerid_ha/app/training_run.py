"""One isolated manual training run. No active bundle mutation or auto-training."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import uuid

import family_descriptor
import model_descriptor as models


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, data):
    path = Path(path)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".training-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2, allow_nan=False)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def read_json(path):
    return Path(path).read_text(encoding="utf-8")


def sample_path(samples, filename):
    if not isinstance(filename, str):
        raise ValueError("Invalid sample filename")
    relative = Path(filename)
    path = (samples / relative).resolve()
    if (relative.is_absolute() or ".." in relative.parts
            or not path.is_relative_to(samples.resolve()) or path.suffix.lower() != ".wav"
            or not path.is_file()):
        raise ValueError(f"Missing or invalid sample: {filename}")
    return path


def model_for_run(root, model_id):
    catalog = models.catalog()
    if model_id not in catalog:
        raise ValueError("Unknown model ID")
    known = catalog[model_id]
    paths = models.model_paths(root, model_id)
    registry = models.load(root / "model_descriptor.json")
    entry = registry.get("installed_models", {}).get(model_id)
    expected = {"model_id": model_id, "sha256": known["sha256"],
                "file": paths["model"].relative_to(root).as_posix()}
    if entry != expected:
        raise ValueError("Model is not registered in managed storage")
    model = paths["model"]
    if (not model.is_file() or model.stat().st_size != known["size_bytes"]
            or models.sha256_file(model) != known["sha256"]):
        raise ValueError("Managed model failed integrity check")
    return known, paths


def snapshot_inputs(root, exclude_ids, *, family=None, labels=None):
    samples = root / "samples" / "pending"
    if labels is None:
        labels = json.loads(read_json(root / "samples" / "labels.json"))
    if family is None:
        family = family_descriptor.load(root / "family_descriptor.json")
    if not isinstance(labels, dict):
        raise ValueError("Invalid labels database")
    if not isinstance(exclude_ids, (list, tuple, set)) or any(not isinstance(s, str) for s in exclude_ids):
        raise ValueError("Holdout must be a list of sample IDs")
    exclude_ids = set(exclude_ids)
    if not exclude_ids <= labels.keys():
        raise ValueError("Holdout contains unknown sample ID")
    allowed = {p["id"] for p in family["persons"]}
    selected, records, held_out = {}, [], []
    for sid, entry in sorted(labels.items()):
        if not isinstance(entry, dict):
            raise ValueError("Invalid label record")
        label = entry.get("label")
        positive = label in allowed and entry.get("speaker_id") == label
        if not positive and sid not in exclude_ids:
            continue
        filename = entry.get("file")
        if not isinstance(filename, str) or hashlib.sha256(filename.encode("utf-8")).hexdigest()[:20] != sid:
            raise ValueError("Invalid sample ID")
        path = sample_path(samples, filename)
        row = {"id": sid, "file": filename, "label": label,
               "wav_sha256": models.sha256_file(path)}
        if sid in exclude_ids:
            held_out.append(row)
        elif positive:
            selected[sid] = entry
            records.append(row)
    if not records:
        raise ValueError("No person-labeled training samples")
    return family, selected, records, held_out


def vector_valid(vector, dimension):
    return (isinstance(vector, list) and len(vector) == dimension
            and all(type(v) in (float, int) and math.isfinite(v) for v in vector)
            and abs(math.sqrt(sum(v*v for v in vector)) - 1.0) < 0.001)


def validate_candidate(run_dir, known, source_records):
    profiles = json.loads(read_json(run_dir / "profiles.json"))
    records = json.loads(read_json(run_dir / "training_records.json"))
    digest = known["sha256"]
    dimension = known["embedding_dimension"]
    if (profiles.get("version") != 1 or profiles.get("model_sha256") != digest
            or records.get("model_sha256") != digest):
        raise ValueError("Training output model mismatch")
    expected = {r["id"]: r for r in source_records}
    counts = Counter()
    seen = set()
    for r in records["records"]:
        sid = r["id"]
        if (sid in seen or sid not in expected or r["speaker"] != expected[sid]["label"]
                or r["file"] != expected[sid]["file"] or not vector_valid(r["embedding"], dimension)):
            raise ValueError("Invalid or unexpected training record")
        seen.add(sid)
        counts[r["speaker"]] += 1
    speakers = profiles.get("speakers")
    if not isinstance(speakers, dict) or not speakers:
        raise ValueError("No usable trained profiles")
    if set(speakers) != {speaker for speaker, count in counts.items() if count >= 3}:
        raise ValueError("Profile coverage does not match valid training records")
    for speaker, profile in speakers.items():
        if profile["count"] != counts[speaker] or not vector_valid(profile["centroid"], dimension):
            raise ValueError("Invalid trained profile")
    return {"trained_counts": dict(counts), "profile_speakers": sorted(speakers),
            "used_ids": sorted(seen), "rejected_ids": sorted(expected.keys() - seen),
            "profiles_sha256": models.sha256_file(run_dir / "profiles.json"),
            "training_records_sha256": models.sha256_file(run_dir / "training_records.json")}


def new_run_id():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12]


def valid_run_id(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}", value) is not None


def run_training(data_root, model_id, exclude_ids=(), threads=1, trainer=None, run_id=None, plan_id=None):
    """Synchronous backend for a future isolated worker. A candidate is not active."""
    root = Path(data_root).resolve()
    if type(threads) is not int or not 1 <= threads <= 4:
        raise ValueError("Threads must be between 1 and 4")
    known, paths = model_for_run(root, model_id)
    if plan_id is not None:
        if exclude_ids:
            raise ValueError("Comparison plan and manual holdout cannot be combined")
        import comparison_plan
        family, labels, records, held_out = comparison_plan.inputs(root, plan_id)
    else:
        family, labels, records, held_out = snapshot_inputs(root, exclude_ids)
    run_id = new_run_id() if run_id is None else run_id
    if not valid_run_id(run_id):
        raise ValueError("Invalid run ID")
    run_dir = paths["training_runs"] / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    manifest_path = run_dir / "manifest.json"
    manifest = {"schema_version": 1, "run_id": run_id, "model_id": model_id,
                "model_sha256": known["sha256"], "started_at": now(),
                "state": "TRAINING", "training_samples": records, "holdout_samples": held_out,
                "requested_counts": dict(Counter(r["label"] for r in records))}
    if plan_id is not None:
        manifest["comparison_plan_id"] = plan_id
    write_json(manifest_path, manifest)
    try:
        write_json(run_dir / "labels.json", labels)
        write_json(run_dir / "family_descriptor.json", family)
        manifest["labels_snapshot_sha256"] = models.sha256_file(run_dir / "labels.json")
        manifest["family_snapshot_sha256"] = models.sha256_file(run_dir / "family_descriptor.json")
        write_json(manifest_path, manifest)
        samples = root / "samples" / "pending"
        if trainer is None:
            from speaker_trainer import train as trainer
        trainer(SimpleNamespace(samples=samples, labels=run_dir / "labels.json",
                                family=run_dir / "family_descriptor.json", model=paths["model"],
                                cache=paths["cache"], output=run_dir / "profiles.json", threads=threads))
        # Verify inputs again: a run with changing source WAVs cannot be promoted.
        for r in records + held_out:
            if models.sha256_file(sample_path(samples, r["file"])) != r["wav_sha256"]:
                raise ValueError("Sample changed during training")
        if models.sha256_file(paths["model"]) != known["sha256"]:
            raise ValueError("Model changed during training")
        if (models.sha256_file(run_dir / "labels.json") != manifest["labels_snapshot_sha256"]
                or models.sha256_file(run_dir / "family_descriptor.json") != manifest["family_snapshot_sha256"]):
            raise ValueError("Training input snapshot changed")
        manifest.update(validate_candidate(run_dir, known, records))
        manifest["state"] = "CANDIDATE"
        manifest["completed_at"] = now()
        write_json(manifest_path, manifest)
        return run_dir
    except Exception as exc:
        manifest.update(state="FAILED", completed_at=now(), error=str(exc)[:500])
        write_json(manifest_path, manifest)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("/data"))
    parser.add_argument("--model-id", required=True, choices=sorted(models.catalog()))
    parser.add_argument("--holdout-file", type=Path)
    parser.add_argument("--comparison-plan")
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--run-id")
    args = parser.parse_args()
    excludes = json.loads(read_json(args.holdout_file)) if args.holdout_file else []
    directory = run_training(args.data, args.model_id, excludes, args.threads, run_id=args.run_id, plan_id=args.comparison_plan)
    print(f"CANDIDATE SAVED: {directory}", flush=True)


if __name__ == "__main__":
    main()
