import os
from dataclasses import dataclass, field
from typing import Optional

import cv2
import numpy as np

from . import config, pipeline, restore
from .matcher import score_matrix
from .store import append_csv

POLICIES = ("gated", "never", "always")


@dataclass
class Result:
    photo: str
    enrolled: bool = False
    decision: str = ""                    # "as is", "restored" or "rejected"
    reason: str = ""                      # why it was rejected, or which restoration was used
    problem: str = ""                     # short key for a rejection: unreadable, several_faces, poor_quality, no_face,
                                          # restore_failed, matches_other
    person: str = ""
    warnings: list = field(default_factory=list)
    flags: list = field(default_factory=list)   # short keys for the warnings: similar_other, low_own, drift
    det_score: Optional[float] = None     # of the image that was embedded
    face_size: Optional[float] = None
    code_norm: Optional[float] = None
    drift: Optional[float] = None         # cosine between the codes before and after restoration (1 = unchanged)
    own_similarity: Optional[float] = None    # best match against this person's earlier references
    other_similarity: Optional[float] = None  # best match against any OTHER enrolled person
    other_person: str = ""
    restore_seconds: Optional[float] = None


def _pick(faces, use_largest):
    # Returns (face, problem). An enrolment photo must show exactly one face unless the user says otherwise.
    if not faces:
        return None, "no face found"
    if len(faces) > 1 and not use_largest:
        return None, (f"{len(faces)} faces found. Crop the photo to the right person, "
                      "or add --largest to take the biggest face")
    return pipeline.largest(faces), ""


def below_floor(face):
    """Why a detected face is below the quality floor, or "" when it is not (results/quality_floor)."""
    if config.FLOOR_FACE_PX is not None and face.size < config.FLOOR_FACE_PX:
        return f"the face is only {face.size:.0f} pixels across (at least {config.FLOOR_FACE_PX} are needed)"
    if config.FLOOR_DET_SCORE is not None and face.det_score < config.FLOOR_DET_SCORE:
        return (f"the face is too unclear (detector score {face.det_score:.2f}, "
                f"at least {config.FLOOR_DET_SCORE} is needed)")
    return ""


def enrol_photo(store, name, photo, policy=None, method=None, use_largest=False,
                age=None, note="", force=False, progress=print):
    policy = policy or config.DEFAULT_POLICY
    method = method or config.DEFAULT_METHOD
    if policy not in POLICIES:
        raise ValueError(f"unknown policy {policy!r}")
    # photo is a file path, or (label, picture) for a webcam frame. A webcam frame only ever exists in
    # memory: it is never written to disk, and only its code is kept, like any other photo (FR5).
    label, img = photo if isinstance(photo, tuple) else (os.path.basename(photo), None)
    result = Result(photo=label, person=store.find_name(name) or name.strip())

    def finish(reason="", problem=""):
        if reason:
            result.decision, result.reason, result.problem = "rejected", reason, problem
        _log(store, result, policy, method, age)
        return result

    if img is None:
        img = cv2.imread(photo) if isinstance(photo, str) else None
    if img is None:
        return finish("the file could not be read as an image", "unreadable")


    faces = pipeline.detect(img)
    face, problem = _pick(faces, use_largest)
    if faces and face is None:
        return finish(problem, "several_faces")                   # several faces: ask, do not guess
    original_code = None
    if face is not None:
        original_code, norm = pipeline.embed(img, face)
        result.det_score, result.face_size, result.code_norm = face.det_score, face.size, norm

    if face is not None and policy == "gated":
        low = below_floor(face)
        if low:                                                   # found, but too poor to make a safe template
            return finish(f"{low}. Its code would make a poor template. Please use a sharper or closer photo",
                          "poor_quality")

    needs_restoring = policy == "always" or (policy == "gated" and face is None)
    if policy == "never" and face is None:
        return finish("no face found, and restoration is switched off", "no_face")

    code = original_code
    if needs_restoring:
        progress(f"  restoring {result.photo} ({method}). This takes about a minute on this laptop...")
        try:
            candidates, seconds = restore.restore(img, method)
        except restore.RestoreError as e:
            return finish(f"restoration failed: {e}", "restore_failed")
        result.restore_seconds = round(seconds, 1)

        code = None
        for label, restored in candidates:                        # best choice first
            # Always check with the NORMAL detector again. It catches silent restoration failures (Project 16).
            r_face, problem = _pick(pipeline.detect(restored), use_largest)
            if r_face is None:
                continue
            code, norm = pipeline.embed(restored, r_face)         # embedded with the normal pipeline, so only the restoration differs
            result.det_score, result.face_size, result.code_norm = r_face.det_score, r_face.size, norm
            result.decision, result.reason = "restored", label
            break
        del candidates                                            # the restored pictures are not kept anywhere
        if code is None:
            return finish("no usable face even after restoration. Please use another photo of this person", "no_face")
        if original_code is not None:
            result.drift = float(original_code @ code)            # identity drift caused by the restoration
    else:
        result.decision = "as is"

    names, scores = score_matrix(code, store.gallery(), "max")
    threshold = store.settings["threshold"]
    for person, score in zip(names, scores[0]):
        if person == result.person:
            result.own_similarity = float(score)
        elif result.other_similarity is None or score > result.other_similarity:
            result.other_similarity, result.other_person = float(score), person

    if result.other_similarity is not None and result.other_similarity >= threshold and not force:
        return finish(f"this face matches {result.other_person} ({result.other_similarity:.2f}), who is already enrolled "
                      "under another name. Check the photo, or add --force if they really are two people",
                      "matches_other")
    if result.other_similarity is not None and result.other_similarity >= config.DUPLICATE_WARNING:
        result.flags.append("similar_other")
        result.warnings.append(f"looks similar to {result.other_person} ({result.other_similarity:.2f}). "
                               "Check that this photo shows the right person")
    if result.own_similarity is not None and result.own_similarity < threshold:
        result.flags.append("low_own")
        result.warnings.append(f"only {result.own_similarity:.2f} similar to {result.person}'s earlier photos. "
                               "That is normal across a long age gap, but check it is the same person")
    if result.drift is not None and result.drift < 0.5:
        result.flags.append("drift")
        result.warnings.append(f"restoration changed the face a lot (drift {result.drift:.2f})")

    info = {"decision": result.decision, "method": result.reason if result.decision == "restored" else "",
            "det_score": _round(result.det_score), "code_norm": _round(result.code_norm, 2),
            "drift": _round(result.drift), "age_in_photo": age, "note": note}
    result.person = store.add(result.person, code, info)
    result.enrolled = True
    return finish()


def _round(value, digits=3):
    return None if value is None else round(float(value), digits)


def _log(store, r, policy, method, age):
    from datetime import datetime
    append_csv(store.path(config.ENROL_LOG), {
        "time": datetime.now().isoformat(timespec="seconds"),
        "person": r.person,
        "photo": r.photo,
        "policy": policy,
        "method_requested": method,
        "decision": r.decision,
        "detail": r.reason,
        "det_score": _round(r.det_score),
        "face_size_px": _round(r.face_size, 0),
        "code_norm": _round(r.code_norm, 2),
        "drift_before_after": _round(r.drift),
        "own_similarity": _round(r.own_similarity),
        "other_similarity": _round(r.other_similarity),
        "restore_seconds": r.restore_seconds,
        "age_in_photo": age,
        "warnings": " | ".join(r.warnings),
    })
