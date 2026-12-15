import math
import os
from datetime import datetime

import numpy as np

from . import config
from .matcher import score_matrix


def wilson(k, n, z=1.96):
    if n == 0:
        return 0.0, 1.0
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def stranger_pool():
    if not (os.path.exists(config.LFW_CODES) and os.path.exists(config.LFW_PATHS)):
        raise FileNotFoundError("the LFW code cache was not found in the calibration folder (see LFW_CODES in config.py)")
    codes = np.load(config.LFW_CODES)
    paths = open(config.LFW_PATHS).read().splitlines()
    seen, rows = set(), []
    for i, p in enumerate(paths):
        person = os.path.basename(os.path.dirname(p))             # the folder name is the person's name
        if person not in seen and not np.isnan(codes[i]).any():
            seen.add(person)
            rows.append(i)                                        # one photo per person, so the strangers are independent
    return codes[rows].astype(np.float32)


_pool = None                      # the strangers, read once
_levels = {}                      # the confidence levels for the gallery as it is now


def confidence_levels(store):
    """The two score levels behind the confidence shown with a name: "good" is the score that fewer than
    1 in 1,000 strangers reach against this gallery, "strong" is the highest score any stranger reached.
    Measured on the same LFW strangers as the calibration, and worked out again whenever the gallery changes.
    Returns None when there is nothing to measure against."""
    global _pool
    gallery = store.gallery()
    if not gallery:
        return None
    key = (store.fingerprint(), store.settings["rule"], round(float(store.codes.sum()), 4))
    if key not in _levels:
        try:
            if _pool is None:
                _pool = stranger_pool()
        except FileNotFoundError:
            return None
        best = score_matrix(_pool, gallery, store.settings["rule"])[1].max(axis=1)
        others = best[best < config.CONFIDENCE_SAME_PICTURE]          # without copies of an enrolled picture
        _levels.clear()
        _levels[key] = {"good": threshold_for(best, config.CONFIDENCE_GOOD_FPIR), "strong": float(others.max()),
                        "strangers": len(best), "same_picture_left_out": int(len(best) - len(others))}
    return _levels[key]


def threshold_for(best_scores, target):
    # the lowest threshold that lets at most target x n strangers through (a score AT the threshold is accepted)
    ordered = np.sort(best_scores)[::-1]                          # highest first
    allowed = int(math.floor(target * len(ordered)))
    return math.floor(float(ordered[allowed]) * 1000) / 1000 + 0.001   # just above the first stranger who must be rejected


def calibrate(store, target=None):
    target = config.DEFAULT_FPIR if target is None else target
    gallery = store.gallery()
    if not gallery:
        raise ValueError("nobody is enrolled yet, so there is nothing to calibrate against")
    rule = store.settings["rule"]

    pool = stranger_pool()
    order = np.random.default_rng(config.CALIBRATION_SEED).permutation(len(pool))
    half = len(pool) // 2
    _, scores = score_matrix(pool, gallery, rule)
    best = scores.max(axis=1)                                     # each stranger's best score against the whole gallery
    set_on, test_on = best[order[:half]], best[order[half:]]

    threshold = threshold_for(set_on, target)
    wrong = int((test_on >= threshold).sum())
    low, high = wilson(wrong, len(test_on))

    record = {
        "date": datetime.now().isoformat(timespec="seconds"),
        "gallery": store.fingerprint(),
        "rule": rule,
        "target_fpir": target,
        "threshold": round(threshold, 3),
        "strangers_used_to_set": int(len(set_on)),
        "strangers_used_to_test": int(len(test_on)),
        "false_positives_on_test": wrong,
        "measured_fpir": round(wrong / len(test_on), 5),
        "measured_fpir_ci95": [round(low, 5), round(high, 5)],
        "highest_stranger_score": round(float(best.max()), 3),
        "pool": "LFW, one photo per person (Project 13 cache)",
    }
    store.settings["threshold"] = record["threshold"]
    store.settings["calibration"] = record
    store.save_settings()
    return record
