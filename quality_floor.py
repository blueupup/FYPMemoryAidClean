# =============================================================================
# quality_floor.py: an offline test to set a quality floor for enrolment photos
# =============================================================================
# The question: the quality gate restores a photo only when the detector finds
# no face in it. When the detector DOES find a face in a damaged photo, the photo
# is enrolled as it is. How poor can such a photo be before its code makes a bad
# template, which quality signal shows it, and would restoring it help, or should
# it be refused?
#
#   python quality_floor.py run              damage, detect and embed (carries on after a stop)
#   python quality_floor.py restore          restore a sample of the damaged photos that were detected
#   python quality_floor.py report           the tables in results\quality_floor\tables.md
#
# Protocol
#   * AgeDB people with at least four usable adult photos. One photo per person is
#     drawn at random as the enrolment photo, and the person's other adult photos
#     are the probes ("the person on later visits"). Their codes come from the
#     benchmark cache, so only the enrolment photo is read and damaged.
#   * The enrolment photo is damaged with the Project 3 settings (brief, section
#     15.3): blur, noise, low resolution, JPEG compression and fading at levels 1
#     to 4, the combined "old photo" chain at levels 1 to 4, and a "small" series
#     where the whole photo is shrunk so the face is 64, 48, 32, 24 or 16 pixels.
#   * Each version goes through the app's own detector and embedder (memory_aid).
#     If a face is found, its code is the template, scored in a gallery of five
#     people (this person plus four other sampled people with their clean
#     enrolment codes). The threshold is set as the app sets it: the score that
#     at most 1% of the LFW strangers reach against the gallery.
#   * TPIR: the share of this person's probes named correctly. stolen: the share
#     of the four other people's probes wrongly given this person's name.
#   * restore: a sample of detected damaged versions, drawn evenly across detector
#     score bands, is restored exactly as the app does (fade fix plus GFPGAN, plain
#     GFPGAN when the first gives no face) and scored again in the same gallery.
# =============================================================================

import argparse
import collections
import csv
import os
import shutil
import subprocess
import time

import cv2
import numpy as np

import benchmark as bm
from template_update import lfw_strangers, norm_name
from memory_aid import config, pipeline, restore
from memory_aid.calibrate import threshold_for

OUT = os.path.join(bm.RESULTS_DIR, "quality_floor")
WORK = os.path.join(bm.CACHE_DIR, "quality_floor_restore")      # restoration inputs and outputs, deleted afterwards
SEED = 21
N_PEOPLE = 200
MIN_PHOTOS = 4                    # the enrolment photo plus at least three probes
GALLERY_SIZE = 5
FPIR = config.DEFAULT_FPIR

# Project 3 (progression3.py), brief section 15.3
SETTINGS = {"blur": [3, 7, 11, 15], "noise": [5, 10, 20, 35], "low_resolution": [0.5, 0.3, 0.2, 0.1],
            "compression": [50, 25, 10, 5], "fading": [0.1, 0.3, 0.5, 0.7]}
FADE_COLOUR = (140, 190, 220)
KINDS = ["blur", "noise", "low_resolution", "compression", "fading", "old_photo"]
SMALL_FACE_PX = [64, 48, 32, 24, 16]
VARIANTS = [("clean", 0)] + [(k, lvl) for k in KINDS for lvl in (1, 2, 3, 4)] + [("small", px) for px in SMALL_FACE_PX]

DET_BANDS = [(0.5, 0.6), (0.6, 0.65), (0.65, 0.7), (0.7, 0.75), (0.75, 0.8), (0.8, 0.85), (0.85, 1.01)]
SIZE_BANDS = [(0, 24), (24, 32), (32, 40), (40, 48), (48, 64), (64, 80), (80, 10000)]
RESTORE_BANDS = [(0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 1.01)]
RESTORE_PER_BAND = 30

FIELDS = ["person", "photo", "kind", "level", "detected", "faces", "det_score", "face_px", "code_norm",
          "drift", "own_mean", "tpir1", "tpir5", "wrong5", "stolen5", "closest_stranger", "thr1", "thr5", "ms"]


# =============================================================================
# damage (the Project 3 functions, plus the "small" series)
# =============================================================================

