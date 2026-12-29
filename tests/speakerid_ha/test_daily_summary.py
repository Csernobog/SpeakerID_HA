"""Portable daily advisory scheduling and migrated capture timestamp checks."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import os
from unittest.mock import patch

import daily_summary as daily
import lifecycle
import family_descriptor
import device_policy


def test():
    cutoff = "2026-12-18T10:00:00+00:00"
    files = {"20261218T095959_000000Z_studysat_Hey_Jarvis.wav",
             "20261218T100000_000000Z_studysat_Hey_Jarvis.wav",
             "20261218T100000_000001Z_kitchensat_Okay_Nabu.wav",
             "20261219T120000_000000Z_DemoSatellite_Okay_Nabu.wav",
             "unknown.wav"}
    assert daily.inventory_since(files,cutoff)=={"new_since_training":2,"unknown_capture_time":1}
    assert daily.inventory_since(files,None)["new_since_training"] is None
    assert daily.inventory_since(files,"2026-12-18T10:00:00")["new_since_training"] is None
    assert daily.inventory_since(files,"2026-12-18T11:00:00+01:00")["new_since_training"]==2
    assert daily.inventory_since(files,"2026-12-17T00:00:00Z")["new_since_training"]==4
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        recognition={"recognition_ready":True,"profiles_created_at":cutoff,"trained_sample_count":30}
        with patch.object(family_descriptor,"FILE",root/"family.json"),patch.object(device_policy,"POLICY_FILE",root/"policy.json"),patch.dict(os.environ,{"MWW_SAMPLE_DIR":str(root),"MWW_LABEL_FILE":str(root/"labels.json")}):
            family_descriptor.initialize(root/"missing.json")
            device_policy.initialize()
            (root/"pending").mkdir()
            for name in files:
                p=root/"pending"/name
                p.touch()
                # Restored files may all share a new filesystem timestamp.
                os.utime(p,(1800000000,1800000000))
            snapshot=lifecycle.snapshot(recognition)
            assert snapshot["samples"]["total"]==5
            assert snapshot["samples"]["new_since_training"]==2
            assert snapshot["samples"]["unknown_capture_time"]==1
    calls=[]
    scans=[]
    def notify(action,body):
        calls.append((action,body))
    def inventory():
        scans.append(True)
        return snapshot
    now=datetime(2026,12,19,10,tzinfo=timezone.utc)
    state=daily.step({},True,now,inventory,notify)
    assert state["visible"] and state["last_sent_at"]==now.isoformat()
    assert len(calls)==len(scans)==1
    msg=calls[0][1]["message"]
    assert daily.ADVICE in msg and "Összes hangminta: 5" in msg
    assert "Az aktív profilokhoz felhasznált minták: 30" in msg
    assert "Az aktív tanítás óta gyűjtött minták: 2" in msg
    assert calls[0][1]["notification_id"]==daily.NOTIFICATION_ID
    for minutes in (5,10,60,1439):
        # Persisted state survives process restart, no full inventory scanning.
        assert daily.step(dict(state),True,now+timedelta(minutes=minutes),inventory,notify)==state
    assert len(calls)==len(scans)==1
    next_state=daily.step(state,True,now+timedelta(hours=24),inventory,notify)
    assert len(calls)==len(scans)==2
    assert calls[-1][1]["notification_id"]==calls[0][1]["notification_id"]
    disabled=daily.step(next_state,False,now+timedelta(hours=25),inventory,notify)
    assert not disabled["visible"] and calls[-1][0]=="dismiss"
    assert daily.step(disabled,False,now+timedelta(hours=26),inventory,notify)==disabled
    assert daily.step(disabled,True,now+timedelta(hours=26),inventory,notify)==disabled
    assert len(calls)==3 and len(scans)==2
    def failure(action,body):
        raise OSError("HA unavailable")
    try:
        daily.step(state,True,now+timedelta(days=2),inventory,failure)
    except OSError:
        pass
    else:
        raise AssertionError("Failed delivery reported success")
    assert state["last_sent_at"]==now.isoformat()
    recovered=daily.step(state,True,now+timedelta(days=2),inventory,notify)
    assert recovered["last_sent_at"]==(now+timedelta(days=2)).isoformat()
    print("DAILY SUMMARY PASS")


if __name__=="__main__":
    test()
