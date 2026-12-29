"""Actual trainer orchestration, real synthetic WAVs, mocked native extractor."""
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import wave

import numpy as np
import family_descriptor as fd
import model_descriptor as md
import speaker_trainer as st
import training_run as tr


def test():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        samples = root / "samples/pending"
        samples.mkdir(parents=True)
        model = root / "source.onnx"
        model.write_bytes(b"fixture")
        digest = md.sha256_file(model)
        catalog = md.catalog()
        catalog[md.LEGACY_ID].update(sha256=digest, size_bytes=model.stat().st_size)
        (root / "family_descriptor.json").write_text(json.dumps({
            "schema_version": 1, "persons": [fd.person("PERSON_A", "Speaker A", [])]}))
        labels = {}
        for i in range(4):
            name = f"20261219T00000{i}_000000Z_test_Hey_Jarvis.wav"
            with wave.open(str(samples / name), "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                w.writeframes((1000*np.sin(np.arange(16000)*0.1)).astype("<i2").tobytes())
            labels[hashlib.sha256(name.encode()).hexdigest()[:20]] = {
                "file": name, "label": "PERSON_A", "speaker_id": "PERSON_A"}
        (root / "samples/labels.json").write_text(json.dumps(labels))
        calls = []

        class FakeExtractor:
            def __init__(self, *args):
                pass

            def __call__(self, audio):
                calls.append(len(audio))
                vector = np.zeros(192, dtype=np.float32)
                vector[0] = 1
                return vector

        with patch.object(md, "_CATALOG", catalog), patch.object(st, "Extractor", FakeExtractor):
            descriptor = root / "model_descriptor.json"
            md.initialize(descriptor, model, root / "missing")
            md.stage_model(descriptor, model, digest)
            holdout = [next(iter(labels))]
            r = tr.run_training(root, md.LEGACY_ID, holdout)
            first = json.loads((r / "manifest.json").read_text())
            assert first["state"] == "CANDIDATE" and first["trained_counts"] == {"PERSON_A": 3}
            assert len(calls) == 3
            r = tr.run_training(root, md.LEGACY_ID, holdout)
            assert json.loads((r / "manifest.json").read_text())["state"] == "CANDIDATE"
            assert len(calls) == 3  # embeddings reused, new profiles created
            # Identical filename, file size and timestamp but different WAV content.
            changed = samples / labels[first["used_ids"][0]]["file"]
            before = changed.stat()
            raw = bytearray(changed.read_bytes())
            raw[-1] ^= 1
            changed.write_bytes(raw)
            import os
            os.utime(changed, ns=(before.st_atime_ns, before.st_mtime_ns))
            tr.run_training(root, md.LEGACY_ID, holdout)
            assert len(calls) == 4  # content digest invalidates the stale embedding
    print("TRAINING PIPELINE MOCK EXTRACTOR PASS")


if __name__ == "__main__":
    test()