def degrade(img, kind, level, face_px):
    if kind == "clean":
        return img
    if kind == "old_photo":                                       # the Project 3 chain, in its order
        for k in ("blur", "low_resolution", "noise", "fading", "compression"):
            img = degrade(img, k, level, face_px)
        return img
    if kind == "small":
        scale = level / face_px
        if scale >= 1:
            return None                                           # the face is already this small or smaller
        h, w = img.shape[:2]
        return cv2.resize(img, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
    v = SETTINGS[kind][level - 1]
    if kind == "blur":
        return cv2.GaussianBlur(img, (v, v), 0)
    if kind == "noise":
        n = np.random.default_rng(10).normal(0, v, img.shape).astype(np.float32)
        return np.clip(img.astype(np.float32) + n, 0, 255).astype(np.uint8)
    if kind == "low_resolution":
        h, w = img.shape[:2]
        small = cv2.resize(img, (int(w * v), int(h * v)), interpolation=cv2.INTER_LINEAR)
        return cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    if kind == "compression":
        _, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), v])
        return cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if kind == "fading":
        return cv2.addWeighted(img, 1 - v, np.full_like(img, FADE_COLOUR), v, 0)
    raise ValueError(kind)


# =============================================================================
# the people, their probes and their galleries
# =============================================================================

def select(n_people):
    z = np.load(bm.cache_file("agedb"))
    by = collections.defaultdict(list)
    for name, code, q in zip(z["names"], z["codes"], z["quality"]):
        info = bm.parse_agedb(str(name))
        if info is None or info[1] < bm.ADULT_AGE or np.isnan(code).any():
            continue
        by[info[0]].append((str(name), code.astype(np.float32), float(q[2])))
    rng = np.random.default_rng(SEED)
    eligible = sorted(p for p, v in by.items() if len(v) >= MIN_PHOTOS)
    chosen = sorted(rng.choice(eligible, size=min(n_people, len(eligible)), replace=False))
    plan = []
    for p in chosen:
        photos = sorted(by[p], key=lambda x: x[0])
        k = int(rng.integers(len(photos)))
        plan.append({"person": p, "photo": photos[k][0], "clean_code": photos[k][1], "face_px": photos[k][2],
                     "probes": np.stack([c for i, (_, c, _) in enumerate(photos) if i != k])})
    for i, item in enumerate(plan):
        others = rng.choice([j for j in range(len(plan)) if j != i], size=GALLERY_SIZE - 1, replace=False)
        item["others"] = np.stack([plan[j]["clean_code"] for j in others])
        item["other_probes"] = np.concatenate([plan[j]["probes"] for j in others])
    return plan, sorted(by)


def prepare(plan, strangers):
    for item in plan:
        item["others_best"] = (strangers @ item["others"].T).max(axis=1)            # strangers against the other four
        item["probe_vs_others"] = (item["probes"] @ item["others"].T).max(axis=1)
        item["other_probe_own"] = (item["other_probes"] @ item["others"].T).max(axis=1)


def evaluate(code, item, strangers):
    s = strangers @ code
    thr1 = threshold_for(s, FPIR)                                 # a gallery of this person alone
    thr5 = threshold_for(np.maximum(s, item["others_best"]), FPIR)
    st, so = item["probes"] @ code, item["probe_vs_others"]
    ot = item["other_probes"] @ code
    return {"own_mean": float(st.mean()), "tpir1": float((st >= thr1).mean()),
            "tpir5": float(((st > so) & (st >= thr5)).mean()), "wrong5": float(((so >= st) & (so >= thr5)).mean()),
            "stolen5": float(((ot > item["other_probe_own"]) & (ot >= thr5)).mean()),
            "closest_stranger": float(s.max()), "thr1": thr1, "thr5": thr5}


def setup(n_people):
    plan, all_names = select(n_people)
    strangers, dropped = lfw_strangers({norm_name(n) for n in all_names})
    prepare(plan, strangers)
    records, _ = bm.list_images("agedb", bm.DATASETS["agedb"])
    paths = {os.path.basename(r[0]): r[0] for r in records}
    return plan, strangers, dropped, paths


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def append_rows(path, rows, fields):
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new:
            w.writeheader()
        w.writerows(rows)


def r3(x):
    return "" if x is None else round(float(x), 4)


# =============================================================================
# run: damage, detect, embed and score
# =============================================================================

