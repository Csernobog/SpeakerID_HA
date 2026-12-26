"""One isolated evaluation subprocess; results are immutable and never activated."""
from __future__ import annotations

import json
import logging
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading

import comparison_plan as plans
import model_descriptor as models
import training_run as training

LOG = logging.getLogger(__name__)


def list_candidates(root, plan_id):
    root = Path(root)
    plans.load(root, plan_id)
    candidates = []
    for mid in models.catalog():
        for path in models.model_paths(root, mid)["training_runs"].glob("*/manifest.json"):
            try:
                data = json.loads(training.read_json(path))
                rid = path.parent.name
                if (training.valid_run_id(rid) and data.get("schema_version") == 1
                        and data.get("state") == "CANDIDATE" and data.get("model_id") == mid
                        and data.get("run_id") == rid and data.get("comparison_plan_id") == plan_id):
                    candidates.append({"model_id": mid, "run_id": rid,
                                       "completed_at": data.get("completed_at"),
                                       "trained_counts": data["trained_counts"]})
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                LOG.warning("Ignoring invalid candidate manifest %s", path)
    return sorted(candidates, key=lambda row: row["run_id"], reverse=True)


def report_path(root, report_id):
    if not training.valid_run_id(report_id):
        raise ValueError("Invalid report ID")
    return Path(root) / "comparison_reports" / (report_id + ".json")


def request_path(root, report_id):
    report_path(root, report_id)  # validate ID
    return Path(root) / "status" / "evaluation" / (report_id + ".request.json")


def load_report(root, report_id):
    try:
        data = json.loads(training.read_json(report_path(root, report_id)))
    except FileNotFoundError as exc:
        raise ValueError("Report not found") from exc
    if (not isinstance(data, dict) or data.get("schema_version") != 1
            or data.get("report_id") != report_id
            or not plans.valid_id(data.get("comparison_plan_id"))
            or not isinstance(data.get("results"), list) or len(data["results"]) != 2
            or any(not isinstance(r, dict) or r.get("model_id") not in models.catalog()
                   or not training.valid_run_id(r.get("run_id")) for r in data["results"])):
        raise ValueError("Invalid report")
    # Worker reports must match the immutable request, even after another job
    # replaces job.json. CLI-created reports have no worker request record.
    request = request_path(root, report_id)
    if request.is_file():
        job = json.loads(training.read_json(request))
        if (not isinstance(job, dict) or job.get("report_id") != report_id
                or data["comparison_plan_id"] != job.get("comparison_plan_id")
                or data.get("threshold") != job.get("threshold")
                or data.get("min_margin") != job.get("min_margin")
                or [{"model_id": r["model_id"], "run_id": r["run_id"]} for r in data["results"]]
                != job.get("candidates")):
            raise ValueError("Evaluation result mismatch")
    return data


def list_reports(root):
    reports = []
    for path in (Path(root) / "comparison_reports").glob("*.json"):
        try:
            data = load_report(root, path.stem)
            reports.append({"report_id": path.stem, "created_at": data["created_at"],
                            "comparison_plan_id": data["comparison_plan_id"],
                            "candidates": [{"model_id": r["model_id"], "run_id": r["run_id"]}
                                           for r in data["results"]]})
        except (OSError, ValueError, TypeError, KeyError):
            LOG.warning("Ignoring invalid comparison report %s", path)
    return sorted(reports, key=lambda r: r["report_id"], reverse=True)


def public_report(root, report_id):
    data = load_report(root, report_id)
    return {**data, "results": [{k: v for k, v in r.items() if k != "samples"}
                                for r in data["results"]]}


