"""Portable activation selection and stale-browser guard tests."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import bundle_activation as ba
import model_descriptor as md
import training_run as tr


def test():
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        descriptor=root/"model_descriptor.json"
        data={"schema_version":1,"legacy_observation":None,"active_bundle":None,
              "installed_models":{mid:{} for mid in md.catalog()}}
        md._save(descriptor,data)
        manager=ba.BundleManager(descriptor,lambda *_:None)
        status=manager.selection_status()
        assert status["can_activate"] and not status["can_rollback"]
        assert status["registry_matches_runtime"]
        # Completed runs both with and without a comparison plan are selectable.
        for mid in md.catalog():
            rid=tr.new_run_id()
            p=md.model_paths(root,mid)["training_runs"]/rid/"manifest.json"
            p.parent.mkdir(parents=True)
            tr.write_json(p,{"schema_version":1,"state":"CANDIDATE","model_id":mid,
                             "run_id":rid,"model_sha256":md.catalog()[mid]["sha256"],
                             "profile_speakers":["PERSON_A"],"trained_counts":{"PERSON_A":3},
                             "comparison_plan_id":None if mid==md.LEGACY_ID else "fixture"})
        rid=tr.new_run_id()
        p=md.model_paths(root,md.LEGACY_ID)["training_runs"]/rid/"manifest.json"
        p.parent.mkdir(parents=True)
        tr.write_json(p,{"state":"FAILED","run_id":rid})
        assert len(ba.list_candidates(descriptor))==2
        assert {c["comparison_plan_id"] for c in ba.list_candidates(descriptor)}=={None,"fixture"}
        current={"id":"current","model_id":md.LEGACY_ID,"origin":"legacy_import"}
        previous={"id":"previous","model_id":md.CORRECTED_ID,"origin":"training_run"}
        data.update(active_bundle=current,previous_bundle=previous)
        md._save(descriptor,data)
        manager.active=(SimpleNamespace(),current)
        status=manager.selection_status()
        assert status["can_activate"] and status["can_rollback"] and status["registry_matches_runtime"]
        assert status["previous"]["id"]=="previous"
        with patch.object(ba,"stage_candidate") as stage:
            try: manager.activate(md.CORRECTED_ID,rid,expected_active="stale")
            except RuntimeError: pass
            else: raise AssertionError("Stale activation accepted")
            stage.assert_not_called()
        with patch.object(manager,"_switch") as switch:
            for a,b in (("stale","previous"),("current","stale")):
                try: manager.rollback(a,b)
                except RuntimeError: pass
                else: raise AssertionError("Stale rollback accepted")
            switch.assert_not_called()
            manager.rollback("current","previous")
            switch.assert_called_once_with(previous,"USER_ROLLBACK")
        manager.active=(SimpleNamespace(),None)
        status=manager.selection_status()
        assert not status["can_activate"] and not status["can_rollback"]
        assert not status["registry_matches_runtime"]
    print("ACTIVATION CONTROL PASS")


if __name__=="__main__":
    test()
