import argparse
import collections
import csv
import glob
import itertools
import math
import os
import re
import subprocess
import sys
import time
from datetime import datetime

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(HERE, "benchmark_cache")
RESULTS_DIR = os.path.join(HERE, "results")

DATASETS = {
    "agedb": r"C:\Users\User\Downloads\archive (1)\AgeDB",
    "fgnet": r"C:\Users\User\Downloads\archive (2)\FGNET\images",
}

ADULT_AGE = 18                    # adults only (brief, section 5)
EMBED_FROM_AGE = {"agedb": ADULT_AGE, "fgnet": 0}     # FG-NET is small and mostly childhood photos, so all of it is embedded
CHILD_BANDS = [(0, 5), (6, 10), (11, 15), (16, 17), (18, 200)]   # age in the ENROLLED photo, for the childhood section
SEED = 15                         # the Project 15 seed, so the rebuilt AgeDB pairs are the same as in the ladder
AGEDB_GAPS = [5, 10, 20, 30]
N_FOLDS = 10
PAIRS_PER_FOLD = 300
FAR_TARGETS = [0.01, 0.001]       # verification
FPIR_TARGETS = [0.01, 0.10]       # identification (headline metric)
UNKNOWN_SHARE = 0.4               # share of people held out as unknowns. Half of them set the threshold, half test it
N_SPLITS = 100                    # random known / unknown splits
GAP_BANDS = [(0, 10), (10, 20), (20, 30), (30, 200)]
ACC_THRESHOLDS = np.arange(-0.2, 1.0, 0.005)
QUALITY_COLUMNS = ["faces_found", "det_score", "face_size_px", "code_norm", "embed_ms"]


# =============================================================================
# reading the datasets
# =============================================================================

FGNET_PATTERN = re.compile(r"^(\d{3})A(\d{2})([a-z]?)\.jpe?g$", re.IGNORECASE)      # 001A43a.JPG


def parse_fgnet(filename):
    m = FGNET_PATTERN.match(filename)
    return (m.group(1), int(m.group(2))) if m else None


def parse_agedb(filename):
    parts = os.path.splitext(filename)[0].split("_")                                # 0_MariaCallas_35_f.jpg
    if len(parts) < 4 or not parts[-2].isdigit() or parts[-1].lower() not in ("m", "f"):
        return None
    return "_".join(parts[1:-2]), int(parts[-2])


def list_images(dataset, folder, people_limit=None):
    if not os.path.isdir(folder):
        raise SystemExit(f"Folder not found: {folder}\nUse --data FOLDER to say where the {dataset} images are.")
    parser = parse_agedb if dataset == "agedb" else parse_fgnet
    records, skipped = [], 0
    for path in sorted(glob.glob(os.path.join(folder, "**", "*.jp*g"), recursive=True)):
        info = parser(os.path.basename(path))
        if info is None:
            skipped += 1
        else:
            records.append((path, info[0], info[1]))                                # (path, person, age)
    if people_limit:
        keep = set(sorted({p for _, p, _ in records})[:people_limit])
        records = [r for r in records if r[1] in keep]
    return records, skipped


# =============================================================================
# embedding with a cache (the slow part)
# =============================================================================

def cache_file(dataset, part=None):
    return os.path.join(CACHE_DIR, f"{dataset}.npz" if part is None else f"{dataset}.part{part}.npz")


def load_npz(path):
    if not os.path.exists(path):
        return {}
    try:
        d = np.load(path, allow_pickle=False)
        return {n: (c, q) for n, c, q in zip(d["names"], d["codes"], d["quality"])}
    except Exception:
        return {}                                                 # a part file cut off in the middle of a save


def save_npz(path, cache):
    os.makedirs(CACHE_DIR, exist_ok=True)
    names = sorted(cache)
    tmp = path[:-4] + ".tmp.npz"
    np.savez(tmp, names=np.array(names), codes=np.stack([cache[n][0] for n in names]),
             quality=np.stack([cache[n][1] for n in names]))
    os.replace(tmp, path)


def merge_parts(dataset):
    cache = load_npz(cache_file(dataset))
    parts = glob.glob(os.path.join(CACHE_DIR, f"{dataset}.part*.npz"))
    for p in parts:
        cache.update(load_npz(p))
    if parts:
        save_npz(cache_file(dataset), cache)
        for p in parts:
            os.remove(p)
    return cache


def embed_one(path):
    import cv2
    from memory_aid import pipeline
    blank = np.full(512, np.nan, np.float32)                      # a row of NaN means "no face found"
    start = time.perf_counter()
    img = cv2.imread(path)
    faces = pipeline.detect(img) if img is not None else []
    if not faces:
        return blank, np.array([0, np.nan, np.nan, np.nan, (time.perf_counter() - start) * 1000], np.float32)
    face = pipeline.centre(faces, img)
    code, norm = pipeline.embed(img, face)
    ms = (time.perf_counter() - start) * 1000
    return code, np.array([len(faces), face.det_score, face.size, norm, ms], np.float32)


def embed_worker(dataset, folder, people_limit, part, n_parts):
    from memory_aid import pipeline
    records, _ = list_images(dataset, folder, people_limit)
    done = load_npz(cache_file(dataset))
    todo = [r[0] for r in records if r[2] >= EMBED_FROM_AGE[dataset] and os.path.basename(r[0]) not in done][part::n_parts]
    mine = load_npz(cache_file(dataset, part))                    # what this worker saved before a stop
    todo = [p for p in todo if os.path.basename(p) not in mine]
    pipeline.warm_up()
    start = time.perf_counter()
    for k, path in enumerate(todo, 1):
        mine[os.path.basename(path)] = embed_one(path)
        if k % 200 == 0 or k == len(todo):
            save_npz(cache_file(dataset, part), mine)
            each = (time.perf_counter() - start) / k
            print(f"  worker {part + 1}/{n_parts}: {k}/{len(todo)}  {each * 1000:.0f} ms per image, "
                  f"about {each * (len(todo) - k) / 60:.0f} min left", flush=True)


