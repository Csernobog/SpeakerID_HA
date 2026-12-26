#!/usr/bin/env python3
"""MWW SpeakerID v0.1: immutable WAV + labels.json -> cached embeddings -> speaker profiles.

Uses sherpa-onnx speaker embedding extractor, not end-to-end neural network training.
No changes are made to WAVs, labels.json or the existing capture API.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import wave

import numpy as np
import family_descriptor
import speakerid_storage as storage

ROOT = Path(__file__).resolve().parent
DEFAULT_MODEL = ROOT / "models" / "3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx"
VERSION = 1
MIN_SECONDS = 1.0


def atomic_json(path: Path, obj):
    storage.require_space(1024 * 1024)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wav:
        rate, channels, width = wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
        if (rate, channels, width) != (16000, 1, 2):
            raise ValueError(f"expected mono 16 kHz PCM16, got {rate} Hz/{channels} ch/{width*8} bit")
        frames = wav.readframes(wav.getnframes())
    samples = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if samples.size < int(MIN_SECONDS * 16000):
        raise ValueError(f"short recording ({samples.size/16000:.2f}s; min {MIN_SECONDS:.1f}s)")
    if not np.all(np.isfinite(samples)) or float(np.sqrt(np.mean(samples*samples))) < 0.001:
        raise ValueError("silent or invalid recording")
    return samples


def normalize(a) -> np.ndarray:
    a = np.asarray(a, dtype=np.float32).reshape(-1)
    norm = np.linalg.norm(a)
    if not np.isfinite(norm) or norm < 1e-9:
        raise ValueError("zero/invalid embedding")
    return a / norm


def model_hash(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()


class Extractor:
    def __init__(self, model: Path, threads: int):
        try:
            import sherpa_onnx
        except ImportError as e:
            raise RuntimeError("Missing sherpa-onnx: pip install -r requirements-speaker.txt") from e
        cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(model), num_threads=threads, provider="cpu", debug=False
        )
        if not cfg.validate():
            raise RuntimeError(f"Invalid sherpa-onnx model: {model}")
        self.ext = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)

    def __call__(self, samples: np.ndarray) -> np.ndarray:
        stream = self.ext.create_stream()
        stream.accept_waveform(sample_rate=16000, waveform=samples)
        stream.input_finished()
        return normalize(self.ext.compute(stream))


def safe_sample_path(base: Path, name: str) -> Path:
    path = (base / name).resolve()
    if not path.is_relative_to(base.resolve()) or path.suffix.lower() != ".wav":
        raise ValueError("invalid sample path")
    return path


def entries(labels_file: Path, sample_dir: Path):
    data = json.loads(labels_file.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("labels.json must be an object")
    output = []
    for sample_id, entry in data.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
            continue
        # Mirror training_ui.py: sha256(relative filename)[:20]
        filename = entry["file"]
        if hashlib.sha256(filename.encode("utf-8")).hexdigest()[:20] != sample_id:
            print(f"WARN invalid sample ID: {filename}", file=sys.stderr)
            continue
        try:
            path = safe_sample_path(sample_dir, filename)
        except ValueError:
            print(f"WARN invalid path: {filename}", file=sys.stderr)
            continue
        output.append((sample_id, entry, path))
    return output


def file_fingerprint(path: Path):
    return model_hash(path)


def cached_embedding(sid, path, extractor, cache_dir, fingerprint, model_id):
    cache_path = cache_dir / (sid + ".json")
    if cache_path.is_file():
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            if data.get("fingerprint") == fingerprint and data.get("model_id") == model_id:
                return normalize(data["embedding"]), True
        except (ValueError, OSError, KeyError):
            pass
    emb = extractor(read_wav(path))
    atomic_json(cache_path, {"model_id": model_id, "fingerprint": fingerprint, "embedding": emb.tolist()})
    return emb, False


def device_from_filename(name: str) -> str:
    # YYYYMMDDTHHMMSS_microsecondsZ_<device>_<wake_word>.wav
    p = Path(name).stem.split("_")
    return p[2] if len(p) >= 4 else "unknown"


def train(args):
    sample_dir, labels = args.samples.resolve(), args.labels.resolve()
    print(f"Labels: {labels}\nWAVs:   {sample_dir}")
    items = entries(labels, sample_dir)
    counts = Counter(e.get("label") for _, e, _ in items)
    print("Labels:", dict(counts))
    allowed = family_descriptor.ids(args.family)
    positive = [(sid, e, p) for sid, e, p in items
                if e.get("label") in allowed and e.get("speaker_id") == e.get("label")]
    missing = [e["file"] for _, e, p in positive if not p.is_file()]
    if missing:
        print(f"WARNING missing {len(missing)} WAV(s), first: {missing[:3]}")
    positive = [(sid, e, p) for sid, e, p in positive if p.is_file()]
    if not positive:
        raise RuntimeError("No valid labeled WAVs found. Check --samples path.")
    if not args.model.is_file():
        raise RuntimeError(f"Model missing: {args.model}; see README")
    mid = model_hash(args.model)
    extractor = Extractor(args.model, args.threads)
    vectors = defaultdict(list)
    records, bad, hits = [], [], 0
    for i, (sid, entry, path) in enumerate(positive, 1):
        try:
            emb, cached = cached_embedding(sid, path, extractor, args.cache, file_fingerprint(path), mid)
            hits += int(cached)
            vectors[entry["speaker_id"]].append(emb)
            records.append({"id": sid, "speaker": entry["speaker_id"], "device": device_from_filename(path.name),
                            "embedding": emb.tolist(), "file": entry["file"]})
        except (OSError, ValueError, RuntimeError) as exc:
            bad.append({"file": entry["file"], "reason": str(exc)})
        if i % 20 == 0 or i == len(positive):
            print(f"Processed {i}/{len(positive)}; cache hits {hits}", flush=True)
    profiles = {}
    for speaker, embeddings in sorted(vectors.items()):
        if len(embeddings) < 3:
            print(f"WARNING {speaker} has only {len(embeddings)} usable samples; no profile")
            continue
        center = normalize(np.mean(embeddings, axis=0))
        similarities = [float(np.dot(center, e)) for e in embeddings]
        profiles[speaker] = {"count": len(embeddings), "centroid": center.tolist(),
                             "within_min": min(similarities), "within_mean": float(np.mean(similarities)),
                             "devices": dict(Counter(r["device"] for r in records if r["speaker"] == speaker))}
    if not profiles:
        raise RuntimeError("No speaker with 3+ valid samples; profiles not replaced")
    snapshot = {"version": VERSION, "created_at": datetime.now(timezone.utc).isoformat(),
                "model": str(args.model), "model_sha256": mid, "sample_dir": str(sample_dir),
                "speakers": profiles, "errors": bad,
                "note": "Cosine scores are NOT calibrated probabilities; threshold must be evaluated."}
    atomic_json(args.output, snapshot)
    # Also store embeddings for exploratory leave-one-out, not part of runtime profile.
    atomic_json(args.output.with_name("training_records.json"), {"model_sha256": mid, "records": records})
    print(f"\nProfiles saved: {args.output}")
    for speaker, p in profiles.items():
        print(f" {speaker}: {p['count']} samples, within-mean={p['within_mean']:.3f}, devices={p['devices']}")
    print(f"Rejected WAVs: {len(bad)}")
    if bad:
        for err in bad[:8]:
            print(" REJECT", err)
    print("Do not activate auto-learning or security authorization based on these uncalibrated scores.")


def recognize(args):
    data = json.loads(args.profiles.read_text(encoding="utf-8"))
    if data.get("version") != VERSION:
        raise RuntimeError("Unsupported profile format")
    if not args.model.is_file() or model_hash(args.model) != data.get("model_sha256"):
        raise RuntimeError("Recognition model differs from training model")
    if not data.get("speakers"):
        raise RuntimeError("No speaker profiles")
    ext = Extractor(args.model, args.threads)
    emb = ext(read_wav(args.wav))
    scores = {k: float(np.dot(emb, normalize(v["centroid"]))) for k, v in data["speakers"].items()}
    ranking = sorted(scores.items(), key=lambda p: p[1], reverse=True)
    top, score = ranking[0]
    margin = score - ranking[1][1] if len(ranking) > 1 else None
    # Conservative demo rule only: both absolute threshold and winner margin.
    accepted = score >= args.threshold and (margin is None or margin >= args.margin)
    print(json.dumps({"speaker": top if accepted else "UNKNOWN", "best_candidate": top,
                      "cosine_score": round(score, 4), "margin": None if margin is None else round(margin, 4),
                      "scores": {k: round(v, 4) for k,v in ranking},
                      "threshold": args.threshold, "min_margin": args.margin,
                      "calibrated": False}, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(description="MWW SpeakerID trainer v0.1")
    sub = ap.add_subparsers(dest="command", required=True)
    t = sub.add_parser("train", help="Compute cached embeddings and rebuild speaker centroids")
    t.add_argument("--family", type=Path, default=family_descriptor.FILE)
    t.add_argument("--samples", type=Path, default=ROOT/"samples"/"pending")
    t.add_argument("--labels", type=Path, default=ROOT/"samples"/"labels.json")
    t.add_argument("--cache", type=Path, default=ROOT/"speaker_data"/"cache")
    t.add_argument("--output", type=Path, default=ROOT/"speaker_data"/"profiles.json")
    r = sub.add_parser("identify", help="Experimental identification of a WAV file")
    r.add_argument("wav", type=Path)
    r.add_argument("--profiles", type=Path, default=ROOT/"speaker_data"/"profiles.json")
    r.add_argument("--threshold", type=float, default=0.65, help="UNVALIDATED exploratory threshold")
    r.add_argument("--margin", type=float, default=0.05, help="UNVALIDATED winner-vs-runner-up gap")
    for p in (t, r):
        p.add_argument("--model", type=Path, default=DEFAULT_MODEL)
        p.add_argument("--threads", type=int, default=1)
    a = ap.parse_args()
    try:
        if a.command == "train": train(a)
        else: recognize(a)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

