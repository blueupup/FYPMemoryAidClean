# =============================================================================
# template_update.py: an offline test of template updating (nothing in the app changes)
# =============================================================================
# The question: if the memory aid added a person's live face code as an extra
# reference whenever it recognised them confidently, would it keep up as people
# age, and how often would it add a face to the WRONG person (template poisoning)?
#
# It uses only the face codes already cached by benchmark.py. No image is read.
#
#   python template_update.py agedb
#   python template_update.py fgnet            adults only, like the main protocol
#   python template_update.py fgnet --child    enrol the youngest photo at ANY age
#
# Protocol (the same open set setup as benchmark.py, section 3):
#   * people with 3 or more usable photos. The youngest is enrolled, the oldest is
#     the test probe ("the person today"), and every photo in between is a visit
#   * in each of 100 random splits, 40% of the people are unknown visitors. Half of
#     them later set the threshold, half measure the false positive rate
#   * visits happen in rounds: round r is everyone's r-th visit, known people and
#     unknown visitors alike, so strangers get chances to be wrongly added too
#   * a visit may be added to whoever it matches best, under one of the rules below.
#     The decision levels come from the 4,281 LFW strangers against the starting
#     gallery, exactly as the app computes its threshold and its Strong level
#   * at the end, the threshold is calibrated again for every rule at a fixed FPIR
#     on the unknowns, and TPIR is measured on the oldest photos
# =============================================================================

import argparse
import collections
import csv
import os
import re
import time

import numpy as np

import benchmark as bm
from memory_aid import config
from memory_aid.calibrate import threshold_for

RULES = [
    ("youngest photo only", "none"),
    ("update at the threshold", "threshold"),
    ("update on a Strong match", "strong"),
    ("update on a Strong match, relative confirms", "strong_confirm"),
    ("every visit added correctly (upper bound)", "oracle"),
]


def norm_name(text):
    return re.sub(r"[^a-z]", "", text.lower())


def load_people(dataset, child):
    """{person: [(age, code), ...] youngest first}, for people with 3+ usable photos and an adult oldest photo."""
    z = np.load(bm.cache_file(dataset))
    parse = bm.parse_agedb if dataset == "agedb" else bm.parse_fgnet
    from_age = 0 if child else bm.ADULT_AGE
    by = collections.defaultdict(list)
    for name, code in zip(z["names"], z["codes"]):
        info = parse(str(name))
        if info is None or np.isnan(code).any() or info[1] < from_age:
            continue
        by[info[0]].append((info[1], str(name), code.astype(np.float32)))
    out = {}
    for person, photos in by.items():
        photos.sort(key=lambda x: (x[0], x[1]))
        if len(photos) >= 3 and photos[-1][0] >= bm.ADULT_AGE:
            out[person] = [(a, c) for a, _, c in photos]
    return out


def lfw_strangers(exclude):
    """One LFW code per person, leaving out anyone whose name is also a dataset identity (AgeDB has celebrities)."""
    codes = np.load(config.LFW_CODES)
    paths = open(config.LFW_PATHS).read().splitlines()
    seen, rows, dropped = set(), [], set()
    for i, p in enumerate(paths):
        person = os.path.basename(os.path.dirname(p))
        if person in seen or np.isnan(codes[i]).any():
            continue
        seen.add(person)
        if norm_name(person) in exclude:
            dropped.add(person)
            continue
        rows.append(i)
    return codes[rows].astype(np.float32), sorted(dropped)


def gallery(refs, known):
    """All references in one table, each enrolled person's block side by side: (table, block starts, person ids)."""
    sizes = [len(refs[p]) for p in known]
    return np.stack([c for p in known for c in refs[p]]), np.concatenate([[0], np.cumsum(sizes)[:-1]]), np.asarray(known)


def best_two(X, g):
    """For each row of X: best person, best score, runner up score (max rule over each person's references)."""
    table, starts, ids = g
    M = np.maximum.reduceat(X @ table.T, starts, axis=1)             # (m, enrolled people), each person's best reference
    order = np.argsort(M, axis=1)
    rows = np.arange(len(X))
    second = M[rows, order[:, -2]] if M.shape[1] > 1 else np.full(len(X), -np.inf)
    return ids[order[:, -1]], M[rows, order[:, -1]], second