def run(a):
    os.makedirs(OUT, exist_ok=True)
    plan, strangers, dropped, paths = setup(a.people)
    out = os.path.join(OUT, "variants.csv")
    done = {r["person"] for r in read_csv(out)}
    todo = [it for it in plan if it["person"] not in done]
    print(f"{len(plan)} people, {len(strangers)} LFW strangers ({len(dropped)} left out as AgeDB identities), "
          f"{len(todo)} people still to do", flush=True)
    pipeline.warm_up()
    start, agree = time.perf_counter(), []
    for n, item in enumerate(todo, 1):
        img = cv2.imread(paths[item["photo"]])
        rows, clean_code = [], None
        for kind, level in VARIANTS:
            t = time.perf_counter()
            deg = degrade(img, kind, level, item["face_px"])
            if deg is None:
                continue
            faces = pipeline.detect(deg)
            row = {"person": item["person"], "photo": item["photo"], "kind": kind, "level": level,
                   "detected": int(bool(faces)), "faces": len(faces)}
            if faces:
                face = pipeline.centre(faces, deg)
                code, norm = pipeline.embed(deg, face)
                if kind == "clean":
                    clean_code = code
                    agree.append(float(code @ item["clean_code"]))   # should be 1.0: the same pipeline as the cache
                ref = clean_code if clean_code is not None else item["clean_code"]
                row.update({"det_score": r3(face.det_score), "face_px": round(face.size, 1), "code_norm": r3(norm),
                            "drift": r3(code @ ref)})
                row.update({k: r3(v) for k, v in evaluate(code, item, strangers).items()})
            row["ms"] = round((time.perf_counter() - t) * 1000)
            rows.append(row)
        append_rows(out, rows, FIELDS)
        if n % 10 == 0 or n == len(todo):
            each = (time.perf_counter() - start) / n
            print(f"  {n}/{len(todo)} people, {each:.1f} s each, about {each * (len(todo) - n) / 60:.0f} min left. "
                  f"Clean codes agree with the cache: min cosine {min(agree):.4f}", flush=True)
    print(f"written to {out}", flush=True)


# =============================================================================
# restore: a sample of detected damaged versions, restored as the app does
# =============================================================================

def call_tool(inputs, outdir):
    cmd = [config.RESTORE_PYTHON, "-W", "ignore", config.RESTORE_TOOL, "--model", "gfpgan", "--outdir", outdir,
           "--inputs", *inputs]
    if subprocess.run(cmd).returncode != 0:                       # output shown live, so progress is visible
        raise SystemExit("the restoration helper failed. Run the same command again to carry on.")


def restore_sample(a):
    rows = read_csv(os.path.join(OUT, "variants.csv"))
    if not rows:
        raise SystemExit("run 'python quality_floor.py run' first")
    plan, strangers, _, paths = setup(a.people)
    items = {it["person"]: it for it in plan}
    rng = np.random.default_rng(SEED)
    cand = [r for r in rows if r["kind"] != "clean" and r["detected"] == "1"]
    pick = []
    for lo, hi in RESTORE_BANDS:
        group = [r for r in cand if lo <= float(r["det_score"]) < hi]
        take = rng.choice(len(group), size=min(a.per_band, len(group)), replace=False) if group else []
        pick += [group[i] for i in sorted(take)]
    print(f"{len(pick)} damaged versions to restore ({a.per_band} per detector score band at most)", flush=True)

    os.makedirs(WORK, exist_ok=True)
    out_dir = os.path.join(WORK, "out")
    degraded = {}
    for i, r in enumerate(pick):
        item = items[r["person"]]
        img = degrade(cv2.imread(paths[item["photo"]]), r["kind"], int(r["level"]), item["face_px"])
        degraded[i] = img
        cv2.imwrite(os.path.join(WORK, f"{i:04d}f.png"), restore.unfade(img))   # fade fix first, as in the app
    start = time.perf_counter()
    call_tool([os.path.join(WORK, f"{i:04d}f.png") for i in degraded], out_dir)

    results, second = {}, []
    for i in degraded:
        out = cv2.imread(os.path.join(out_dir, f"{i:04d}f__gfpgan.png"))
        faces = pipeline.detect(out) if out is not None else []
        if faces:
            results[i] = ("fade fix + GFPGAN", out, faces)
        else:
            second.append(i)
    if second:                                                    # plain GFPGAN when the fade fixed one has no face
        for i in second:
            cv2.imwrite(os.path.join(WORK, f"{i:04d}p.png"), degraded[i])
        call_tool([os.path.join(WORK, f"{i:04d}p.png") for i in second], out_dir)
        for i in second:
            out = cv2.imread(os.path.join(out_dir, f"{i:04d}p__gfpgan.png"))
            faces = pipeline.detect(out) if out is not None else []
            if faces:
                results[i] = ("GFPGAN", out, faces)

    fields = ["person", "kind", "level", "det_score", "face_px", "tpir5", "stolen5", "own_mean", "drift",
              "restored", "method", "r_det_score", "r_face_px", "r_tpir5", "r_stolen5", "r_own_mean", "r_drift",
              "r_drift_from_damaged"]
    out_rows = []
    for i, r in enumerate(pick):
        item = items[r["person"]]
        row = {k: r[k] for k in ["person", "kind", "level", "det_score", "face_px", "tpir5", "stolen5", "own_mean",
                                 "drift"]}
        row["restored"] = int(i in results)
        if i in results:
            method, out, faces = results[i]
            face = pipeline.centre(faces, out)
            code, _ = pipeline.embed(out, face)
            dface = pipeline.centre(pipeline.detect(degraded[i]), degraded[i])
            dcode, _ = pipeline.embed(degraded[i], dface)
            ev = evaluate(code, item, strangers)
            row.update({"method": method, "r_det_score": r3(face.det_score), "r_face_px": round(face.size, 1),
                        "r_tpir5": r3(ev["tpir5"]), "r_stolen5": r3(ev["stolen5"]), "r_own_mean": r3(ev["own_mean"]),
                        "r_drift": r3(code @ item["clean_code"]), "r_drift_from_damaged": r3(code @ dcode)})
        out_rows.append(row)
    path = os.path.join(OUT, "restored.csv")
    if os.path.exists(path):
        os.remove(path)
    append_rows(path, out_rows, fields)
    shutil.rmtree(WORK, ignore_errors=True)                       # the restored pictures are not kept
    print(f"restoration and scoring took {(time.perf_counter() - start) / 60:.1f} min. Written to {path}", flush=True)