class EvaluationJobs:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.status_dir = self.root / "status" / "evaluation"
        self.state_file = self.status_dir / "job.json"
        self.lock = threading.RLock()
        self.process = None
        self.watcher = None
        self.stop_reason = None
        self.closing = False

    def _read(self):
        if not self.state_file.exists():
            return {"state": "IDLE"}
        data = json.loads(training.read_json(self.state_file))
        if (not isinstance(data, dict) or data.get("state") not in
                {"RUNNING", "COMPLETE", "FAILED", "CANCELLED", "INTERRUPTED"}
                or not training.valid_run_id(data.get("report_id"))
                or not plans.valid_id(data.get("comparison_plan_id"))):
            raise ValueError("Invalid evaluation job state")
        return data

    def _write(self, job):
        self.status_dir.mkdir(parents=True, exist_ok=True)
        training.write_json(self.state_file, job)

    def recover(self):
        with self.lock:
            self.closing = False
            job = self._read()
            if job["state"] == "RUNNING":
                job.update(state="INTERRUPTED", completed_at=training.now())
                self._write(job)

    def _command(self, job):
        command = [sys.executable, "-m", "comparison_evaluation", "--data", str(self.root),
                   "--comparison-plan", job["comparison_plan_id"], "--report-id", job["report_id"],
                   "--threshold", str(job["threshold"]), "--margin", str(job["min_margin"])]
        for candidate in job["candidates"]:
            command.extend(["--candidate", candidate["model_id"], candidate["run_id"]])
        return command

    def start(self, plan_id, refs):
        with self.lock:
            if self.closing or self.process is not None or self._read()["state"] == "RUNNING":
                raise RuntimeError("Evaluation worker busy or shutting down")
            if not isinstance(refs, list) or len(refs) != 2:
                raise ValueError("Select exactly two candidates")
            available = {(r["model_id"], r["run_id"]) for r in list_candidates(self.root, plan_id)}
            pairs = []
            for r in refs:
                if not isinstance(r, dict):
                    raise ValueError("Invalid candidate")
                pair = (r.get("model_id"), r.get("run_id"))
                if not all(isinstance(v, str) for v in pair) or pair not in available:
                    raise ValueError("Candidate not available for this plan")
                pairs.append(pair)
            if pairs[0] == pairs[1]:
                raise ValueError("Select two distinct candidates")
            threshold = float(os.getenv("SPEAKER_THRESHOLD", "0.65"))
            margin = float(os.getenv("SPEAKER_MARGIN", "0.05"))
            if not math.isfinite(threshold) or not math.isfinite(margin):
                raise ValueError("Invalid recognition thresholds")
            job = {"state": "RUNNING", "comparison_plan_id": plan_id,
                   "report_id": training.new_run_id(), "started_at": training.now(),
                   "threshold": threshold, "min_margin": margin,
                   "candidates": [{"model_id": mid, "run_id": rid} for mid, rid in pairs]}
            self.status_dir.mkdir(parents=True, exist_ok=True)
            training.write_json(request_path(self.root, job["report_id"]), job)
            self._write(job)
            self.stop_reason = None
            try:
                with (self.status_dir / (job["report_id"] + ".log")).open("xb") as log:
                    self.process = subprocess.Popen(self._command(job), stdin=subprocess.DEVNULL,
                                                    stdout=log, stderr=subprocess.STDOUT)
            except Exception:
                job.update(state="FAILED", completed_at=training.now(), error="Cannot start evaluation worker")
                self._write(job)
                raise
            self.watcher = threading.Thread(target=self._watch, args=(self.process, job), daemon=True)
            self.watcher.start()
            return dict(job)

    def _watch(self, process, job):
        code = process.wait()
        with self.lock:
            try:
                if code == 0:
                    report = load_report(self.root, job["report_id"])
                    if (report["comparison_plan_id"] != job["comparison_plan_id"]
                            or report.get("threshold") != job["threshold"]
                            or report.get("min_margin") != job["min_margin"]
                            or [{"model_id": r["model_id"], "run_id": r["run_id"]} for r in report["results"]]
                            != job["candidates"]):
                        raise ValueError("Evaluation result mismatch")
                    job["state"] = "COMPLETE"
                else:
                    job["state"] = self.stop_reason or "FAILED"
                    if not self.stop_reason:
                        job["error"] = "Evaluation failed; see private log"
                job.update(completed_at=training.now(), exit_code=code)
                self._write(job)
            except (OSError, ValueError, TypeError, KeyError) as exc:
                LOG.error("Cannot finalize evaluation: %s", exc)
                try:
                    job.update(state=self.stop_reason or "FAILED", completed_at=training.now(),
                               error="Cannot validate evaluation report", exit_code=code)
                    self._write(job)
                except OSError:
                    LOG.error("Cannot persist evaluation status")
            finally:
                self.process = None

    def stop(self, reason="CANCELLED"):
        with self.lock:
            if reason == "INTERRUPTED":
                self.closing = True
            process, watcher = self.process, self.watcher
            if process is None:
                return False
            self.stop_reason = reason
            if process.poll() is None:
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)
        if watcher:
            watcher.join(timeout=1)
        return True

    def shutdown(self):
        self.stop("INTERRUPTED")

    def status(self):
        with self.lock:
            job = self._read()
            progress = None
            if job.get("report_id"):
                log = self.status_dir / (job["report_id"] + ".log")
                if log.is_file():
                    with log.open("rb") as stream:
                        stream.seek(max(0, log.stat().st_size - 65536))
                        lines = stream.read().decode("utf-8", errors="replace")
                    matches = re.findall(r"Evaluated ([a-z0-9_]+) ([0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}) (\d+)/(\d+)", lines)
                    if matches:
                        mid, rid, processed, total = matches[-1]
                        progress = {"model_id": mid, "run_id": rid, "processed": int(processed), "total": int(total)}
            return {"job": job, "progress": progress}