def embed_all(dataset, folder, people_limit, workers):
    records, _ = list_images(dataset, folder, people_limit)
    cache = merge_parts(dataset)
    todo = [r for r in records if r[2] >= EMBED_FROM_AGE[dataset] and os.path.basename(r[0]) not in cache]
    print(f"{len(records)} images listed, {len(todo)} images still to embed, {len(cache)} already in the cache", flush=True)
    if not todo:
        return cache
    start = time.perf_counter()
    if workers <= 1:
        embed_worker(dataset, folder, people_limit, 0, 1)
    else:
        cmd = [sys.executable, os.path.abspath(__file__), dataset, "--data", folder, "--workers", str(workers)]
        if people_limit:
            cmd += ["--people", str(people_limit)]
        procs = [subprocess.Popen(cmd + ["--worker", str(i)]) for i in range(workers)]
        failed = [p.wait() for p in procs]
        if any(failed):
            print("a worker stopped early. Run the same command again to carry on from the cache.", flush=True)
    cache = merge_parts(dataset)
    minutes = (time.perf_counter() - start) / 60
    print(f"embedding took {minutes:.1f} min ({minutes * 60 / max(len(todo), 1) * 1000:.0f} ms per image overall)", flush=True)
    return cache


# =============================================================================
# statistics helpers
# =============================================================================

def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def threshold_at(impostor_scores, target):
    # the lowest threshold that accepts at most target x n of these impostor (or unknown) scores
    u = np.sort(impostor_scores)[::-1]
    allowed = int(np.floor(target * len(u) + 1e-9))
    if allowed >= len(u):
        return -np.inf
    return float(np.nextafter(u[allowed], np.inf))                # just above the first score that must be rejected


def auc(genuine, impostor):
    from scipy.stats import mannwhitneyu
    return float(mannwhitneyu(genuine, impostor).statistic / (len(genuine) * len(impostor)))


def equal_error_rate(genuine, impostor):
    t = np.sort(np.concatenate([genuine, impostor]))
    far = 1 - np.searchsorted(np.sort(impostor), t, side="left") / len(impostor)   # share of impostors >= t
    frr = np.searchsorted(np.sort(genuine), t, side="left") / len(genuine)         # share of genuine < t
    i = int(np.argmin(np.abs(far - frr)))
    return float((far[i] + frr[i]) / 2), float(t[i])


def mcnemar(a, b):
    # exact McNemar test on two paired right / wrong vectors (McNemar, 1947)
    from scipy.stats import binomtest
    only_a, only_b = int(np.sum(a & ~b)), int(np.sum(~a & b))
    p = 1.0 if only_a + only_b == 0 else float(binomtest(only_a, only_a + only_b, 0.5).pvalue)
    return only_a, only_b, p


def pct(x, digits=1):
    return f"{x * 100:.{digits}f}%"


def ci(k, n, digits=1):
    lo, hi = wilson(k, n)
    return f"{pct(k / n, digits)} ({pct(lo, digits)} to {pct(hi, digits)})"


# =============================================================================
# 2. verification by age gap (AgeDB protocol rebuilt as in Project 15)
# =============================================================================

def build_pairs(by_person, fold_of, gap, rng):
    pairs = []
    for k in range(N_FOLDS):
        members = [p for p in by_person if fold_of[p] == k]
        genuine = [(a, b) for p in members
                   for (age_a, a), (age_b, b) in itertools.combinations(by_person[p], 2)
                   if abs(age_a - age_b) == gap]
        for i in rng.permutation(len(genuine))[:PAIRS_PER_FOLD]:
            pairs.append((genuine[i][0], genuine[i][1], True, k))
        by_age = collections.defaultdict(list)
        for p in members:
            for age, f in by_person[p]:
                by_age[age].append((p, f))
        impostors, seen, tries = [], set(), 0
        while len(impostors) < PAIRS_PER_FOLD and tries < 200_000:
            tries += 1
            p = members[rng.integers(len(members))]
            age, f = by_person[p][rng.integers(len(by_person[p]))]
            partners = [(q, g) for q, g in by_age.get(age + gap, []) if q != p]
            if partners:
                q, g = partners[rng.integers(len(partners))]
                if (f, g) not in seen:
                    seen.add((f, g))
                    impostors.append((f, g, False, k))
        pairs += impostors
    return pairs


def verification(adults, codes):
    by_person = collections.defaultdict(list)                     # ALL adult photos, as in Project 15 (a missing face scores -1)
    for path, person, age in adults:
        by_person[person].append((age, os.path.basename(path)))
    people = sorted(by_person)
    rng = np.random.default_rng(SEED)
    order = rng.permutation(len(people))
    fold_of = {people[i]: k % N_FOLDS for k, i in enumerate(order)}

    rows, score_sets = [], {}
    for gap in AGEDB_GAPS:
        pairs = build_pairs(by_person, fold_of, gap, rng)
        labels = np.array([p[2] for p in pairs])
        folds = np.array([p[3] for p in pairs])
        missing = sum(codes.get(a) is None or codes.get(b) is None for a, b, _, _ in pairs)
        scores = np.array([-1.0 if codes.get(a) is None or codes.get(b) is None else float(codes[a] @ codes[b])
                           for a, b, _, _ in pairs])
        if labels.sum() < 20 or (~labels).sum() < 20 or len(set(folds)) < 2:
            continue                                              # too few pairs at this gap (small trial runs)
        accs, correct = [], 0
        held = {t: [] for t in FAR_TARGETS}
        for k in sorted(set(folds)):
            train, test = folds != k, folds == k
            grid = [np.mean((scores[train] >= t) == labels[train]) for t in ACC_THRESHOLDS]
            t_acc = ACC_THRESHOLDS[int(np.argmax(grid))]          # chosen without fold k
            right = (scores[test] >= t_acc) == labels[test]
            accs.append(right.mean())
            correct += int(right.sum())
            for target in FAR_TARGETS:
                t = threshold_at(scores[train & ~labels], target)
                gen, imp = scores[test & labels], scores[test & ~labels]
                if len(gen) and len(imp):
                    held[target].append((t, np.mean(imp >= t), np.mean(gen >= t), int((gen >= t).sum()), len(gen)))
        gen, imp = scores[labels], scores[~labels]
        eer, _ = equal_error_rate(gen, imp)
        row = {"gap_years": gap, "pairs": len(pairs), "same_person_pairs": int(labels.sum()), "pairs_with_no_face": missing,
               "accuracy": float(np.mean(accs)), "accuracy_sd_folds": float(np.std(accs)),
               "accuracy_ci95_low": wilson(correct, len(pairs))[0], "accuracy_ci95_high": wilson(correct, len(pairs))[1],
               "auc": auc(gen, imp), "eer": eer,
               "mean_same_person_similarity": float(gen.mean()), "mean_different_person_similarity": float(imp.mean())}
        for target in FAR_TARGETS:
            h = np.array(held[target])
            name = f"far{target:g}"
            row[f"tar_at_{name}"] = float(h[:, 2].mean())
            row[f"tar_at_{name}_sd_folds"] = float(h[:, 2].std())
            lo, hi = wilson(int(h[:, 3].sum()), int(h[:, 4].sum()))
            row[f"tar_at_{name}_ci95_low"], row[f"tar_at_{name}_ci95_high"] = lo, hi
            row[f"measured_far_at_{name}"] = float(h[:, 1].mean())
            row[f"worst_fold_far_at_{name}"] = float(h[:, 1].max())
            row[f"threshold_at_{name}"] = float(h[:, 0].mean())
        rows.append(row)
        score_sets[gap] = (gen, imp)
    return rows, score_sets


