"""Immutable common train/test split for model comparisons; no native dependency."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
import logging
from pathlib import Path
import re

import training_run as training

LOG = logging.getLogger(__name__)


def identity(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def path_for(root, plan_id):
    if not valid_id(plan_id):
        raise ValueError("Invalid comparison plan ID")
    return Path(root) / "comparison_plans" / (plan_id + ".json")


def split(rows):
    """Deterministic per-person split by unique audio content, not filename.

    Keep at least three distinct audios in training. Choose ~20% of unique
    audio groups for holdout, at least one if four or more exist.
    """
    by_person = defaultdict(lambda: defaultdict(list))
    owners = {}
    for row in rows:
        digest, label = row["wav_sha256"], row["label"]
        if digest in owners and owners[digest] != label:
            raise ValueError("Identical audio assigned to different people")
        owners[digest] = label
        by_person[label][digest].append(row)
    held = set()
    for groups in by_person.values():
        n = len(groups)
        count = min(n - 3, max(1, (n + 2) // 5)) if n >= 4 else 0
        # The WAV hash ordering is stable and independent of file age or labels.
        for digest in sorted(groups)[:count]:
            held.update(row["id"] for row in groups[digest])
    return ([r for r in rows if r["id"] not in held],
            [r for r in rows if r["id"] in held])


def create(root):
    root = Path(root).resolve()
    family, labels, rows, _ = training.snapshot_inputs(root, ())
    train, holdout = split(rows)
    if not holdout:
        raise ValueError("At least four distinct labeled samples for one person are required")
    data = {"schema_version": 1, "created_at": training.now(),
            "policy": "per-person-content-sha256-20pct-v1",
            "family": family, "labels": labels,
            "training_samples": train, "holdout_samples": holdout}
    plan_id = identity(data)
    path = path_for(root, plan_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    training.write_json(path, data)
    return summary(plan_id, data)


def load(root, plan_id):
    path = path_for(root, plan_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError("Comparison plan not found") from exc
    if (not isinstance(data, dict) or data.get("schema_version") != 1
            or data.get("policy") != "per-person-content-sha256-20pct-v1"
            or identity(data) != plan_id):
        raise ValueError("Invalid or changed comparison plan")
    return data


def inputs(root, plan_id):
    """Read frozen labels, not today's labels; validate every WAV before training."""
    root = Path(root).resolve()
    data = load(root, plan_id)
    ids = [r["id"] for r in data["holdout_samples"]]
    result = training.snapshot_inputs(root, ids, family=data["family"], labels=data["labels"])
    _, _, train, holdout = result
    if train != data["training_samples"] or holdout != data["holdout_samples"]:
        raise ValueError("Comparison plan WAVs or labels changed")
    expected_train, expected_holdout = split(sorted(train + holdout, key=lambda r: r["id"]))
    if train != expected_train or holdout != expected_holdout:
        raise ValueError("Invalid comparison split")
    return result


def summary(plan_id, data):
    train = Counter(r["label"] for r in data["training_samples"])
    holdout = Counter(r["label"] for r in data["holdout_samples"])
    return {"id": plan_id, "created_at": data["created_at"],
            "training_count": sum(train.values()), "holdout_count": sum(holdout.values()),
            "persons": [{"id": p["id"], "name": p["display_name"],
                         "training": train[p["id"]], "holdout": holdout[p["id"]]}
                        for p in data["family"]["persons"]]}


def list_plans(root):
    results = []
    for path in (Path(root) / "comparison_plans").glob("*.json"):
        try:
            results.append(summary(path.stem, load(root, path.stem)))
        except (OSError, ValueError, TypeError, KeyError) as exc:
            LOG.warning("Ignoring invalid comparison plan %s: %s", path.name, exc)
    return sorted(results, key=lambda row: row["created_at"], reverse=True)
