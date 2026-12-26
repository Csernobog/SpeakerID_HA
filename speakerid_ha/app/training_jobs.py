"""One manual training subprocess per app; no activation or automatic retrain."""
from __future__ import annotations

import json
import logging
from pathlib import Path
import re
import subprocess
import sys
import threading

import model_descriptor as models
import training_run as training
import comparison_plan

LOG = logging.getLogger(__name__)


class TrainingJobs:
    def __init__(self, data_root):
        self.root = Path(data_root).resolve()
        self.status_dir = self.root / "status" / "training"
        self.state_file = self.status_dir / "job.json"
        self.lock = threading.RLock()
        self.process = None
        self.watcher = None
        self.stop_reason = None
        self.closing = False

    def _read(self):
        if not self.state_file.exists():
            return {"state": "IDLE"}
        state = json.loads(self.state_file.read_text(encoding="utf-8"))
        if (not isinstance(state, dict) or state.get("state") not in
                {"RUNNING", "CANDIDATE", "FAILED", "CANCELLED", "INTERRUPTED"}
                or not training.valid_run_id(state.get("run_id"))
                or state.get("model_id") not in models.catalog()):
            raise ValueError("Invalid training job state")
        return state

    def _write(self, state):
        self.status_dir.mkdir(parents=True, exist_ok=True)
        training.write_json(self.state_file, state)

    def _manifest(self, job):
        return models.model_paths(self.root, job["model_id"])["training_runs"] / job["run_id"] / "manifest.json"

    def _mark_interrupted_manifest(self, job, reason):
        path = self._manifest(job)
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("state") == "TRAINING":
                data.update(state=reason, completed_at=training.now())
                training.write_json(path, data)

    def recover(self):
        """Startup only: never resume or activate a previously interrupted run."""
        with self.lock:
            self.closing = False
            job = self._read()
            if job["state"] == "RUNNING":
                try:
                    self._mark_interrupted_manifest(job, "INTERRUPTED")
                except (OSError, ValueError) as exc:
                    LOG.warning("Cannot mark interrupted manifest: %s", exc)
                job.update(state="INTERRUPTED", completed_at=training.now())
                self._write(job)

    def available_models(self):
        path = self.root / "model_descriptor.json"
        if not path.is_file():
            return []
        registry = models.load(path)
        installed = registry.get("installed_models", {})
        if not isinstance(installed, dict):
            raise ValueError("Invalid installed model registry")
        return [{"id": mid, "version": data["version"]} for mid, data in models.catalog().items()
                if isinstance(installed.get(mid), dict)
                and installed[mid].get("sha256") == data["sha256"]
                and models.model_paths(self.root, mid)["model"].is_file()]

    def _command(self, job, holdout):
        command = [sys.executable, "-m", "training_run", "--data", str(self.root),
                "--model-id", job["model_id"], "--run-id", job["run_id"],
                "--holdout-file", str(holdout), "--threads", "1"]
        if job.get("comparison_plan_id"):
            command.extend(["--comparison-plan", job["comparison_plan_id"]])
        return command

    def start(self, model_id, holdout_ids=(), plan_id=None):
        with self.lock:
            if self.closing or self.process is not None:
                raise RuntimeError("Training worker is busy or shutting down")
            if self._read()["state"] == "RUNNING":
                raise RuntimeError("Unrecovered training job")
            if model_id not in {m["id"] for m in self.available_models()}:
                raise ValueError("Model is not installed")
            if (not isinstance(holdout_ids, (list, tuple)) or len(holdout_ids) > 10000
                    or any(not isinstance(s, str) or not re.fullmatch(r"[0-9a-f]{20}", s) for s in holdout_ids)):
                raise ValueError("Invalid holdout sample IDs")
            holdout_count = len(set(holdout_ids))
            if plan_id is not None:
                if holdout_ids:
                    raise ValueError("Comparison plan and manual holdout cannot be combined")
                plan = comparison_plan.load(self.root, plan_id)
                holdout_count = len(plan["holdout_samples"])
            run_id = training.new_run_id()
            job = {"state": "RUNNING", "model_id": model_id, "run_id": run_id,
                   "started_at": training.now(), "holdout_count": holdout_count}
            if plan_id is not None:
                job["comparison_plan_id"] = plan_id
            self.status_dir.mkdir(parents=True, exist_ok=True)
            holdout = self.status_dir / (run_id + ".holdout.json")
            training.write_json(holdout, sorted(set(holdout_ids)))
            self._write(job)
            self.stop_reason = None
            try:
                with (self.status_dir / (run_id + ".log")).open("xb") as log:
                    self.process = subprocess.Popen(self._command(job, holdout),
                                                    stdin=subprocess.DEVNULL,
                                                    stdout=log, stderr=subprocess.STDOUT)
            except Exception:
                job.update(state="FAILED", completed_at=training.now(), error="Cannot start training worker")
                self._write(job)
                raise
            self.watcher = threading.Thread(target=self._watch, args=(self.process, job), daemon=True)
            self.watcher.start()
            return dict(job)

    def _watch(self, process, job):
        code = process.wait()
        with self.lock:
            try:
                path = self._manifest(job)
                manifest = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
                if (code == 0 and manifest.get("state") == "CANDIDATE"
                        and manifest.get("run_id") == job["run_id"]
                        and manifest.get("model_id") == job["model_id"]
                        and manifest.get("comparison_plan_id") == job.get("comparison_plan_id")):
                    job["state"] = "CANDIDATE"
                elif self.stop_reason:
                    job["state"] = self.stop_reason
                    self._mark_interrupted_manifest(job, self.stop_reason)
                else:
                    job["state"] = "FAILED"
                    self._mark_interrupted_manifest(job, "FAILED")
                    job["error"] = "Training failed; see private training log"
                job.update(completed_at=training.now(), exit_code=code)
                self._write(job)
            except (OSError, ValueError, KeyError) as exc:
                LOG.error("Cannot finalize training status: %s", exc)
                try:
                    job.update(state=self.stop_reason or "FAILED", completed_at=training.now(),
                               error="Cannot validate training worker result", exit_code=code)
                    self._write(job)
                except OSError:
                    # Preserve the original RUNNING record for startup recovery.
                    LOG.error("Cannot persist failed training status")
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
        if watcher is not None:
            watcher.join(timeout=1)
        return True

    def shutdown(self):
        self.stop("INTERRUPTED")

    def status(self):
        with self.lock:
            job = self._read()
            progress = None
            if job.get("run_id"):
                log = self.status_dir / (job["run_id"] + ".log")
                if log.is_file():
                    with log.open("rb") as stream:
                        stream.seek(max(0, log.stat().st_size - 65536))
                        lines = stream.read().decode("utf-8", errors="replace")
                    matches = re.findall(r"Processed (\d+)/(\d+); cache hits (\d+)", lines)
                    if matches:
                        processed, total, hits = map(int, matches[-1])
                        progress = {"processed": processed, "total": total, "cache_hits": hits}
            return {"job": job, "progress": progress, "models": self.available_models()}