# =============================================================================
# 3 and 4. open set identification, enrolment strategies
# =============================================================================

def score_table(refs, probes, rule):
    # refs (people, k, 512), probes (people, 512). Returns S with S[i, j] = score of person i's probe against person j
    if rule == "max":
        return np.einsum("id,jkd->ijk", probes, refs).max(axis=2)
    templates = refs.mean(axis=1)
    templates /= np.linalg.norm(templates, axis=1, keepdims=True)  # an averaged template is shorter than 1 (Project 9)
    return probes @ templates.T


def make_splits(n, rng):
    splits = []
    n_unknown = max(4, round(UNKNOWN_SHARE * n))
    for _ in range(N_SPLITS):
        order = rng.permutation(n)
        unknown, known = order[:n_unknown], np.sort(order[n_unknown:])
        splits.append((known, unknown[::2], unknown[1::2]))        # known, unknowns that set the threshold, unknowns that test it
    return splits


def open_set(S, splits):
    # returns {target: array (splits, 3) of threshold, TPIR, measured FPIR} and the rank 1 rate per split
    out = {t: [] for t in FPIR_TARGETS}
    rank1 = []
    for known, calib, test in splits:
        sub = S[np.ix_(known, known)]
        best = sub.argmax(axis=1)
        right = best == np.arange(len(known))                     # the right name is ranked first
        best_score = sub.max(axis=1)
        calib_best = S[np.ix_(calib, known)].max(axis=1)
        test_best = S[np.ix_(test, known)].max(axis=1)
        rank1.append(right.mean())
        for target in FPIR_TARGETS:
            t = threshold_at(calib_best, target)
            out[target].append((t, np.mean(right & (best_score >= t)), np.mean(test_best >= t)))
    return {t: np.array(v) for t, v in out.items()}, np.array(rank1)


def middle_photo(photos):
    halfway = (photos[0][0] + photos[-1][0]) / 2
    return min(photos[2:-1], key=lambda p: abs(p[0] - halfway))    # never the 2nd youngest, or "spread" would equal "one period"


STRATEGIES = [                                                     # the same photo budget, chosen differently (brief, section 6)
    ("1 photo, youngest", lambda ph: [ph[0]]),
    ("2 photos, one period", lambda ph: [ph[0], ph[1]]),
    ("2 photos, spread", lambda ph: [ph[0], middle_photo(ph)]),
]


def identification(usable, rng):
    names = sorted(usable)
    refs = np.stack([usable[n][0][1] for n in names])[:, None, :]  # enrol the YOUNGEST adult photo
    probes = np.stack([usable[n][-1][1] for n in names])           # the OLDEST photo plays "the person today"
    gaps = np.array([usable[n][-1][0] - usable[n][0][0] for n in names])
    S = score_table(refs, probes, "max")
    right = S.argmax(axis=1) == np.arange(len(names))
    own = S[np.arange(len(names)), np.arange(len(names))]
    bands = []
    for lo, hi in GAP_BANDS:
        m = (gaps >= lo) & (gaps < hi)
        if m.sum():
            bands.append({"age_gap_years": f"{lo}+" if hi >= 200 else f"{lo} to {hi - 1}", "people": int(m.sum()),
                          "rank1": float(right[m].mean()), "rank1_ci95_low": wilson(int(right[m].sum()), int(m.sum()))[0],
                          "rank1_ci95_high": wilson(int(right[m].sum()), int(m.sum()))[1],
                          "mean_own_similarity": float(own[m].mean()), "lowest_own_similarity": float(own[m].min())})
    splits = make_splits(len(names), rng)
    opened, rank1_splits = open_set(S, splits)
    return {"people": len(names), "rank1_all": (int(right.sum()), len(names)), "bands": bands, "open": opened,
            "rank1_splits": rank1_splits, "split_sizes": tuple(len(x) for x in splits[0]),
            "gaps": gaps, "own": own, "right": right}


def strategies(usable, rng):
    eligible = {n: p for n, p in usable.items() if len(p) >= 4}    # 2 youngest, a middle one and the oldest
    names = sorted(eligible)
    if len(names) < 20:
        return len(names), [], {}
    probes = np.stack([eligible[n][-1][1] for n in names])
    splits = make_splits(len(names), rng)                          # the SAME splits for every configuration, so they are paired
    rows, keep = [], {}
    for label, choose in STRATEGIES:
        chosen = {n: choose(eligible[n]) for n in names}
        refs = np.stack([np.stack([c for _, c in chosen[n]]) for n in names])
        nearest = float(np.mean([min(eligible[n][-1][0] - a for a, _ in chosen[n]) for n in names]))
        for rule in ("max", "mean"):
            if refs.shape[1] == 1 and rule == "mean":
                continue
            S = score_table(refs, probes, rule)
            right = S.argmax(axis=1) == np.arange(len(names))
            opened, _ = open_set(S, splits)                        # threshold calibrated separately for THIS configuration
            key = f"{label}, {rule}" if refs.shape[1] > 1 else label
            keep[key] = (right, opened)
            row = {"configuration": key, "references": refs.shape[1], "rule": rule if refs.shape[1] > 1 else "",
                   "rank1": float(right.mean()), "rank1_ci95_low": wilson(int(right.sum()), len(names))[0],
                   "rank1_ci95_high": wilson(int(right.sum()), len(names))[1],
                   "mean_own_similarity": float(S[np.arange(len(names)), np.arange(len(names))].mean()),
                   "mean_years_probe_to_nearest_reference": nearest}
            for target in FPIR_TARGETS:
                o = opened[target]
                row[f"tpir_at_fpir{target:g}"], row[f"tpir_at_fpir{target:g}_sd"] = float(o[:, 1].mean()), float(o[:, 1].std())
                row[f"measured_fpir_at_fpir{target:g}"] = float(o[:, 2].mean())
                row[f"threshold_at_fpir{target:g}"] = float(o[:, 0].mean())
            rows.append(row)
    base_key = STRATEGIES[0][0]
    for row in rows:                                               # every configuration against the single photo baseline
        right, opened = keep[row["configuration"]]
        b_right, b_opened = keep[base_key]
        better, worse, p = mcnemar(right, b_right)
        row["rank1_gained_vs_baseline"], row["rank1_lost_vs_baseline"], row["mcnemar_p"] = better, worse, p
        for target in FPIR_TARGETS:
            diff = opened[target][:, 1] - b_opened[target][:, 1]   # paired difference in TPIR, split by split
            row[f"tpir_gain_at_fpir{target:g}"] = float(diff.mean())
            row[f"tpir_gain_at_fpir{target:g}_p2.5"] = float(np.percentile(diff, 2.5))
            row[f"tpir_gain_at_fpir{target:g}_p97.5"] = float(np.percentile(diff, 97.5))
    return len(names), rows, keep


