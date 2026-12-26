"""Ingress-only manual training control. Never mounted on the collector."""
import asyncio
from contextlib import asynccontextmanager, contextmanager
import logging
import os
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from training_jobs import TrainingJobs
from candidate_acquisition import CandidateAcquisition
import model_descriptor
import comparison_plan
import evaluation_jobs
import bundle_activation
import speaker_service
import speakerid_storage as storage

LOG = logging.getLogger(__name__)
router = APIRouter(tags=["Model training"])
descriptor = Path(os.getenv("SPEAKER_MODEL_DESCRIPTOR", "/data/model_descriptor.json"))
jobs = TrainingJobs(descriptor.parent)
acquisition = CandidateAcquisition(descriptor)
evaluations = evaluation_jobs.EvaluationJobs(descriptor.parent)
heavy_lock = threading.RLock()
activation_busy = threading.Event()


@contextmanager
def exclusive_start():
    if not heavy_lock.acquire(blocking=False):
        raise RuntimeError("Another model operation is starting")
    try:
        yield
    finally:
        heavy_lock.release()



@asynccontextmanager
async def lifespan(app):
    acquisition.recover()
    try:
        jobs.recover()
    except (OSError, ValueError) as exc:
        LOG.warning("Training job recovery unavailable: %s", exc)
    try:
        evaluations.recover()
    except (OSError, ValueError) as exc:
        LOG.warning("Evaluation job recovery unavailable: %s", exc)
    try:
        yield
    finally:
        await asyncio.gather(asyncio.to_thread(jobs.shutdown),
                             asyncio.to_thread(acquisition.shutdown),
                             asyncio.to_thread(evaluations.shutdown))


class StartTraining(BaseModel):
    model_id: str
    holdout_ids: list[str] = Field(default_factory=list)
    comparison_plan_id: str | None = None


@router.get("/model-training", response_class=HTMLResponse)
def page():
    return HTMLResponse(Path(__file__).with_name("model_training.html").read_text(encoding="utf-8"))


@router.get("/api/model-training")
def status():
    try:
        result = jobs.status()
        result["acquisition"] = acquisition.status()
        result["evaluation_running"] = evaluations.status()["job"]["state"] == "RUNNING"
        result["activation_running"] = activation_busy.is_set()
        installed = {m["id"] for m in result["models"]}
        result["catalog"] = [{"id": m["id"], "version": m["version"],
                              "installed": m["id"] in installed}
                             for m in model_descriptor.catalog().values()]
        return result
    except (OSError, ValueError) as exc:
        LOG.warning("Training status unavailable: %s", exc)
        raise HTTPException(503, "Training status unavailable")


