import os
import subprocess
import time
from datetime import datetime

import cv2
import numpy as np

from . import config, pipeline
from .matcher import identify
from .store import append_csv

GREEN, AMBER, BLACK, WHITE = (0, 200, 0), (0, 165, 255), (0, 0, 0), (255, 255, 255)


def recognise(img, store, faces=None):
    # faces: the detections, when the caller has already looked (recognise_group). Otherwise detected here.
    start = time.perf_counter()
    faces = pipeline.detect(img) if faces is None else faces
    answer = None
    details = {"relationship": "", "about": ""}
    if not faces:
        kind, text, speech = "no face", "No face found", "I cannot see a face"
    elif len(faces) > 1:
        # naming the wrong person in a group is the worst outcome, so ask instead (Project 12)
        kind, text, speech = "several faces", "One person at a time", "One person at a time, please"
    else:
        code, _ = pipeline.embed(img, faces[0])
        answer = identify(code, store.gallery(), store.settings["threshold"], store.settings["rule"])
        if answer.name is None:
            kind, text, speech = "not sure", "Not sure", "I am not sure who this is"
        else:
            details = store.info(answer.name)             # who they are to the user, something to remember
            kind, text, speech = "named", answer.name, sentence(answer.name, details)
    ms = (time.perf_counter() - start) * 1000
    level, note = confidence(answer, store) if kind == "named" else ("", "")    # after the timing, so latency stays clean
    return {"kind": kind, "text": text, "speech": speech, "answer": answer, "ms": ms,
            "colour": GREEN if kind == "named" else AMBER, "confidence": level, "confidence_note": note, **details}


def confidence(answer, store):
    """How sure a name is: ("strong" | "good" | "borderline", a short note), or ("", "") when it cannot be judged.
    It is not an accuracy. It says how the score compares with the scores of 4,281 strangers against
    this gallery, and it is never above "borderline" when a second enrolled person also passes the threshold."""
    from .calibrate import confidence_levels
    if answer is None or answer.name is None:
        return "", ""
    if answer.runner_up is not None and answer.runner_up_score >= store.settings["threshold"]:
        return "borderline", f"It also looks like {answer.runner_up}."
    levels = confidence_levels(store)
    if levels is None:
        return "", ""
    if answer.score > levels["strong"]:
        return "strong", ""
    if answer.score >= levels["good"]:
        return "good", ""
    return "borderline", "Close to the limit. Please check."


def recognise_all(img, store, size=config.SCREEN_DET_SIZE, max_faces=config.SCREEN_MAX_FACES,
                  min_face=config.SCREEN_MIN_FACE, found=None):
    # Video call mode uses the defaults. recognise_group passes the camera's own limits and its detections.
    start = time.perf_counter()
    found = sorted(pipeline.detect(img, size) if found is None else found, key=lambda f: -f.size)
    faces, gallery = [], store.gallery()
    for f in found[:max_faces]:
        face = {"box": [float(v) for v in f.bbox], "kind": "too small", "answer": None, "name": None,
                "relationship": "", "about": ""}
        if f.size >= min_face:
            code, _ = pipeline.embed(img, f)
            face["answer"] = identify(code, gallery, store.settings["threshold"], store.settings["rule"])
            face["kind"] = "not sure" if face["answer"].name is None else "named"
        faces.append(face)

    # two faces cannot be the same person: the stronger match keeps the name, the other becomes "not sure"
    best = {}
    for face in faces:
        if face["kind"] == "named":
            name = face["answer"].name
            if name not in best or face["answer"].score > best[name]["answer"].score:
                best[name] = face
    for face in faces:
        face["confidence"] = face["confidence_note"] = ""
        if face["kind"] == "named":
            if best[face["answer"].name] is face:
                face["name"] = face["answer"].name
                face.update(store.info(face["name"]))
                face["confidence"], face["confidence_note"] = confidence(face["answer"], store)
            else:
                face["kind"] = "not sure"

    row = max(1.0, img.shape[0] / 6)                               # faces within one sixth of the height count as one row
    faces.sort(key=lambda f: (round((f["box"][1] + f["box"][3]) / 2 / row), f["box"][0]))
    return {"faces": faces, "left_out": max(0, len(found) - max_faces),
            "ms": (time.perf_counter() - start) * 1000}


def places(n):
    # where each of n faces is, from the left as the user sees them: "On the left", "In the middle", ...
    if n == 2:
        return ["On the left", "On the right"]
    if n == 3:
        return ["On the left", "In the middle", "On the right"]
    order = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth"]
    return [f"{order[i] if i < len(order) else i + 1} from the left" for i in range(n)]


def recognise_group(img, store, mirror=False):
    """One camera request when several people may be in view (the "Several people at once" switch).
    One face (or none) is answered exactly like recognise(). Two or more get the safeguards of video call
    mode: only the largest faces, small faces never named, one name for one face only. mirror=True for a camera
    frame, so "left" and the boxes match the mirrored picture the user sees."""
    start = time.perf_counter()
    found = pipeline.detect(img)                                  # the camera's own detection size, as for one person
    detect_ms = (time.perf_counter() - start) * 1000
    if len(found) < 2:
        result = recognise(img, store, found)
        result["ms"] += detect_ms
        return result

    result = recognise_all(img, store, None, config.GROUP_MAX_FACES, config.GROUP_MIN_FACE, found)
    result["ms"] += detect_ms
    width = img.shape[1]
    for f in result["faces"]:
        if mirror:
            x1, y1, x2, y2 = f["box"]
            f["box"] = [width - x2, y1, width - x1, y2]
    result["faces"].sort(key=lambda f: f["box"][0] + f["box"][2])   # left to right only: people stand at different heights
    for f, place in zip(result["faces"], places(len(result["faces"]))):
        f["place"] = place

    said = [f"I can see {len(result['faces'])} people"]
    for f in result["faces"]:
        if f["kind"] == "named":
            said.append(f"{f['place']}, {f['name']}" + (f", {f['relationship']}" if f["relationship"] else ""))
        elif f["kind"] == "not sure":
            said.append(f"{f['place']}, I am not sure who this is")
        else:
            said.append(f"{f['place']}, too far away to tell")
    if result["left_out"]:
        said.append("There are more people I did not check")
    result.update(kind="group", speech=". ".join(said) + ".", answer=None)
    return result