# =============================================================================
# 5 and 6. similarity against age gap, quality signals
# =============================================================================

def similarity_by_gap(usable):
    gaps, sims = [], []
    for photos in usable.values():
        ages = np.array([a for a, _ in photos])
        C = np.stack([c for _, c in photos])
        i, j = np.triu_indices(len(photos), 1)                     # every pair of photos of this person, once
        gaps.append(np.abs(ages[i] - ages[j]))
        sims.append((C @ C.T)[i, j])
    gaps, sims = np.concatenate(gaps), np.concatenate(sims)
    rows = []
    for lo in range(0, 50, 5):
        hi = lo + 5 if lo < 45 else 200
        m = (gaps >= lo) & (gaps < hi)
        if m.sum():
            rows.append({"age_gap_years": f"{lo}+" if hi == 200 else f"{lo} to {hi - 1}", "pairs": int(m.sum()),
                         "mean_similarity": float(sims[m].mean()), "sd": float(sims[m].std()),
                         "p5_similarity": float(np.percentile(sims[m], 5))})
    slope = float(np.polyfit(gaps, sims, 1)[0]) if len(gaps) > 2 else float("nan")
    return rows, slope, len(gaps)


def quality_signals(people_files, codes, quality):
    from scipy.stats import spearmanr
    own, q = [], []
    for files in people_files.values():
        files = [f for f in files if codes.get(f) is not None]
        if len(files) < 3:
            continue
        C = np.stack([codes[f] for f in files])
        G = C @ C.T
        mean_other = (G.sum(axis=1) - 1) / (len(files) - 1)        # each photo's mean similarity to the person's OTHER photos
        own.extend(mean_other)
        q.extend(quality[f] for f in files)
    own, q = np.array(own), np.array(q)
    rows = []
    for col, label in ((1, "detector score"), (2, "face size (pixels)"), (3, "raw code length")):
        rho, p = spearmanr(q[:, col], own)
        quart = np.percentile(q[:, col], [25, 50, 75])
        groups = np.digitize(q[:, col], quart)
        rows.append({"signal": label, "photos": len(own), "spearman_rho": float(rho), "p_value": float(p),
                     "mean_own_similarity_lowest_quarter": float(own[groups == 0].mean()),
                     "mean_own_similarity_highest_quarter": float(own[groups == 3].mean()),
                     "quartile_cut_points": " / ".join(f"{x:.2f}" for x in quart)})
    return rows


# =============================================================================
# 7. childhood photos (FG-NET): enrol a photo from an age band, probe with the adult
# =============================================================================

def band_label(lo, hi):
    return f"{lo} and over" if hi >= 200 else f"{lo} to {hi}"


def childhood(records, cache, rng):
    """The question a family would ask: if the only photo I have of someone is from their childhood,
    will the system still know the adult? For each age band, every person with a usable photo in that
    band is enrolled with it (the youngest one in the band) and probed with their oldest adult photo."""
    by_person, no_face = collections.defaultdict(list), collections.Counter()
    listed = collections.Counter()
    for path, person, age in records:
        f = os.path.basename(path)
        band = next(b for b in CHILD_BANDS if b[0] <= age <= b[1])
        if f not in cache:
            continue
        listed[band] += 1
        if np.isnan(cache[f][0]).any():
            no_face[band] += 1
        else:
            by_person[person].append((age, f, cache[f][0]))
    for photos in by_person.values():
        photos.sort(key=lambda x: (x[0], x[1]))

    rows, points, impostor_all = [], [], []
    for band in CHILD_BANDS:
        lo, hi = band
        refs, probes, gaps, ref_ages, pair_sims = [], [], [], [], []
        for person in sorted(by_person):
            photos = by_person[person]
            adults = [x for x in photos if x[0] >= ADULT_AGE]
            if not adults:
                continue                                           # no adult photo to play "the person today"
            probe = adults[-1]
            in_band = [x for x in photos if lo <= x[0] <= hi and x[1] != probe[1]]
            if not in_band:
                continue
            ref = in_band[0]
            refs.append(ref[2]); probes.append(probe[2]); gaps.append(probe[0] - ref[0]); ref_ages.append(ref[0])
            for x in in_band:                                      # every photo of the band against every adult photo
                pair_sims.extend(float(x[2] @ a[2]) for a in adults if a[1] != x[1])
        n = len(refs)
        row = {"age_in_enrolled_photo": band_label(lo, hi), "photos_listed": listed[band], "no_face": no_face[band],
               "people": n}
        if n >= 5:
            refs, probes = np.stack(refs), np.stack(probes)
            S = probes @ refs.T                                    # S[i, j] = adult probe of person i against the enrolled photo of person j
            own = np.diag(S)
            other = S[~np.eye(n, dtype=bool)]
            right = S.argmax(axis=1) == np.arange(n)
            impostor_all.append(other)
            points.extend(zip(ref_ages, own))
            row.update({"mean_gap_years": float(np.mean(gaps)), "mean_own_similarity": float(own.mean()),
                        "p5_own_similarity": float(np.percentile(own, 5)), "lowest_own_similarity": float(own.min()),
                        "mean_other_similarity": float(other.mean()), "p99_other_similarity": float(np.percentile(other, 99)),
                        "auc": auc(own, other), "rank1": float(right.mean()),
                        "rank1_ci95_low": wilson(int(right.sum()), n)[0], "rank1_ci95_high": wilson(int(right.sum()), n)[1],
                        "same_person_pairs": len(pair_sims), "mean_similarity_all_pairs": float(np.mean(pair_sims))})
            if n >= 20:
                splits = make_splits(n, rng)
                opened, _ = open_set(S, splits)
                row["open_set_sizes"] = " / ".join(str(len(x)) for x in splits[0])
                for target in FPIR_TARGETS:
                    o = opened[target]
                    row[f"tpir_at_fpir{target:g}"], row[f"tpir_at_fpir{target:g}_sd"] = float(o[:, 1].mean()), float(o[:, 1].std())
                    row[f"measured_fpir_at_fpir{target:g}"] = float(o[:, 2].mean())
                    row[f"threshold_at_fpir{target:g}"] = float(o[:, 0].mean())
        rows.append(row)
    return rows, points, (np.concatenate(impostor_all) if impostor_all else np.array([]))