def run_split(people, names, known, calib, test, strangers, rule):
    # every person's references, as indices into one table: known people start with their youngest photo
    refs = {i: [people[names[i]][0][1]] for i in known}
    levels = None
    if rule in ("threshold", "strong", "strong_confirm"):
        R = np.stack([refs[i][0] for i in known])
        best = (strangers @ R.T).max(axis=1)                       # one reference per person at the start
        levels = {"threshold": threshold_for(best, config.DEFAULT_FPIR),
                  "strong": float(best[best < config.CONFIDENCE_SAME_PICTURE].max())}

    # the visits: known people's middle photos, unknown visitors' photos except their oldest (their probe)
    visits = {}
    for i in known:
        visits[i] = people[names[i]][1:-1]
    for i in list(calib) + list(test):
        visits[i] = people[names[i]][:-1]
    known_set = set(known.tolist())
    counts = collections.Counter()
    rounds = max(len(v) for v in visits.values())
    for r in range(rounds):
        batch = [(i, v[r][1]) for i, v in visits.items() if r < len(v)]
        if rule == "none" or not batch:
            continue
        if rule == "oracle":
            for i, code in batch:
                if i in known_set:
                    refs[i].append(code)
                    counts["correct"] += 1
            continue
        X = np.stack([c for _, c in batch])
        b, s, s2 = best_two(X, gallery(refs, known))
        added = []
        for (i, code), bi, si, s2i in zip(batch, b, s, s2):
            if rule == "threshold":
                accept = si >= levels["threshold"]
            else:
                accept = si > levels["strong"] and s2i < levels["threshold"]
            if not accept:
                continue
            right = bi == i
            if rule == "strong_confirm" and not right:
                counts["refused_by_relative"] += 1
                continue
            counts["correct" if right else ("wrong_known" if i in known_set else "wrong_stranger")] += 1
            added.append((int(bi), code))
        for bi, code in added:                                     # applied after the round, as if the visits were on one day
            refs[bi].append(code)

    # the final test, with the threshold calibrated again for this rule (brief, section 6)
    g = gallery(refs, known)
    oldest = lambda idx: np.stack([people[names[i]][-1][1] for i in idx])
    kb, ks, _ = best_two(oldest(known), g)
    _, cs, _ = best_two(oldest(calib), g)
    _, ts, _ = best_two(oldest(test), g)
    right = kb == known
    res = {"rank1": float(right.mean())}
    for target in bm.FPIR_TARGETS:
        t = bm.threshold_at(cs, target)
        res[f"tpir{target:g}"] = float(np.mean(right & (ks >= t)))
        res[f"fpir{target:g}"] = float(np.mean(ts >= t))
    gaps = []
    for i in known:
        probe_age = people[names[i]][-1][0]
        ref_ages = [a for a, c in people[names[i]][:-1] if any(c is x for x in refs[i])]
        gaps.append(probe_age - max(ref_ages) if ref_ages else np.nan)
    res["years_to_newest_reference"] = float(np.nanmean(gaps))
    res["poisoned_people"] = int(sum(any(not any(c is y for _, y in people[names[i]]) for c in refs[i]) for i in known))
    res["known"], res["visits"] = len(known), sum(len(v) for v in visits.values())
    res["stranger_visits"] = sum(len(visits[i]) for i in list(calib) + list(test))
    res.update({k: counts[k] for k in ("correct", "wrong_known", "wrong_stranger", "refused_by_relative")})
    if levels:
        res.update({f"level_{k}": v for k, v in levels.items()})
    return res


def summarise(rows, base):
    a = lambda k: np.array([r[k] for r in rows], float)
    out = {"splits": len(rows)}
    for k in ["rank1", "tpir0.01", "tpir0.1", "fpir0.01", "fpir0.1", "years_to_newest_reference", "poisoned_people",
              "correct", "wrong_known", "wrong_stranger", "refused_by_relative", "known", "visits", "stranger_visits"]:
        out[k], out[k + "_sd"] = float(a(k).mean()), float(a(k).std())
    for k in ("level_threshold", "level_strong"):
        if k in rows[0]:
            out[k] = float(a(k).mean())
    accepted = a("correct") + a("wrong_known") + a("wrong_stranger")
    out["accepted"] = float(accepted.mean())
    out["wrong_share"] = float((a("wrong_known") + a("wrong_stranger")).sum() / max(accepted.sum(), 1))
    for target in bm.FPIR_TARGETS:
        d = a(f"tpir{target:g}") - np.array([r[f"tpir{target:g}"] for r in base], float)
        out[f"gain{target:g}"] = float(d.mean())
        out[f"gain{target:g}_p2.5"], out[f"gain{target:g}_p97.5"] = float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))
    return out


