# =============================================================================
# unit_tests.py: the unit test cases of the test plan (report section 5.2.1)
# =============================================================================
# Each case gives an input to one program (module) of the memory aid, states the
# expected message or output (taken from the requirements and the code's own
# rules), runs it, and records the actual output and Passed or Failed.
#
#   python unit_tests.py           runs every case (about 3 minutes, restoration included)
#
# Everything runs on throwaway galleries in a temporary folder, deleted at the
# end. Results: results\unit_tests\results.json and results\unit_tests\results.md
# =============================================================================

import glob
import json
import os
import shutil
import tempfile
import time

import cv2
import numpy as np

from memory_aid import config, enrolment, live, pipeline, ui
from memory_aid.calibrate import calibrate, threshold_for
from memory_aid.matcher import Answer, identify
from memory_aid.store import Store

HERE = os.path.dirname(os.path.abspath(__file__))
LADDER = os.path.join(os.path.dirname(HERE), "Simple FYP Progression")
DAMAGED = os.path.join(LADDER, "restoration", "damaged")
LEE = sorted(glob.glob(os.path.join(LADDER, "Lee", "*.png")))
OUT = os.path.join(HERE, "results", "unit_tests")

CASES = []                         # (program, tc, inputs, expected, actual, status)


def check(program, tc, inputs, expected, actual, rule="equal"):
    ok = (actual == expected) if rule == "equal" else str(actual).startswith(str(expected))
    CASES.append({"program": program, "tc": tc, "inputs": inputs, "expected": str(expected), "actual": str(actual),
                  "status": "Passed" if ok else "Failed"})
    print(f"  {program} {tc}: {'Passed' if ok else 'FAILED'}  ({actual})", flush=True)


def photo(name):
    return os.path.join(DAMAGED, name)


def two_faces(big, small):
    """A test picture with two people side by side (the first one larger)."""
    a = cv2.imread(big)
    b = cv2.imread(small)
    a = cv2.resize(a, (380, 380))
    b = cv2.resize(b, (190, 190))
    canvas = np.full((460, 680, 3), 255, np.uint8)
    canvas[40:420, 30:410] = a
    canvas[135:325, 460:650] = b
    return canvas


def below_floor_photo():
    """An AgeDB photo damaged with noise level 4. In the quality floor test its detector score was 0.61."""
    import benchmark as bm
    import quality_floor as qf
    name = "2383_AlainDelon_60_m.jpg"
    z = np.load(bm.cache_file("agedb"))
    face_px = float(dict(zip([str(n) for n in z["names"]], z["quality"]))[name][2])
    return qf.degrade(cv2.imread(os.path.join(bm.DATASETS["agedb"], name)), "noise", 4, face_px)


