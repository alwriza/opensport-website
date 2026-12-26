"""Matching predictions to gold labels, and precision/recall/F1. No database, no I/O:
evaluate.py (gold vs stored predictions) and kaggle/finetune.py (gold vs a model run) share it."""

from __future__ import annotations

from dataclasses import dataclass

CLASSES = ["pass", "drive", "cross", "shot", "header", "tackle", "block", "throw_in"]


@dataclass
class Label:
    t: float
    cls: str
    team: str


@dataclass
class Pred:
    t: float
    cls: str
    confidence: float
    cluster: int | None


def match(labels: list[Label], preds: list[Pred], tol: float) -> list[tuple[Label, Pred | None, Pred | None]]:
    """Pairs (label, pred) per class; unmatched labels come with pred None, unmatched preds with label None."""
    out: list = []
    for cls in CLASSES:
        free = [l for l in labels if l.cls == cls]
        for p in sorted((p for p in preds if p.cls == cls), key=lambda p: -p.confidence):
            near = [l for l in free if abs(l.t - p.t) <= tol]
            if near:
                best = min(near, key=lambda l: abs(l.t - p.t))
                free.remove(best)
                out.append((best, p, None))
            else:
                out.append((None, None, p))
        out += [(l, None, None) for l in free]
    return out


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3)}
