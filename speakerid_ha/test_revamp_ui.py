"""Portable UI routing, safety and person deletion regression."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import family_descriptor as family
import family_ui
import revamp_ui
import speaker_service
import training_ui
import training_job_ui
import web_app
import addon_app
from test_family_preferences import request


def test():
    assert "LIORA SpeakerID" in web_app.index().body.decode()
    assert "window.SpeakerPanels" in revamp_ui.panel_scripts().body.decode()
    for path in ("/", "/ui/shell.js", "/ui/shell.css", "/ui/panels.js", "/ui/en.json", "/ui/hu.json", "/api/app-health"):
        assert request(web_app.app, "GET", path, host="192.0.2.1").status_code == 403
        assert request(addon_app.app, "GET", path).status_code == 404
    assert request(web_app.app, "GET", "/ui/unknown").status_code == 404
    with TemporaryDirectory() as temp:
        root = Path(temp)
        with patch.object(family, "FILE", root/"family.json"), patch.object(training_ui, "LABEL_FILE", root/"labels.json"), \
             patch.object(training_job_ui, "descriptor", root/"model_descriptor.json"), \
             patch.object(training_job_ui, "other_model_work", return_value=False), \
             patch.object(speaker_service, "PROFILES", root/"profiles.json"), \
             patch.object(speaker_service, "health", return_value={"speakers": ["ACTIVE"]}), \
             patch.object(family_ui, "refresh_family_publication", return_value=True):
            family.save({"schema_version": 1, "persons": [family.person(i, i, []) for i in ("NEW", "LABELED", "ACTIVE", "HISTORY")]})
            training_ui.LABEL_FILE.write_text(json.dumps({"a":{"label":"LABELED","speaker_id":"LABELED"}}))
            manifest=root/"models"/"model"/"training_runs"/"run"/"manifest.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_text(json.dumps({"profile_speakers":["HISTORY"]}))
            for key in ("LABELED","ACTIVE","HISTORY"):
                path="/api/family/person/"+key
                preview=request(web_app.app,"GET",path+"/delete-preview").json()
                assert preview["blockers"]
                assert request(web_app.app,"POST",path+"/delete",{"revision":preview["revision"],"confirmed":True}).status_code==422
            path="/api/family/person/NEW"
            preview=request(web_app.app,"GET",path+"/delete-preview").json()
            assert not preview["blockers"]
            assert request(web_app.app,"POST",path+"/delete",{"revision":preview["revision"],"confirmed":False}).status_code==422
            family.upsert("NEW","Changed",[],False)
            assert request(web_app.app,"POST",path+"/delete",{"revision":preview["revision"],"confirmed":True}).status_code==422
            preview=request(web_app.app,"GET",path+"/delete-preview").json()
            assert request(web_app.app,"POST",path+"/delete",{"revision":preview["revision"],"confirmed":True}).status_code==200
            assert "NEW" not in family.ids() and "NEW" in family.load()["retired_person_ids"]
            assert request(web_app.app,"POST","/api/family",{"id":"NEW","display_name":"New","aliases":[]}).status_code==422
            assert manifest.exists() and training_ui.LABEL_FILE.exists()
    print("REVAMP UI ROUTES AND SAFE PERSON DELETION PASS")


if __name__=="__main__":
    test()
