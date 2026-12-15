from dataclasses import dataclass
from typing import Optional

import numpy as np

RULES = ("max", "mean")


def template(codes):
    avg = codes.mean(axis=0)
    return avg / np.linalg.norm(avg)


def person_scores(probes, codes, rule):
    if rule == "max":
        return (probes @ codes.T).max(axis=1)         # the best single reference
    if rule == "mean":
        return probes @ template(codes)               # one averaged template
    raise ValueError(f"unknown rule {rule!r}")


def score_matrix(probes, gallery, rule):
    # every probe against every enrolled person. Returns (names, scores with shape (m, people))
    names = list(gallery)
    probes = np.atleast_2d(probes)
    if not names:
        return names, np.zeros((len(probes), 0), np.float32)
    return names, np.stack([person_scores(probes, gallery[n], rule) for n in names], axis=1)


@dataclass
class Answer:
    name: Optional[str]           # None means "not sure"
    score: float                  # the best person's score
    best: Optional[str]           # the best person, even when below the threshold
    runner_up: Optional[str]
    runner_up_score: float


def identify(probe, gallery, threshold, rule="max"):
    names, scores = score_matrix(probe, gallery, rule)
    if not names:
        return Answer(None, 0.0, None, None, 0.0)
    row = scores[0]
    order = np.argsort(row)[::-1]                     # highest score first
    best, best_score = names[order[0]], float(row[order[0]])
    second = (names[order[1]], float(row[order[1]])) if len(names) > 1 else (None, 0.0)
    return Answer(best if best_score >= threshold else None, best_score, best, *second)