def enrolment_cases(tmp):
    print("enrolment.py", flush=True)
    store = Store(os.path.join(tmp, "enrolment"))
    p = "enrolment.py"
    shown = lambda r: ui.plain(r)[0]                               # the message the family member sees

    bad = os.path.join(tmp, "notes.jpg")
    with open(bad, "w") as f:
        f.write("this is a text file, not a picture")
    r = enrolment.enrol_photo(store, "Lee", bad, progress=lambda *a: None)
    check(p, "TC1", {"Photo": "A text file named notes.jpg", "Name / option": "Lee"},
          "This file could not be opened as a picture.", shown(r))

    r = enrolment.enrol_photo(store, "Lee", photo("clean.png"), progress=lambda *a: None)
    check(p, "TC2", {"Photo": "clean.png (clear photo of Lee)", "Name / option": "Lee"},
          "Added. The photo was clear enough to use as it is.", shown(r))

    group = two_faces(photo("real_2_age48.png"), photo("clean.png"))
    r = enrolment.enrol_photo(store, "Person A", ("group photo", group), progress=lambda *a: None)
    check(p, "TC3", {"Photo": "A photo of two people", "Name / option": "Person A"},
          "Not added. This photo shows more than one person. Please crop it to one person.", shown(r))

    r = enrolment.enrol_photo(store, "Person A", ("group photo", group), use_largest=True, progress=lambda *a: None)
    check(p, "TC4", {"Photo": "The same photo of two people",
                     "Name / option": "Person A, with --largest (command line only)"},
          "Added. The photo was clear enough to use as it is.", shown(r))

    r = enrolment.enrol_photo(store, "Person B", ("noisy photo", below_floor_photo()), progress=lambda *a: None)
    check(p, "TC5", {"Photo": "A very noisy photo in which a face is still found (detector score 0.61)",
                     "Name / option": "Person B"},
          "Not added. The face in this photo is too small or too unclear to recognise safely. "
          "Please try a sharper photo, or take one with the camera if the person is here.", shown(r))

    r = enrolment.enrol_photo(store, "Tan", photo("damaged_L1.png"), progress=lambda *a: None)
    check(p, "TC6", {"Photo": "damaged_L1.png (another photo of Lee)", "Name / option": "Tan (a different name)"},
          "Not added. This looks like Lee, who is already added.", shown(r))

    r = enrolment.enrol_photo(store, "Tan", photo("damaged_L1.png"), force=True, progress=lambda *a: None)
    check(p, "TC7", {"Photo": "damaged_L1.png", "Name / option": "Tan, after answering Yes to \"Is it really a "
                                                                   "different person?\""},
          "Added. The photo was clear enough to use as it is. Please check: it looks a little like Lee.", shown(r))
    store.remove("Tan")

    t = time.perf_counter()
    r = enrolment.enrol_photo(store, "Lee", photo("damaged_L3.png"), progress=lambda *a: None)
    check(p, "TC8", {"Photo": "damaged_L3.png (old photo damage level 3, no face found)", "Name / option": "Lee"},
          "Added. The photo was repaired first.", shown(r) + f" [{r.reason}, {time.perf_counter() - t:.0f} s]",
          rule="starts")

    r = enrolment.enrol_photo(store, "Lee", photo("damaged_L4.png"), progress=lambda *a: None)
    check(p, "TC9", {"Photo": "damaged_L4.png (old photo damage level 4)", "Name / option": "Lee"},
          "Not added. No face could be found, even after repairing the photo. Please try another photo.", shown(r))

    r = enrolment.enrol_photo(store, "Lee", photo("damaged_L3.png"), policy="never", progress=lambda *a: None)
    check(p, "TC10", {"Photo": "damaged_L3.png", "Name / option": "Lee, with --policy never (command line only)"},
          "REJECTED: no face found, and restoration is switched off", f"REJECTED: {r.reason}")

    files = sorted(os.listdir(store.dir))
    images = [f for f in files if os.path.splitext(f)[1].lower() in (".png", ".jpg", ".jpeg", ".bmp")]
    check(p, "TC11", {"Photo": "Look inside the data folder after TC1 to TC10", "Name / option": ""},
          "No photograph in the data folder", "No photograph in the data folder" if not images else
          f"Photographs found: {', '.join(images)}")


def matcher_cases():
    print("matcher.py", flush=True)
    p = "matcher.py"
    e = np.eye(512, dtype=np.float32)
    a = identify(e[0], {}, 0.3)
    check(p, "TC1", {"Gallery": "Nobody enrolled", "Probe and threshold": "Any face, threshold 0.30"},
          "Not sure (no name)", "Not sure (no name)" if a.name is None else f"Named {a.name}")
    a = identify(e[0], {"A": e[[0]]}, 0.3)
    check(p, "TC2", {"Gallery": "A, one code", "Probe and threshold": "The same code as A, threshold 0.30"},
          "Named A, score 1.00", f"Named {a.name}, score {a.score:.2f}")
    a = identify(e[1], {"A": e[[0]]}, 0.3)
    check(p, "TC3", {"Gallery": "A, one code", "Probe and threshold": "A face unlike A (score 0), threshold 0.30"},
          "Not sure (no name), best guess A, score 0.00",
          f"{'Not sure (no name)' if a.name is None else 'Named ' + a.name}, best guess {a.best}, score {a.score:.2f}")
    probe = np.zeros(512, np.float32)
    probe[0], probe[1] = 0.5, np.sqrt(0.75)
    a = identify(probe, {"A": e[[0]]}, 0.5)
    check(p, "TC4", {"Gallery": "A, one code", "Probe and threshold": "Score exactly 0.50, threshold 0.50"},
          "Named A (a score equal to the threshold is accepted)",
          f"Named {a.name} (a score equal to the threshold is accepted)" if a.name else "Not sure (no name)")
    a = identify(e[0], {"A": e[[0, 1]]}, 0.3, "max")
    b = identify(e[0], {"A": e[[0, 1]]}, 0.3, "mean")
    check(p, "TC5", {"Gallery": "A, two codes from different ages",
                     "Probe and threshold": "The same as A's first code, max rule then mean rule"},
          "Max rule score 1.00, mean rule score 0.71", f"Max rule score {a.score:.2f}, mean rule score {b.score:.2f}")
    probe = np.zeros(512, np.float32)
    probe[0], probe[2] = 0.6, 0.5
    probe[3] = np.sqrt(1 - 0.36 - 0.25)
    a = identify(probe, {"A": e[[0]], "B": e[[2]]}, 0.3)
    check(p, "TC6", {"Gallery": "A and B", "Probe and threshold": "Scores 0.60 for A and 0.50 for B, threshold 0.30"},
          "Named A, runner up B (0.50)", f"Named {a.name}, runner up {a.runner_up} ({a.runner_up_score:.2f})")