def childhood_figure(out, points, impostors):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    if not points:
        return None
    ages, sims = np.array([a for a, _ in points]), np.array([v for _, v in points])
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.scatter(ages, sims, s=18, alpha=0.6, label="one person: enrolled photo against their oldest adult photo")
    if len(impostors):
        ax.axhline(np.percentile(impostors, 99), color="tab:red", ls="--", lw=1,
                   label="99th percentile of different person scores")
        ax.axhline(impostors.mean(), color="grey", ls=":", lw=1, label="mean of different person scores")
    ax.set_xlabel("age in the enrolled photo (years)")
    ax.set_ylabel("cosine similarity to the adult")
    ax.set_title("FG-NET: how well a younger photo matches the adult")
    ax.legend(fontsize=7, loc="upper left")
    fig.tight_layout(); fig.savefig(os.path.join(out, "childhood_similarity.png"), dpi=150); plt.close(fig)
    return "childhood_similarity.png"


# =============================================================================
# writing the report
# =============================================================================

def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 5) if isinstance(v, float) else v) for k, v in r.items()})


def table(headers, lines):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    return "\n".join(out + ["| " + " | ".join(str(c) for c in line) + " |" for line in lines])


def figures(out, ver_rows, score_sets, ident, gap_rows):
    import matplotlib
    matplotlib.use("Agg")                                          # draw to files, no windows
    import matplotlib.pyplot as plt
    made = []
    if ver_rows:
        fig, ax = plt.subplots(figsize=(6.5, 4.2))
        ax.bar([str(r["gap_years"]) for r in ver_rows], [(1 - r["accuracy"]) * 100 for r in ver_rows],
               yerr=[r["accuracy_sd_folds"] * 100 for r in ver_rows], capsize=5)
        ax.set(xlabel="age gap between the two photos (years)", ylabel="verification error (%)",
               title="Baseline verification error by age gap (10 folds, bars show SD)")
        fig.tight_layout(); fig.savefig(os.path.join(out, "verification_error.png"), dpi=150); plt.close(fig)
        fig, axes = plt.subplots(1, len(score_sets), figsize=(4 * len(score_sets), 3.6), sharey=True)
        for ax, (gap, (gen, imp)) in zip(np.atleast_1d(axes), score_sets.items()):
            bins = np.linspace(-0.3, 1, 66)
            ax.hist(imp[imp > -1], bins=bins, alpha=0.6, label="different people")
            ax.hist(gen[gen > -1], bins=bins, alpha=0.6, label="same person")
            ax.set(title=f"{gap} year gap", xlabel="cosine similarity")
        np.atleast_1d(axes)[0].set_ylabel("pairs"); np.atleast_1d(axes)[0].legend(fontsize=8)
        fig.tight_layout(); fig.savefig(os.path.join(out, "verification_scores.png"), dpi=150); plt.close(fig)
        made += ["verification_error.png", "verification_scores.png"]
    if ident:
        fig, ax = plt.subplots(figsize=(6.5, 4.2))
        g, s, ok = ident["gaps"], ident["own"], ident["right"]
        ax.scatter(g[ok], s[ok], s=12, label="right name ranked first")
        ax.scatter(g[~ok], s[~ok], s=18, color="red", label="someone else ranked first")
        ax.set(xlabel="years between the enrolled photo and the probe photo", ylabel="similarity to own enrolled photo",
               title="Baseline identification, similarity against age gap")
        ax.legend(fontsize=8)
        fig.tight_layout(); fig.savefig(os.path.join(out, "identification_gap.png"), dpi=150); plt.close(fig)
        made.append("identification_gap.png")
    if gap_rows:
        fig, ax = plt.subplots(figsize=(6.5, 4.2))
        ax.errorbar([r["age_gap_years"] for r in gap_rows], [r["mean_similarity"] for r in gap_rows],
                    yerr=[r["sd"] for r in gap_rows], marker="o", capsize=4)
        ax.set(xlabel="age gap between two photos of the same person (years)", ylabel="cosine similarity (mean, bars show SD)",
               title="Same person similarity falls as the age gap grows")
        plt.setp(ax.get_xticklabels(), rotation=45, ha="right")
        fig.tight_layout(); fig.savefig(os.path.join(out, "similarity_by_gap.png"), dpi=150); plt.close(fig)
        made.append("similarity_by_gap.png")
    return made