def log_screen(store, result, source="screen"):
    # one line per check: how many faces and how many were named. No names, no picture.
    # source is "screen" for video call mode, "camera" for several people in front of the camera.
    named = sum(f["kind"] == "named" for f in result["faces"])
    scores = [f["answer"].score for f in result["faces"] if f["answer"] is not None]
    append_csv(store.path(config.LIVE_LOG), {
        "time": datetime.now().isoformat(timespec="seconds"),
        "outcome": f"{source}: {named} named of {len(result['faces'])} faces",
        "best_score": "" if not scores else round(max(scores), 3),
        "runner_up_score": "",
        "threshold": store.settings["threshold"],
        "rule": store.settings["rule"],
        "latency_ms": round(result["ms"]),
    })


def sentence(name, details):
    # "This is Mei, your granddaughter. She visits on Sundays."
    said = f"This is {name}"
    if details["relationship"]:
        said += f", {details['relationship']}"
    if details["about"]:
        said += f". {details['about']}"
    return said


def log_request(store, result):
    # The name is deliberately NOT written down. The log is for latency and audit, not a record of visitors (NFR2).
    a = result["answer"]
    append_csv(store.path(config.LIVE_LOG), {
        "time": datetime.now().isoformat(timespec="seconds"),
        "outcome": result["kind"],
        "best_score": "" if a is None else round(a.score, 3),
        "runner_up_score": "" if a is None else round(a.runner_up_score, 3),
        "threshold": store.settings["threshold"],
        "rule": store.settings["rule"],
        "latency_ms": round(result["ms"]),
    })


def speak(text):
    # Windows' built in voice, offline. Started in the background so the preview never freezes.
    # The text travels in an environment variable, so a name can never be read as a command.
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
             "Add-Type -AssemblyName System.Speech; "
             "(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak($env:MEMORY_AID_SAY)"],
            env={**os.environ, "MEMORY_AID_SAY": text},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        pass                                                      # no voice available: the text on screen is enough


def _outlined(img, text, pos, scale, colour, thick):
    cv2.putText(img, text, pos, cv2.FONT_HERSHEY_SIMPLEX, scale, BLACK, thick + 4, cv2.LINE_AA)
    cv2.putText(img, text, pos, cv2.FONT_HERSHEY_SIMPLEX, scale, colour, thick, cv2.LINE_AA)


def summary(latencies):
    if len(latencies) < 2:
        return ""
    rest = np.array(latencies[1:])
    return (f"{len(rest)} requests after the first: median {np.median(rest):.0f} ms, "
            f"95th percentile {np.percentile(rest, 95):.0f} ms, max {rest.max():.0f} ms")


def run(store, voice=True, camera=None):
    if not store.names():
        raise SystemExit("Nobody is enrolled yet. Enrol someone first (see README.md).")
    print("Loading the recognition models...")
    pipeline.warm_up()
    print("Enrolled:", ", ".join(store.names()))
    print(f"Threshold {store.settings['threshold']} ({'calibrated' if store.calibration_is_current() else 'NOT calibrated for this gallery'}),"
          f" rule {store.settings['rule']}")
    print("SPACE = who is this?   V = voice on or off   Q = quit")

    cap = cv2.VideoCapture(config.CAMERA_INDEX if camera is None else camera, cv2.CAP_DSHOW)
    if not cap.isOpened():
        raise SystemExit("The webcam could not be opened.")

    shown, shown_until, latencies = None, 0.0, []
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            now = time.perf_counter()
            display = cv2.flip(frame, 1)                          # mirror first, then draw, so the text stays readable
            h = display.shape[0]

            if shown and now < shown_until:
                _outlined(display, shown["text"], (30, 110), 2.2, shown["colour"], 5)
                line = 150
                if shown["relationship"]:
                    _outlined(display, shown["relationship"], (34, line), 1.0, WHITE, 2)
                    line += 38
                if shown["answer"] is not None:
                    _outlined(display, f"score {shown['answer'].score:.2f}", (34, line), 0.7, WHITE, 2)
            hint = f"SPACE: who is this?    V: voice {'on' if voice else 'off'}    Q: quit"
            _outlined(display, hint, (20, h - 20), 0.6, WHITE, 1)
            cv2.imshow("Memory aid", display)

            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord("v"):
                voice = not voice
            if key == ord(" "):
                shown = recognise(frame, store)                   # the unmirrored frame goes to the recogniser
                shown_until = time.perf_counter() + config.RESULT_SECONDS
                latencies.append(shown["ms"])
                log_request(store, shown)
                a = shown["answer"]
                detail = "" if a is None else f"  best {a.best} {a.score:.3f}, runner up {a.runner_up} {a.runner_up_score:.3f}"
                if shown["confidence"]:
                    detail = f"  ({shown['confidence']} match){detail}"
                print(f"{shown['text']}{detail}  [{shown['ms']:.0f} ms]")
                if voice:
                    speak(shown["speech"])
    finally:
        cap.release()
        cv2.destroyAllWindows()
        if summary(latencies):
            print(summary(latencies))
