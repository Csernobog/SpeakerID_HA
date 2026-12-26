"""Derived lifecycle state; never persisted or used as an authorization decision."""
from pathlib import Path
import json
import os
from collections import Counter
import device_policy
import family_descriptor
import daily_summary

def capability(enabled, persons, recognition_ready):
    if not enabled:
        return "SETUP_REQUIRED"
    if not persons:
        return "COLLECTING"
    return "FULL_CONTEXT" if recognition_ready else "MAPPING_AVAILABLE"

def training_readiness(total, unlabeled, persons, recognition_ready, sample_goal=30, person_goal=10):
    enough = bool(persons) and all(p["labeled"] >= person_goal for p in persons)
    if enough:
        state = "RETRAIN_AVAILABLE" if recognition_ready else "READY_TO_TRAIN"
    elif total >= sample_goal and unlabeled:
        state = "LABELING_REQUIRED"
    elif total:
        state = "COLLECTING_SAMPLES"
    else:
        state = "WAITING_FOR_SAMPLES"
    return {"state": state, "sample_goal": sample_goal, "person_goal": person_goal,
            "technical_minimum": 3, "labeling_due": total >= sample_goal and unlabeled > 0,
            "quantity_goal_met": enough}

def snapshot(recognition):
    persons = family_descriptor.load()["persons"]
    enabled = [k for k,v in device_policy.entries().items() if v.get("enabled") is True]
    root = Path(os.environ.get("MWW_SAMPLE_DIR", "/data/samples"))
    files = {p.relative_to(root / "pending").as_posix() for p in (root / "pending").rglob("*.wav")}
    labels_path = Path(os.environ.get("MWW_LABEL_FILE", str(root / "labels.json")))
    labels = json.loads(labels_path.read_text(encoding="utf-8")) if labels_path.exists() else {}
    records = [r for r in labels.values() if r.get("file") in files]
    counts = Counter(r.get("label") for r in records)
    labeled = len({r["file"] for r in records})
    ready = recognition.get("recognition_ready", False)
    result = {
        "capability": capability(enabled, persons, ready),
        "enabled_satellites": enabled,
        "persons": [{"id": p["id"], "display_name": p["display_name"],
                     "labeled": counts[p["id"]],
                     "trained": p["id"] in recognition.get("speakers", [])} for p in persons],
        "recognition": recognition,
        "samples": {"total": len(files), "labeled": labeled, "unlabeled": len(files)-labeled,
                    "unknown": counts["UNKNOWN"], "false_trigger": counts["FALSE_TRIGGER"]},
    }

    if ready:
        result["samples"].update(daily_summary.inventory_since(files, recognition.get("profiles_created_at")))
    result["training"] = training_readiness(
        len(files), len(files)-labeled, result["persons"], ready,
        int(os.getenv("SPEAKER_SAMPLE_GOAL", "30")),
        int(os.getenv("SPEAKER_PERSON_GOAL", "10")))
    return result