def calibrate_and_live_cases(tmp):
    print("calibrate.py", flush=True)
    p = "calibrate.py"
    scores = np.arange(1, 101) / 100
    t = threshold_for(scores, 0.01)
    check(p, "TC1", {"Input": "100 stranger scores (0.01 to 1.00)", "Target": "At most 1% of strangers named"},
          "Threshold 0.991, 1 of 100 strangers at or above it",
          f"Threshold {t:.3f}, {int((scores >= t).sum())} of 100 strangers at or above it")

    empty = Store(os.path.join(tmp, "empty"))
    try:
        calibrate(empty)
        actual = "No error"
    except ValueError as ex:
        actual = f"Error: {ex}"
    check(p, "TC2", {"Input": "A gallery with nobody enrolled", "Target": "1%"},
          "Error: nobody is enrolled yet, so there is nothing to calibrate against", actual)

    store = Store(os.path.join(tmp, "live"))
    quiet = lambda *a: None
    for f in LEE[:2]:
        enrolment.enrol_photo(store, "Lee", f, progress=quiet)
    enrolment.enrol_photo(store, "Person C", photo("real_3_age48.png"), progress=quiet)
    store.set_info("Lee", relationship="your grandson", about="He is studying at APU.")
    rec = calibrate(store)
    check(p, "TC3", {"Input": "A gallery of Lee (two photos) and Person C (one photo)", "Target": "1%"},
          "Threshold saved, set on 2140 strangers and checked on 2141 others, calibration up to date",
          f"Threshold saved, set on {rec['strangers_used_to_set']} strangers and checked on "
          f"{rec['strangers_used_to_test']} others, calibration "
          f"{'up to date' if store.calibration_is_current() else 'out of date'}"
          f" (threshold {rec['threshold']}, {100 * rec['measured_fpir']:.2f}% of the checking strangers named)",
          rule="starts")

    print("live.py", flush=True)
    p = "live.py"
    r = live.recognise(np.zeros((480, 640, 3), np.uint8), store)
    check(p, "TC1", {"Camera picture": "Nobody in view (a black picture)", "Gallery": "Lee and Person C"},
          "I cannot see a face", r["speech"])
    r = live.recognise(two_faces(photo("real_1_age46.png"), LEE[-1]), store)
    check(p, "TC2", {"Camera picture": "Two people in view", "Gallery": "Lee and Person C"},
          "One person at a time, please", r["speech"])
    r = live.recognise(cv2.imread(LEE[-1]), store)
    lee_ms = r["ms"]
    check(p, "TC3", {"Camera picture": "Lee (a photo not used for enrolment)", "Gallery": "Lee and Person C"},
          "This is Lee, your grandson. He is studying at APU.", r["speech"])
    live.log_request(store, r)
    r = live.recognise(cv2.imread(photo("real_1_age46.png")), store)
    check(p, "TC4", {"Camera picture": "A stranger who is not enrolled", "Gallery": "Lee and Person C"},
          "I am not sure who this is", r["speech"])
    check(p, "TC5", {"Camera picture": "(sentence only) name Mei, relationship and reminder given",
                     "Gallery": "your granddaughter, She visits on Sundays."},
          "This is Mei, your granddaughter. She visits on Sundays.",
          live.sentence("Mei", {"relationship": "your granddaughter", "about": "She visits on Sundays."}))
    check(p, "TC6", {"Camera picture": "(sentence only) name Mei, no details", "Gallery": "none"},
          "This is Mei", live.sentence("Mei", {"relationship": "", "about": ""}))
    level = live.confidence(Answer("Lee", 0.6, "Lee", "Person C", store.settings["threshold"] + 0.05), store)
    check(p, "TC7", {"Camera picture": "An answer where the runner up also passes the threshold",
                     "Gallery": "Lee and Person C"},
          "Borderline match, It also looks like Person C.", f"{level[0].capitalize()} match, {level[1]}")
    with open(store.path(config.LIVE_LOG), encoding="utf-8") as f:
        log = f.read()
    check(p, "TC8", {"Camera picture": "Read the recognition log after TC3", "Gallery": ""},
          "One line with time, outcome, scores and response time, and no name",
          "One line with time, outcome, scores and response time, and no name"
          if "Lee" not in log and len(log.strip().splitlines()) == 2 else f"Log was: {log!r}")
    return store, lee_ms