# =============================================================================
# report: the tables
# =============================================================================

def boot_ci(x, n=2000):
    x = np.asarray(x, float)
    if len(x) < 2:
        return (np.nan, np.nan)
    rng = np.random.default_rng(SEED)
    means = x[rng.integers(0, len(x), (n, len(x)))].mean(axis=1)
    return tuple(np.percentile(means, [2.5, 97.5]))


def report(a):
    rows = read_csv(os.path.join(OUT, "variants.csv"))
    f = lambda r, k: float(r[k])
    clean = {r["person"]: r for r in rows if r["kind"] == "clean" and r["detected"] == "1"}
    det = [r for r in rows if r["detected"] == "1" and r["person"] in clean]
    for r in det:
        r["drop"] = f(clean[r["person"]], "tpir5") - f(r, "tpir5")
    damaged = [r for r in det if r["kind"] != "clean"]
    pc = lambda x: f"{100 * x:.1f}%"
    L = ["# Quality floor tables (generated by quality_floor.py report)", "",
         f"{len(clean)} people. {len(rows)} versions, {len(det)} with a face found.", ""]

    L += ["## 1. By damage", "", "| Damage | Level | Versions | Face found | Mean detector score | Mean face size (px) | "
          "Mean TPIR | Mean TPIR change from the clean photo | Mean stolen |", "|---|---|---|---|---|---|---|---|---|"]
    for kind, level in VARIANTS:
        allv = [r for r in rows if r["kind"] == kind and int(r["level"]) == level and r["person"] in clean]
        d = [r for r in allv if r["detected"] == "1"]
        if not allv:
            continue
        m = lambda k: np.mean([f(r, k) for r in d]) if d else np.nan
        L.append(f"| {kind} | {level} | {len(allv)} | {pc(len(d) / len(allv))} | {m('det_score'):.3f} | "
                 f"{m('face_px'):.0f} | {pc(m('tpir5'))} | {-100 * np.mean([r['drop'] for r in d]):+.1f} | "
                 f"{pc(m('stolen5'))} |")

    def band_table(title, key, bands, fmt):
        out = ["", f"## {title}", "", "| Band | Versions | Mean TPIR | Mean TPIR drop from the clean photo "
               "(95% CI) | Share dropping 20 points or more | Own visits named as someone else | Mean drift from "
               "the clean code | Mean stolen |", "|---|---|---|---|---|---|---|---|"]
        for lo, hi in bands:
            g = [r for r in det if lo <= f(r, key) < hi]
            if not g:
                continue
            drops = [r["drop"] for r in g]
            lo_ci, hi_ci = boot_ci(drops)
            out.append(f"| {fmt(lo, hi)} | {len(g)} | {pc(np.mean([f(r, 'tpir5') for r in g]))} | "
                       f"{100 * np.mean(drops):.1f} ({100 * lo_ci:.1f} to {100 * hi_ci:.1f}) | "
                       f"{pc(np.mean([d >= 0.2 for d in drops]))} | {100 * np.mean([f(r, 'wrong5') for r in g]):.2f}% | "
                       f"{np.mean([f(r, 'drift') for r in g]):.2f} | {pc(np.mean([f(r, 'stolen5') for r in g]))} |")
        return out

    L += band_table("2. By detector score (every version with a face, clean included)", "det_score", DET_BANDS,
                    lambda lo, hi: f"{lo:.2f} to {min(hi, 1):.2f}")
    L += band_table("3. By face size in pixels (every version with a face, clean included)", "face_px", SIZE_BANDS,
                    lambda lo, hi: f"{lo} to {hi}" if hi < 10000 else f"{lo} or more")

    z = np.load(bm.cache_file("agedb"))
    ok = ~np.isnan(z["codes"]).any(axis=1)
    all_det, all_size = z["quality"][ok, 1], z["quality"][ok, 2]
    L += ["", "## 4. Candidate floors", "",
          f"Refused among ordinary photos: the share of all {ok.sum()} usable AgeDB photos (benchmark cache) below "
          "the floor. Refused among damaged versions: the share of damaged versions with a face that fall below it.", "",
          "| Floor | Ordinary photos refused | Damaged versions refused | Mean TPIR drop, refused | "
          "Mean TPIR drop, kept | Mean TPIR, refused | Mean TPIR, kept | Own visits named as someone else, "
          "refused | Same, kept |", "|---|---|---|---|---|---|---|---|---|"]
    floors = [("detector score", c, None) for c in (0.6, 0.65, 0.7, 0.75, 0.8)] + \
             [("face size", None, c) for c in (24, 32, 40, 48, 64)] + \
             [("both", d, s) for d in (0.7, 0.75) for s in (32, 40)]
    for label, dc, sc in floors:
        below = lambda dv, sv: (dc is not None and dv < dc) | (sc is not None and sv < sc)
        ref_ord = below(all_det, all_size).mean()
        refused = [r for r in damaged if below(f(r, "det_score"), f(r, "face_px"))]
        kept = [r for r in damaged if not below(f(r, "det_score"), f(r, "face_px"))]
        m = lambda g, k: np.mean([r[k] if k == "drop" else f(r, k) for r in g]) if g else np.nan
        name = {"detector score": f"detector score below {dc}", "face size": f"face below {sc} px",
                "both": f"detector score below {dc} or face below {sc} px"}[label]
        L.append(f"| {name} | {pc(ref_ord)} | {pc(len(refused) / len(damaged))} | {100 * m(refused, 'drop'):.1f} | "
                 f"{100 * m(kept, 'drop'):.1f} | {pc(m(refused, 'tpir5'))} | {pc(m(kept, 'tpir5'))} | "
                 f"{100 * m(refused, 'wrong5'):.2f}% | {100 * m(kept, 'wrong5'):.2f}% |")

    rest = read_csv(os.path.join(OUT, "restored.csv"))
    if rest:
        L += ["", "## 5. Restored against left as it is (same damaged versions)", "",
              "| Detector score band of the damaged version | Versions | Restoration gave a face | TPIR as it is | "
              "TPIR restored | Change (95% CI) | Drift from the clean code, as it is | Same, restored |",
              "|---|---|---|---|---|---|---|---|"]
        for lo, hi in RESTORE_BANDS + [(0.5, 1.01)]:
            g = [r for r in rest if lo <= f(r, "det_score") < hi]
            gr = [r for r in g if r["restored"] == "1"]
            if not g:
                continue
            ch = [f(r, "r_tpir5") - f(r, "tpir5") for r in gr]
            c_lo, c_hi = boot_ci(ch)
            band = "all" if (lo, hi) == (0.5, 1.01) else f"{lo:.2f} to {min(hi, 1):.2f}"
            L.append(f"| {band} | {len(g)} | {len(gr)} | {pc(np.mean([f(r, 'tpir5') for r in gr]))} | "
                     f"{pc(np.mean([f(r, 'r_tpir5') for r in gr]))} | {100 * np.mean(ch):+.1f} "
                     f"({100 * c_lo:+.1f} to {100 * c_hi:+.1f}) | {np.mean([f(r, 'drift') for r in gr]):.2f} | "
                     f"{np.mean([f(r, 'r_drift') for r in gr]):.2f} |")
    text = "\n".join(L) + "\n"
    with open(os.path.join(OUT, "tables.md"), "w", encoding="utf-8") as fh:
        fh.write(text)
    print(text)


def main():
    p = argparse.ArgumentParser(description="Offline test to set a quality floor for enrolment photos")
    p.add_argument("step", choices=["run", "restore", "report"])
    p.add_argument("--people", type=int, default=N_PEOPLE)
    p.add_argument("--per-band", type=int, default=RESTORE_PER_BAND)
    a = p.parse_args()
    {"run": run, "restore": restore_sample, "report": report}[a.step](a)


if __name__ == "__main__":
    main()