@router.post("/api/model-training/start")
def start(body: StartTraining):
    try:
        with exclusive_start():
            storage.require_heavy()
            if evaluations.status()["job"]["state"] == "RUNNING":
                raise RuntimeError("Evaluation is running")
            return jobs.start(body.model_id, body.holdout_ids, body.comparison_plan_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except OSError:
        raise HTTPException(503, "Cannot start training")


@router.post("/api/model-training/cancel")
def cancel():
    return {"cancel_requested": jobs.stop()}


class DownloadModel(BaseModel):
    model_id: str


@router.post("/api/model-training/download")
def download(body: DownloadModel):
    try:
        with exclusive_start():
            storage.require_heavy()
            return acquisition.start(body.model_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except OSError:
        raise HTTPException(503, "Model descriptor not ready")


@router.post("/api/model-training/download-cancel")
def download_cancel():
    return {"cancel_requested": acquisition.cancel()}


@router.get("/api/model-training/plans")
def plans():
    return {"plans": comparison_plan.list_plans(jobs.root)}


@router.post("/api/model-training/plans")
def create_plan():
    try:
        with exclusive_start():
            storage.require_heavy()
            return comparison_plan.create(jobs.root)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except OSError:
        raise HTTPException(503, "Comparison plan could not be saved")


class CandidateRef(BaseModel):
    model_id: str
    run_id: str


class StartEvaluation(BaseModel):
    comparison_plan_id: str
    candidates: list[CandidateRef]


@router.get("/model-comparison", response_class=HTMLResponse)
def comparison_page():
    return HTMLResponse(Path(__file__).with_name("model_comparison.html").read_text(encoding="utf-8"))


@router.get("/api/model-comparison/candidates")
def comparison_candidates(plan_id: str):
    try:
        return {"candidates": evaluation_jobs.list_candidates(evaluations.root, plan_id)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError:
        raise HTTPException(503, "Candidates unavailable")


@router.get("/api/model-comparison")
def comparison_status():
    try:
        result = evaluations.status()
        result["training_running"] = jobs.status()["job"]["state"] == "RUNNING"
        result["activation_running"] = activation_busy.is_set()
        return result
    except (OSError, ValueError):
        raise HTTPException(503, "Evaluation status unavailable")


@router.post("/api/model-comparison/start")
def start_evaluation(body: StartEvaluation):
    try:
        with exclusive_start():
            storage.require_heavy()
            if jobs.status()["job"]["state"] == "RUNNING":
                raise RuntimeError("Training is running")
            return evaluations.start(body.comparison_plan_id, [r.model_dump() for r in body.candidates])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc
    except OSError:
        raise HTTPException(503, "Cannot start evaluation")


@router.post("/api/model-comparison/cancel")
def cancel_evaluation():
    return {"cancel_requested": evaluations.stop()}


@router.get("/api/model-comparison/reports")
def reports():
    return {"reports": evaluation_jobs.list_reports(evaluations.root)}


@router.get("/api/model-comparison/reports/{report_id}")
def report(report_id: str):
    try:
        return evaluation_jobs.public_report(evaluations.root, report_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except OSError:
        raise HTTPException(503, "Report unavailable")


class ActivateCandidate(CandidateRef):
    expected_active_id: str | None
    confirmed: bool


class RollbackCandidate(BaseModel):
    expected_active_id: str | None
    expected_previous_id: str
    confirmed: bool


def other_model_work():
    return (jobs.status()["job"]["state"] == "RUNNING"
            or evaluations.status()["job"]["state"] == "RUNNING"
            or acquisition.status()["state"] == "DOWNLOADING")


@router.get("/model-activation", response_class=HTMLResponse)
def activation_page():
    return HTMLResponse(Path(__file__).with_name("model_activation.html").read_text(encoding="utf-8"))


@router.get("/api/model-activation")
def activation_state():
    try:
        result = speaker_service.activation_status()
        result["busy"] = activation_busy.is_set()
        result["other_work"] = other_model_work()
        return result
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(503, "Activation status unavailable")


@router.get("/api/model-activation/candidates")
def activation_candidates():
    try:
        return {"candidates": bundle_activation.list_candidates(descriptor)}
    except (OSError, ValueError):
        raise HTTPException(503, "Candidates unavailable")


def switch_operation(confirmed, callback):
    if not confirmed:
        raise HTTPException(422, "Explicit confirmation required")
    try:
        with exclusive_start():
            storage.require_heavy()
            if other_model_work():
                raise RuntimeError("Training, evaluation or download is running")
            activation_busy.set()
            try:
                return {"active": bundle_activation.bundle_summary(callback())}
            finally:
                activation_busy.clear()
    except (ValueError, KeyError, TypeError) as exc:
        LOG.warning("Bundle validation failed: %s", exc)
        raise HTTPException(422, "Bundle validation failed; active recognition unchanged") from exc
    except RuntimeError as exc:
        LOG.warning("Bundle switch rejected: %s", exc)
        raise HTTPException(409, str(exc)) from exc
    except Exception as exc:
        LOG.warning("Bundle switch failed: %s", exc)
        raise HTTPException(503, "Bundle switch failed; see app log") from exc


@router.post("/api/model-activation/activate")
def activate(body: ActivateCandidate):
    return switch_operation(body.confirmed, lambda: speaker_service.activate_bundle(
        body.model_id, body.run_id, body.expected_active_id))


@router.post("/api/model-activation/rollback")
def rollback(body: RollbackCandidate):
    return switch_operation(body.confirmed, lambda: speaker_service.rollback_bundle(
        body.expected_active_id, body.expected_previous_id))