def store_cases(tmp):
    print("store.py", flush=True)
    p = "store.py"
    rng = np.random.default_rng(0)
    code = lambda: (lambda v: v / np.linalg.norm(v))(rng.normal(size=512).astype(np.float32))
    store = Store(os.path.join(tmp, "store"))
    store.add("Lee", code(), {})
    check(p, "TC1", {"Action": "Look up \"lee\" in small letters", "Gallery": "Lee"}, "Lee", store.find_name("lee"))
    store.add("LEE", code(), {})
    check(p, "TC2", {"Action": "Add a second photo under \"LEE\"", "Gallery": "Lee"},
          "1 person (Lee) with 2 photos", f"{len(store.names())} person ({', '.join(store.names())}) with "
                                          f"{len(store.gallery()['Lee'])} photos")
    check(p, "TC3", {"Action": "Save details for \"Ali\", who is not enrolled", "Gallery": "Lee"},
          "Refused (False)", f"{'Refused' if not store.set_info('Ali', 'friend') else 'Saved'} "
                             f"({store.set_info('Ali', 'friend')})")
    store.set_info("Lee", "your grandson", "He is studying at APU.")
    removed = store.remove("Lee")
    reopened = Store(store.dir)
    check(p, "TC4", {"Action": "Remove Lee, then open the gallery again", "Gallery": "Lee, 2 photos, with details"},
          "2 photos removed, nobody left, no details left, no problems found",
          f"{removed} photos removed, {'nobody left' if not reopened.names() else 'people left'}, "
          f"{'no details left' if not reopened.people else 'details left'}, "
          f"{'no problems found' if not reopened.problems() else '; '.join(reopened.problems())}")
    check(p, "TC5", {"Action": "Remove \"Ali\", who is not enrolled", "Gallery": "Empty"},
          "0 photos removed", f"{store.remove('Ali')} photos removed")


def main():
    start = time.perf_counter()
    tmp = tempfile.mkdtemp(prefix="memory_aid_unit_")
    try:
        pipeline.warm_up()
        enrolment_cases(tmp)
        matcher_cases()
        calibrate_and_live_cases(tmp)
        store_cases(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(OUT, exist_ok=True)
    meta = {"date": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(time.perf_counter() - start),
            "passed": sum(c["status"] == "Passed" for c in CASES), "total": len(CASES)}
    with open(os.path.join(OUT, "results.json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "cases": CASES}, f, indent=2)
    lines = [f"# Unit test results ({meta['date']})", "", f"{meta['passed']} of {meta['total']} passed.", ""]
    for prog in dict.fromkeys(c["program"] for c in CASES):
        lines += [f"## {prog}", "", "| TC | Input | Expected | Actual | Status |", "|---|---|---|---|---|"]
        for c in (c for c in CASES if c["program"] == prog):
            inp = "; ".join(f"{k}: {v}" for k, v in c["inputs"].items() if v)
            lines.append(f"| {c['tc']} | {inp} | {c['expected']} | {c['actual']} | {c['status']} |")
        lines.append("")
    with open(os.path.join(OUT, "results.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"\n{meta['passed']} of {meta['total']} passed in {meta['seconds']} s. Written to {OUT}")


if __name__ == "__main__":
    main()
