"""Portable worker lifecycle and report selection fixture."""
import json
from pathlib import Path
import tempfile
import sys
import time
from unittest.mock import patch

import comparison_plan as cp
import evaluation_jobs as ej
import model_descriptor as md
import training_run as tr

WORKER = """
import json, sys, time
from pathlib import Path
root, job = Path(sys.argv[1]), json.loads(sys.argv[2])
a,b = job['candidates']
print('Evaluated '+a['model_id']+' '+a['run_id']+' 2/4', flush=True)
while not (root/'finish').exists(): time.sleep(.02)
if (root/'fail').exists(): sys.exit(1)
p = root/'comparison_reports'/(job['report_id']+'.json')
p.parent.mkdir(parents=True, exist_ok=True)
report = dict(schema_version=1,report_id=job['report_id'],created_at='test',
    comparison_plan_id=job['comparison_plan_id'],threshold=job['threshold'],
    min_margin=job['min_margin'],results=[dict(c,samples=[{'fixture':True}]) for c in job['candidates']])
if (root/'mismatch').exists(): report['threshold']=-999
p.write_text(json.dumps(report))
"""


def until(predicate):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(.025)
    raise AssertionError("Evaluation worker did not reach expected state")


def test():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        # Candidate listing is an index only; numerical engine independently
        # validates complete candidate/plan artifacts before scoring.
        plan = dict(schema_version=1,created_at="test",policy="per-person-content-sha256-20pct-v1")
        pid = cp.identity(plan)
        path = cp.path_for(root,pid)
        path.parent.mkdir()
        tr.write_json(path,plan)
        refs = []
        for mid in md.catalog():
            rid = tr.new_run_id()
            p = md.model_paths(root,mid)["training_runs"]/rid/"manifest.json"
            p.parent.mkdir(parents=True)
            tr.write_json(p,dict(schema_version=1,model_id=mid,run_id=rid,state="CANDIDATE",
                                 comparison_plan_id=pid,trained_counts={"PERSON_A":3}))
            refs.append(dict(model_id=mid,run_id=rid))
        assert len(ej.list_candidates(root,pid))==2
        jobs=ej.EvaluationJobs(root)
        assert jobs.status()["job"]["state"]=="IDLE"
        for invalid in ([refs[0],refs[0]], [refs[0],dict(model_id="wrong",run_id=refs[1]["run_id"])]):
            try: jobs.start(pid,invalid)
            except ValueError: pass
            else: raise AssertionError("Invalid candidate accepted")
        def command(job):
            return [sys.executable,"-c",WORKER,str(root),json.dumps(job)]
        with patch.object(jobs,"_command",side_effect=command):
            try:
                job=jobs.start(pid,refs)
                assert job["state"]=="RUNNING"
                until(lambda: jobs.status()["progress"] is not None)
                p=jobs.status()["progress"]
                assert p==dict(**refs[0],processed=2,total=4)
                try: jobs.start(pid,refs)
                except RuntimeError: pass
                else: raise AssertionError("Concurrent evaluation accepted")
                (root/"finish").touch()
                until(lambda: jobs.status()["job"]["state"]=="COMPLETE")
                assert len(ej.list_reports(root))==1
                assert all("samples" not in r for r in ej.public_report(root,job["report_id"])["results"])
                (root/"finish").unlink()
                cancelled=jobs.start(pid,refs)
                until(lambda: jobs.status()["progress"] is not None)
                assert jobs.stop()
                until(lambda: jobs.status()["job"]["state"]=="CANCELLED")
                assert not ej.report_path(root,cancelled["report_id"]).exists()
                failed=jobs.start(pid,refs)
                until(lambda: jobs.status()["progress"] is not None)
                (root/"fail").touch();(root/"finish").touch()
                until(lambda: jobs.status()["job"]["state"]=="FAILED")
                assert not ej.report_path(root,failed["report_id"]).exists()
                (root/"fail").unlink();(root/"finish").unlink()
                mismatch=jobs.start(pid,refs)
                until(lambda: jobs.status()["progress"] is not None)
                (root/"mismatch").touch();(root/"finish").touch()
                until(lambda: jobs.status()["job"]["state"]=="FAILED")
                assert len(ej.list_reports(root))==1
                try: ej.public_report(root,mismatch["report_id"])
                except ValueError: pass
                else: raise AssertionError("Mismatched report exposed")
                (root/"mismatch").unlink();(root/"finish").unlink()
                interrupted=jobs.start(pid,refs)
                until(lambda: jobs.status()["progress"] is not None)
                jobs.shutdown()
                until(lambda: jobs.status()["job"]["state"]=="INTERRUPTED")
                assert not ej.report_path(root,interrupted["report_id"]).exists()
                try: jobs.start(pid,refs)
                except RuntimeError: pass
                else: raise AssertionError("Start during shutdown accepted")
            finally:
                jobs.shutdown()
        jobs._write(dict(interrupted,state="RUNNING"))
        recovered=ej.EvaluationJobs(root);recovered.recover()
        assert recovered.status()["job"]["state"]=="INTERRUPTED"
        assert len(ej.list_reports(root))==1
    print("EVALUATION JOBS PASS")


if __name__=="__main__":
    test()
