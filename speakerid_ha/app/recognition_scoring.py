"""One decision rule for live recognition and offline comparisons."""
import math


def decide(scores, threshold, min_margin):
    ranking = sorted(scores.items(), key=lambda p: p[1], reverse=True)
    if not ranking or not all(math.isfinite(v) for _, v in ranking):
        raise ValueError("No valid speaker scores")
    winner, score = ranking[0]
    margin = score - ranking[1][1] if len(ranking) > 1 else None
    accepted = score >= threshold and (margin is None or margin >= min_margin)
    return {"speaker_id": winner if accepted else "UNKNOWN",
            "best_candidate": winner, "score": round(score, 4),
            "margin": round(margin, 4) if margin is not None else None,
            "scores": {k: round(v, 4) for k, v in ranking},
            "threshold": threshold, "min_margin": min_margin, "calibrated": False}


def classify_embedding(embedding, centers, threshold, min_margin):
    import numpy as np
    return decide({k: float(np.dot(embedding, v)) for k, v in centers.items()},
                  threshold, min_margin)
