"""Portable transactional activation and rollback test with a mock initialized engine."""
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import bundle_activation as ba
import family_descriptor as fd
import model_descriptor as md
import training_run as tr


def test():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        samples = root / "samples" / "pending"
        samples.mkdir(parents=True)
        (root / "family_descriptor.json").write_text(json.dumps({
            "schema_version": 1, "persons": [fd.person("PERSON_A", "Speaker A", [])]}))
        labels = {}
        for i in range(3):
            filename = f"sample-{i}.wav"
            (samples / filename).write_bytes(filename.encode())
            sid = hashlib.sha256(filename.encode()).hexdigest()[:20]
            labels[sid] = {"file": filename, "label": "PERSON_A", "speaker_id": "PERSON_A"}
        (root / "samples" / "labels.json").write_text(json.dumps(labels))
        catalog = md.catalog()
        sources = {}
        for mid in catalog:
            source = root / (mid + ".onnx")
            source.write_bytes(mid.encode())
            catalog[mid].update(sha256=md.sha256_file(source), size_bytes=source.stat().st_size)
            sources[mid] = source
        descriptor = root / "model_descriptor.json"
        profiles = root / "profiles.json"
        vector = [1.0] + [0.0] * 191
        profiles.write_text(json.dumps({"version":1,"model_sha256":catalog[md.LEGACY_ID]["sha256"],
                                        "speakers":{"PERSON_A":{"count":3,"centroid":vector}}}))
        original_profiles = profiles.read_bytes()
        original_model = sources[md.LEGACY_ID].read_bytes()
        def factory(model, profile):
            data = json.loads(profile.read_text())
            return SimpleNamespace(model_sha256=md.sha256_file(model), profile_sha256=md.sha256_file(profile),
                                   centers=data["speakers"])
        with patch.object(md, "_CATALOG", catalog):
            md.initialize(descriptor, sources[md.LEGACY_ID], profiles)
            for mid, source in sources.items():
                md.stage_model(descriptor, source, md.sha256_file(source))
            legacy = md.stage_legacy_bundle(descriptor,sources[md.LEGACY_ID],profiles,
                                           md.sha256_file(sources[md.LEGACY_ID]),md.sha256_file(profiles))
            manager = ba.BundleManager(descriptor,factory)
            assert not manager.restore()
            engine = factory(sources[md.LEGACY_ID],profiles)
            manager.adopt_legacy(engine,legacy)
            assert manager.active == (engine,legacy)
            assert md.load(descriptor)["active_bundle"]==legacy
            def trainer(args):
                rows=json.loads(args.labels.read_text())
                sha=md.sha256_file(args.model)
                args.output.write_text(json.dumps({"version":1,"model_sha256":sha,
                    "speakers":{"PERSON_A":{"count":len(rows),"centroid":vector}}}))
                args.output.with_name("training_records.json").write_text(json.dumps({
                    "model_sha256":sha,"records":[dict(id=sid,speaker=e["label"],file=e["file"],embedding=vector)
                                                for sid,e in rows.items()]}))
            run=tr.run_training(root,md.CORRECTED_ID,trainer=trainer)
            candidate=ba.stage_candidate(descriptor,md.CORRECTED_ID,run.name)
            before=descriptor.read_bytes()
            # Native initialization failed; persisted pointer and live reference unchanged.
            with patch.object(manager,"factory",side_effect=RuntimeError("test init failure")):
                try: manager.activate(md.CORRECTED_ID,run.name)
                except RuntimeError: pass
                else: raise AssertionError("Failed engine activated")
            assert manager.active==(engine,legacy) and descriptor.read_bytes()==before
            # Registry commit failed after native initialization: old engine remains live.
            with patch.object(md,"_save",side_effect=OSError("test disk failure")):
                try: manager.activate(md.CORRECTED_ID,run.name)
                except OSError: pass
                else: raise AssertionError("Uncommitted engine activated")
            assert manager.active==(engine,legacy) and descriptor.read_bytes()==before
            # Successful switch retains original bundle; no source mutation.
            assert manager.activate(md.CORRECTED_ID,run.name)==candidate
            new_engine=manager.active[0]
            assert new_engine is not engine and manager.active[1]==candidate
            assert md.load(descriptor)["previous_bundle"]==legacy
            assert profiles.read_bytes()==original_profiles
            assert sources[md.LEGACY_ID].read_bytes()==original_model
            assert (run/"profiles.json").read_bytes()==(root/candidate["profiles_file"]).read_bytes()
            restarted=ba.BundleManager(descriptor,factory)
            assert restarted.restore() and restarted.active[1]==candidate
            current = restarted.active
            saved = descriptor.read_bytes()
            with patch.object(restarted,"factory",side_effect=RuntimeError("test rollback failure")):
                try: restarted.rollback()
                except RuntimeError: pass
                else: raise AssertionError("Failed rollback activated")
            assert restarted.active == current and descriptor.read_bytes() == saved
            assert restarted.rollback()==legacy
            assert md.load(descriptor)["previous_bundle"]==candidate
            assert restarted.rollback()==candidate
            assert md.load(descriptor)["previous_bundle"]==legacy
            # Do not silently overwrite managed damage. Restart falls back to prior pair.
            (root/candidate["profiles_file"]).write_bytes(b"damaged")
            restored=ba.BundleManager(descriptor,factory)
            assert restored.restore() and restored.state=="RECOVERED_PREVIOUS"
            assert restored.active[1]==legacy
            assert md.load(descriptor)["active_bundle"]==legacy
            assert md.load(descriptor)["previous_bundle"] is None
            try: restored.activate(md.CORRECTED_ID,run.name)
            except ValueError: pass
            else: raise AssertionError("Damaged managed profile overwritten")
            # Untracked working engine must not be discarded without rollback.
            untracked=ba.BundleManager(descriptor,factory)
            untracked.active=(engine,None)
            other=tr.run_training(root,md.CORRECTED_ID,trainer=trainer)
            try: untracked.activate(md.CORRECTED_ID,other.name)
            except RuntimeError: pass
            else: raise AssertionError("Working untracked engine discarded")
            assert untracked.active==(engine,None)
            # A fresh collection-only state can activate its first verified pair.
            data=md.load(descriptor);data["active_bundle"]=None;data["previous_bundle"]=None;md._save(descriptor,data)
            fresh=ba.BundleManager(descriptor,factory)
            first=fresh.activate(md.CORRECTED_ID,other.name)
            assert fresh.active[1]==first and md.load(descriptor)["previous_bundle"] is None
            try: fresh.rollback()
            except ValueError: pass
            else: raise AssertionError("Rollback without previous bundle")
    print("BUNDLE ACTIVATION PASS")


if __name__=="__main__":
    test()