def report(dataset, folder, people_limit, cache):
    from memory_aid import config
    records, skipped = list_images(dataset, folder, people_limit)
    adults = [r for r in records if r[2] >= ADULT_AGE]
    files = [os.path.basename(r[0]) for r in adults]
    missing_from_cache = [f for f in files if f not in cache]
    codes = {f: (None if np.isnan(cache[f][0]).any() else cache[f][0]) for f in files if f in cache}
    quality = {f: cache[f][1] for f in files if f in cache}
    no_face = [f for f in codes if codes[f] is None]

    by_person = collections.defaultdict(list)
    people_files = collections.defaultdict(list)
    for path, person, age in adults:
        f = os.path.basename(path)
        people_files[person].append(f)
        if codes.get(f) is not None:
            by_person[person].append((age, f))
    usable = {}
    for person, photos in by_person.items():
        photos.sort()
        if len(photos) >= 2:
            usable[person] = [(a, codes[f]) for a, f in photos]    # youngest first

    out = os.path.join(RESULTS_DIR, f"{dataset}_baseline" + (f"_trial{people_limit}" if people_limit else ""))
    os.makedirs(out, exist_ok=True)
    rng = np.random.default_rng(SEED)

    ver_rows, score_sets = verification(adults, codes) if dataset == "agedb" else ([], {})
    ident = identification(usable, rng) if len(usable) >= 20 else None
    n_eligible, strat_rows, _ = strategies(usable, rng)
    gap_rows, slope, n_pairs = similarity_by_gap(usable)
    qual_rows = quality_signals(people_files, codes, quality)
    q = np.array([quality[f] for f in codes if codes[f] is not None])
    ms = np.array([quality[f][4] for f in codes])

    write_csv(os.path.join(out, "verification_by_gap.csv"), ver_rows)
    write_csv(os.path.join(out, "enrolment_strategies.csv"), strat_rows)
    write_csv(os.path.join(out, "similarity_by_gap.csv"), gap_rows)
    write_csv(os.path.join(out, "quality_signals.csv"), qual_rows)
    if ident:
        write_csv(os.path.join(out, "identification_by_gap.csv"), ident["bands"])
    write_csv(os.path.join(out, "photos_with_no_face.csv"), [{"file": f} for f in sorted(no_face)])
    made = figures(out, ver_rows, score_sets, ident, gap_rows)
    child_rows, child_points, child_impostors = childhood(records, cache, rng) if EMBED_FROM_AGE[dataset] < ADULT_AGE else ([], [], [])
    if child_rows:
        write_csv(os.path.join(out, "childhood_photos.csv"), child_rows)
        fig_name = childhood_figure(out, child_points, child_impostors)
        if fig_name:
            made.append(fig_name)

    # ---------- the written report ----------
    L = []
    add = L.append
    add(f"# {dataset.upper() if dataset == 'fgnet' else 'AgeDB'} baseline results (no restoration)")
    add("")
    add(f"Produced by `benchmark.py` on {datetime.now():%d %B %Y at %H:%M}. Every number below was measured on this laptop "
        "by the live build pipeline. Nothing here is estimated or copied from a paper.")
    if people_limit:
        add("")
        add(f"**TRIAL RUN on the first {people_limit} people only. Do not report these numbers.**")
    if missing_from_cache:
        add("")
        add(f"**INCOMPLETE. {len(missing_from_cache)} adult images are not embedded yet. Run the benchmark again to finish.**")
    add("")
    add("## 1. Setup and counts")
    add("")
    add(table(["Item", "Value"], [
        ["Pipeline", f"SCRFD detector at {config.DET_SIZE[0]}, five landmark alignment to 112 x 112, frozen ArcFace ({config.MODEL_PACK}), unit length codes"],
        ["Face chosen when a photo shows several", "The face nearest the image centre"],
        ["Restoration", "None (this is the baseline)"],
        ["Images listed", f"{len(records)} ({skipped} files skipped because the name did not fit the pattern)"],
        ["People", len({p for _, p, _ in records})],
        ["Ages", f"{min(r[2] for r in records)} to {max(r[2] for r in records)}"],
        [f"Adult images (age {ADULT_AGE} and over)", f"{len(adults)} of {len({p for _, p, _ in adults})} people"],
        ["Adult images with no detectable face", f"{len(no_face)} of {len(codes)}, {ci(len(no_face), max(len(codes), 1), 2)}"],
        ["People with two or more usable adult photos", len(usable)],
        ["Time per image (read, detect, align, embed)", f"median {np.median(ms):.0f} ms, 95th percentile {np.percentile(ms, 95):.0f} ms"],
        ["Detector score of usable faces", f"median {np.median(q[:, 1]):.2f}, lowest {q[:, 1].min():.2f}"],
        ["Face size of usable faces (shorter side)", f"median {np.median(q[:, 2]):.0f} px, smallest {q[:, 2].min():.0f} px"],
    ]))
    add("")
    add(f"The photos with no detectable face are listed in `photos_with_no_face.csv`. Under the gated policy these are the only "
        f"photos that would be sent to restoration, so they are the workload of the restoration experiment.")

    if ver_rows:
        add("")
        add("## 2. Verification by age gap")
        add("")
        add(f"Protocol rebuilt as in Project 15, because the download has no official pair lists. People are dealt into {N_FOLDS} folds "
            f"with nobody in two folds. Each fold has up to {PAIRS_PER_FOLD} same person pairs whose ages differ by exactly the gap and "
            f"{PAIRS_PER_FOLD} different person pairs with the same exact gap (seed {SEED}). Thresholds are always chosen on nine folds and "
            "tested on the tenth. A pair with an undetected face counts as a non match. This is a reconstruction, so the numbers must not "
            "be compared digit for digit with published AgeDB results.")
        add("")
        add(table(["Gap (years)", "Pairs", "No face", "Accuracy ± SD over folds", "95% CI", "Error", "Error against 5 year gap", "AUC", "EER"],
                  [[r["gap_years"], r["pairs"], r["pairs_with_no_face"], f"{pct(r['accuracy'], 2)} ± {pct(r['accuracy_sd_folds'], 2)}",
                    f"{pct(r['accuracy_ci95_low'], 2)} to {pct(r['accuracy_ci95_high'], 2)}", pct(1 - r["accuracy"], 2),
                    f"{(1 - r['accuracy']) / max(1 - ver_rows[0]['accuracy'], 1e-9):.2f}x", f"{r['auc']:.5f}", pct(r["eer"], 2)]
                   for r in ver_rows]))
        add("")
        for target in FAR_TARGETS:
            n = f"far{target:g}"
            add(f"True accept rate at a false accept limit of {pct(target, 1)} (threshold set on nine folds, measured on the tenth).")
            add("")
            add(table(["Gap (years)", "Threshold", "TAR ± SD over folds", "95% CI (pooled)", "Measured FAR (mean)", "Worst fold FAR"],
                      [[r["gap_years"], f"{r[f'threshold_at_{n}']:.3f}", f"{pct(r[f'tar_at_{n}'], 2)} ± {pct(r[f'tar_at_{n}_sd_folds'], 2)}",
                        f"{pct(r[f'tar_at_{n}_ci95_low'], 2)} to {pct(r[f'tar_at_{n}_ci95_high'], 2)}",
                        pct(r[f"measured_far_at_{n}"], 2), pct(r[f"worst_fold_far_at_{n}"], 2)] for r in ver_rows]))
            add("")
        add(table(["Gap (years)", "Mean same person similarity", "Mean different person similarity"],
                  [[r["gap_years"], f"{r['mean_same_person_similarity']:.3f}", f"{r['mean_different_person_similarity']:.3f}"] for r in ver_rows]))

    if ident:
        k, u1, u2 = ident["split_sizes"]
        add("")
        add("## 3. Open set identification")
        add("")
        if dataset == "agedb":
            add("Note. The project plan reports identification on FG-NET and verification on AgeDB. This section runs the same identification "
                "code on AgeDB, which has far more people. The FG-NET run is in `results/fgnet_baseline`.")
            add("")
        add(f"Each person is enrolled with their youngest adult photo and probed with their oldest. {ident['people']} people have two or more "
            f"usable adult photos. For the open set test, {pct(UNKNOWN_SHARE, 0)} of the people are held out as unknowns in each of {N_SPLITS} random "
            f"splits ({k} enrolled, {u1} unknowns set the threshold, {u2} other unknowns measure the false positive rate).")
        add("")
        add(table(["Target FPIR", "Threshold (mean ± SD)", "TPIR (mean ± SD over splits)", "TPIR 2.5th to 97.5th percentile", "Measured FPIR on held out unknowns (mean ± SD)"],
                  [[pct(t, 0), f"{o[:, 0].mean():.3f} ± {o[:, 0].std():.3f}", f"{pct(o[:, 1].mean())} ± {pct(o[:, 1].std())}",
                    f"{pct(np.percentile(o[:, 1], 2.5))} to {pct(np.percentile(o[:, 1], 97.5))}", f"{pct(o[:, 2].mean())} ± {pct(o[:, 2].std())}"]
                   for t, o in ident["open"].items()]))
        add("")
        add(f"TPIR counts a probe as correct only when the right name is ranked first and the score reaches the threshold. With {u1} unknowns "
            f"setting the threshold, a 1% limit allows {int(np.floor(0.01 * u1 + 1e-9))} of them through, so the 1% row rests on very few people.")
        add("")
        r, n = ident["rank1_all"]
        add(f"Closed set rank 1 with all {n} people enrolled (for comparison with prior work only) is {ci(r, n)}. "
            f"Rank 1 among the enrolled people in the open set splits is {pct(ident['rank1_splits'].mean())} ± {pct(ident['rank1_splits'].std())}.")
        add("")
        add(table(["Gap between enrolled photo and probe (years)", "People", "Rank 1 (95% CI)", "Mean own similarity", "Lowest own similarity"],
                  [[b["age_gap_years"], b["people"], f"{pct(b['rank1'])} ({pct(b['rank1_ci95_low'])} to {pct(b['rank1_ci95_high'])})",
                    f"{b['mean_own_similarity']:.3f}", f"{b['lowest_own_similarity']:.3f}"] for b in ident["bands"]]))

    if strat_rows:
        add("")
        add("## 4. Enrolment strategy and combination rule (fixed photo budget)")
        add("")
        add(f"{n_eligible} people have four or more usable adult photos (the two youngest, a middle one and the oldest). The probe is always the oldest "
            "photo. One period means the two youngest photos. Spread means the youngest photo and the photo nearest the middle of the age range. "
            f"The threshold is calibrated separately for every configuration, on the same {N_SPLITS} splits, so the rows are paired.")
        add("")
        for target in FPIR_TARGETS:
            n = f"fpir{target:g}"
            add(table(["Configuration", f"TPIR at FPIR {pct(target, 0)} (mean ± SD)", "Gain over one photo (mean, 2.5th to 97.5th percentile)",
                       "Threshold", "Measured FPIR"],
                      [[r["configuration"], f"{pct(r[f'tpir_at_{n}'])} ± {pct(r[f'tpir_at_{n}_sd'])}",
                        "baseline" if r["references"] == 1 else
                        f"{r[f'tpir_gain_at_{n}'] * 100:+.1f} points ({r[f'tpir_gain_at_{n}_p2.5'] * 100:+.1f} to {r[f'tpir_gain_at_{n}_p97.5'] * 100:+.1f})",
                        f"{r[f'threshold_at_{n}']:.3f}", pct(r[f"measured_{n[:4]}_at_{n}"])] for r in strat_rows]))
            add("")
        add("Closed set rank 1 on the same people, with McNemar's exact test against the single photo baseline.")
        add("")
        add(table(["Configuration", "Rank 1 (95% CI)", "Probes gained", "Probes lost", "McNemar p", "Mean own similarity", "Years from probe to nearest reference"],
                  [[r["configuration"], f"{pct(r['rank1'])} ({pct(r['rank1_ci95_low'])} to {pct(r['rank1_ci95_high'])})",
                    "" if r["references"] == 1 else r["rank1_gained_vs_baseline"], "" if r["references"] == 1 else r["rank1_lost_vs_baseline"],
                    "" if r["references"] == 1 else ("< 0.0001" if r["mcnemar_p"] < 0.0001 else f"{r['mcnemar_p']:.4f}"),
                    f"{r['mean_own_similarity']:.3f}",
                    f"{r['mean_years_probe_to_nearest_reference']:.1f}"] for r in strat_rows]))
        add("")
        add("Caution. Spread places a reference closer in age to the probe (last column), so part of any gain comes from a smaller age gap "
            "and not from the spread itself.")

    if gap_rows:
        add("")
        add("## 5. Same person similarity against age gap")
        add("")
        add(f"All {n_pairs} pairs of usable adult photos of the same person. A straight line fit gives {slope * 10:+.3f} similarity per 10 years of gap.")
        add("")
        add(table(["Age gap (years)", "Pairs", "Mean similarity", "SD", "5th percentile"],
                  [[r["age_gap_years"], r["pairs"], f"{r['mean_similarity']:.3f}", f"{r['sd']:.3f}", f"{r['p5_similarity']:.3f}"] for r in gap_rows]))

    if qual_rows:
        add("")
        add("## 6. Quality signals (input for the quality gate)")
        add("")
        add("For each usable photo, its mean similarity to the same person's other photos is compared with three signals the enrolment log already "
            "records. A positive rho means a higher signal goes with a photo that matches its own person better.")
        add("")
        add(table(["Signal", "Photos", "Spearman rho", "p", "Own similarity, lowest quarter", "Own similarity, highest quarter", "Quartile cut points"],
                  [[r["signal"], r["photos"], f"{r['spearman_rho']:+.3f}", f"{r['p_value']:.2g}", f"{r['mean_own_similarity_lowest_quarter']:.3f}",
                    f"{r['mean_own_similarity_highest_quarter']:.3f}", r["quartile_cut_points"]] for r in qual_rows]))

    if child_rows:
        add("")
        add("## 7. Childhood photos")
        add("")
        add("Sections 3 to 6 use adult photos only, as the brief requires. This section asks a separate question. If the only photo of a person "
            "is from their childhood, does the system still know the adult? For each age band, every person with a usable photo in that band is "
            "enrolled with it (the youngest one in the band) and probed with their oldest adult photo. Everyone else enrolled in the same band "
            "acts as the other people in the gallery. The last row enrols an adult photo, for comparison.")
        add("")
        done = [r for r in child_rows if "rank1" in r]
        add(table(["Age in enrolled photo", "Photos listed", "No face found", "People", "Mean gap to the adult photo (years)",
                   "Mean own similarity", "5th percentile", "Mean other person similarity", "99th percentile other person"],
                  [[r["age_in_enrolled_photo"], r["photos_listed"], r["no_face"], r["people"],
                    f"{r['mean_gap_years']:.1f}" if "rank1" in r else "", f"{r['mean_own_similarity']:.3f}" if "rank1" in r else "too few",
                    f"{r['p5_own_similarity']:.3f}" if "rank1" in r else "", f"{r['mean_other_similarity']:.3f}" if "rank1" in r else "",
                    f"{r['p99_other_similarity']:.3f}" if "rank1" in r else ""] for r in child_rows]))
        add("")
        add(table(["Age in enrolled photo", "People", "AUC", "Rank 1 (95% CI)"] +
                  [f"TPIR at FPIR {pct(t, 0)} (mean ± SD)" for t in FPIR_TARGETS] + [f"Measured FPIR at {pct(t, 0)}" for t in FPIR_TARGETS] +
                  ["Enrolled / set threshold / test"],
                  [[r["age_in_enrolled_photo"], r["people"], f"{r['auc']:.4f}",
                    f"{pct(r['rank1'])} ({pct(r['rank1_ci95_low'])} to {pct(r['rank1_ci95_high'])})"] +
                   [f"{pct(r[f'tpir_at_fpir{t:g}'])} ± {pct(r[f'tpir_at_fpir{t:g}_sd'])}" if f"tpir_at_fpir{t:g}" in r else "too few people"
                    for t in FPIR_TARGETS] +
                   [pct(r[f"measured_fpir_at_fpir{t:g}"]) if f"measured_fpir_at_fpir{t:g}" in r else "" for t in FPIR_TARGETS] +
                   [r.get("open_set_sizes", "")] for r in done]))
        add("")
        add("How to read this. Own similarity is the score between the enrolled photo and the same person as an adult. The system can only name "
            "the adult when that score is clearly above what different people score against each other (the last two columns of the first table). "
            "AUC is the chance that a same person score beats a different person score, where 0.5 is guessing and 1 is perfect.")
        add("")
        add("Cautions. Each band has only a few dozen people, so the intervals are wide and the open set figures rest on about a dozen unknowns "
            "per split. A 1% FPIR limit allows none of them through, so that column mostly shows how unstable such a small test is. The mean gap "
            "differs between rows, so the age of the enrolled photo and the size of the gap cannot be separated here. The rows are not the same "
            "people, because not everyone has a photo in every band.")
    add("")
    add("## Caveats to state with these numbers")
    add("")
    if dataset == "agedb":
        add("* This AgeDB copy is a third party download with 567 people in the file names where the paper reports 568. Its provenance still has to be recorded.")
        add("* The verification pairs are a reconstruction of the protocol, not the official lists.")
        add("* The people are public figures, mostly photographed professionally. Relatives, who look more alike, are not represented among the impostors.")
    else:
        add("* This FG-NET copy is a third party download (a Kaggle style archive with `images`, `points` and `Data_files` folders). Its provenance still has to be recorded.")
        add("* FG-NET is small (82 people). Most published work on it uses a leave one person out protocol, so these numbers must not be compared digit for digit with published results.")
        add("* The photos are scanned personal prints of mixed quality, some in black and white. That makes them closer to the photos a family would enrol than AgeDB is, but nothing here separates the effect of age from the effect of scan quality.")
        add("* Relatives, who look more alike than strangers, are not represented among the other people.")
    add("* Photos of the same person share pairs, so the pairs are not fully independent and the Wilson intervals are approximate.")
    add("* The age labels come from the file names and were not checked.")
    add("* No restoration, no quality gate and one reference per person unless section 4 says otherwise. This is the baseline the later conditions are compared with.")
    add("")
    add("## Files")
    add("")
    for f in ["verification_by_gap.csv", "identification_by_gap.csv", "enrolment_strategies.csv", "similarity_by_gap.csv",
              "quality_signals.csv", "photos_with_no_face.csv", "childhood_photos.csv"] + made:
        if os.path.exists(os.path.join(out, f)):
            add(f"* `{f}`")
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print(f"report written to {os.path.join(out, 'report.md')}", flush=True)
    return out


def main():
    p = argparse.ArgumentParser(description="Baseline benchmark on the live pipeline")
    p.add_argument("dataset", choices=list(DATASETS))
    p.add_argument("--data", default=None, help="folder with the images")
    p.add_argument("--people", type=int, default=None, help="quick trial on the first N people")
    p.add_argument("--workers", type=int, default=1, help="number of embedding processes")
    p.add_argument("--report-only", action="store_true")
    p.add_argument("--worker", type=int, default=None, help=argparse.SUPPRESS)
    a = p.parse_args()
    folder = a.data or DATASETS[a.dataset]
    if a.worker is not None:                                       # started by embed_all, not by hand
        embed_worker(a.dataset, folder, a.people, a.worker, a.workers)
        return
    cache = merge_parts(a.dataset) if a.report_only else embed_all(a.dataset, folder, a.people, a.workers)
    report(a.dataset, folder, a.people, cache)


if __name__ == "__main__":
    main()