def main():
    p = argparse.ArgumentParser(description="Offline test of template updating on the cached benchmark codes")
    p.add_argument("dataset", choices=["agedb", "fgnet"])
    p.add_argument("--child", action="store_true", help="FG-NET: enrol the youngest photo at any age, not only adults")
    p.add_argument("--splits", type=int, default=bm.N_SPLITS)
    a = p.parse_args()
    start = time.perf_counter()
    people = load_people(a.dataset, a.child)
    names = sorted(people)
    strangers, dropped = lfw_strangers({norm_name(n) for n in names} if a.dataset == "agedb" else set())
    bm.N_SPLITS = a.splits
    splits = bm.make_splits(len(names), np.random.default_rng(bm.SEED))
    tag = a.dataset + ("_child" if a.child else "")
    print(f"{tag}: {len(names)} people with 3+ usable photos, {sum(len(v) for v in people.values())} photos, "
          f"{len(strangers)} LFW strangers ({len(dropped)} left out as dataset identities), {len(splits)} splits", flush=True)

    per_rule = {}
    for label, rule in RULES:
        per_rule[rule] = [run_split(people, names, k, c, t, strangers, rule) for k, c, t in splits]
        print(f"  {label}: done ({time.perf_counter() - start:.0f} s)", flush=True)
    base = per_rule["none"]
    summary = [{"rule": label, **summarise(per_rule[rule], base)} for label, rule in RULES]

    out = os.path.join(bm.RESULTS_DIR, "template_update")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, f"{tag}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for row in summary for k in row)))
        w.writeheader()
        w.writerows(summary)
    ages = [p_[-1][0] - p_[0][0] for p_ in people.values()]
    meta = {"people": len(names), "photos": sum(len(v) for v in people.values()), "strangers": len(strangers),
            "dropped": len(dropped), "splits": len(splits), "sizes": tuple(len(x) for x in splits[0]),
            "mean_gap": float(np.mean(ages)), "seconds": time.perf_counter() - start}
    write_part(out, tag, summary, meta)
    print(f"written to {out}", flush=True)


def write_part(out, tag, summary, meta):
    pc = lambda x: f"{100 * x:.1f}%"
    L = [f"## {tag}", "",
         f"{meta['people']} people with three or more usable photos ({meta['photos']} photos). Mean gap from the enrolled "
         f"(youngest) photo to the test (oldest) photo {meta['mean_gap']:.1f} years. {meta['splits']} splits of "
         f"{meta['sizes'][0]} enrolled people, {meta['sizes'][1]} unknowns setting the threshold and {meta['sizes'][2]} "
         f"measuring the false positive rate. Decision levels from {meta['strangers']} LFW strangers"
         + (f" ({meta['dropped']} LFW people left out because they are also AgeDB identities)." if meta["dropped"] else "."),
         ""]
    L.append("| Rule | TPIR at FPIR 1% | TPIR at FPIR 10% | Gain at 10% over youngest only (2.5th to 97.5th percentile) | "
             "Measured FPIR at 10% | Rank 1 | Years from probe to newest reference |")
    L.append("|---|---|---|---|---|---|---|")
    for s in summary:
        gain = "baseline" if s["rule"].startswith("youngest") else \
            f"{100 * s['gain0.1']:+.1f} points ({100 * s['gain0.1_p2.5']:+.1f} to {100 * s['gain0.1_p97.5']:+.1f})"
        L.append(f"| {s['rule']} | {pc(s['tpir0.01'])} ± {pc(s['tpir0.01_sd'])} | {pc(s['tpir0.1'])} ± {pc(s['tpir0.1_sd'])} | "
                 f"{gain} | {pc(s['fpir0.1'])} | {pc(s['rank1'])} | {s['years_to_newest_reference']:.1f} |")
    L += ["", "| Rule | Visits per split (strangers) | Added per split | Added to the wrong person | Of those, strangers | "
              "Refused by the relative | Enrolled people with a wrong reference | Levels used (threshold / Strong) |",
          "|---|---|---|---|---|---|---|---|"]
    for s in summary:
        if s["rule"].startswith("youngest"):
            continue
        lv = f"{s['level_threshold']:.3f} / {s['level_strong']:.3f}" if "level_threshold" in s else ""
        wrong = s["wrong_known"] + s["wrong_stranger"]
        L.append(f"| {s['rule']} | {s['visits']:.0f} ({s['stranger_visits']:.0f}) | {s['accepted']:.1f} | "
                 f"{wrong:.2f} ({pc(s['wrong_share'])} of added) | {s['wrong_stranger']:.2f} | {s['refused_by_relative']:.2f} | "
                 f"{s['poisoned_people']:.2f} of {s['known']:.0f} | {lv} |")
    L += ["", f"Run time {meta['seconds'] / 60:.1f} min.", ""]
    with open(os.path.join(out, f"{tag}.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L))


if __name__ == "__main__":
    main()
