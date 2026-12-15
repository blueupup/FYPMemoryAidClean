# AgeDB baseline results (no restoration)

Produced by `benchmark.py` on 16 November 2026 at 06:19. Every number below was measured on this laptop by the live build pipeline. Nothing here is estimated or copied from a paper.

## 1. Setup and counts

| Item | Value |
|---|---|
| Pipeline | SCRFD detector at 320, five landmark alignment to 112 x 112, frozen ArcFace (buffalo_l), unit length codes |
| Face chosen when a photo shows several | The face nearest the image centre |
| Restoration | None (this is the baseline) |
| Images listed | 16488 (0 files skipped because the name did not fit the pattern) |
| People | 567 |
| Ages | 1 to 101 |
| Adult images (age 18 and over) | 16171 of 567 people |
| Adult images with no detectable face | 10 of 16171, 0.06% (0.03% to 0.11%) |
| People with two or more usable adult photos | 566 |
| Time per image (read, detect, align, embed) | median 1814 ms, 95th percentile 1948 ms |
| Detector score of usable faces | median 0.86, lowest 0.60 |
| Face size of usable faces (shorter side) | median 125 px, smallest 23 px |

The photos with no detectable face are listed in `photos_with_no_face.csv`. Under the gated policy these are the only photos that would be sent to restoration, so they are the workload of the restoration experiment.

## 2. Verification by age gap

Protocol rebuilt as in Project 15, because the download has no official pair lists. People are dealt into 10 folds with nobody in two folds. Each fold has up to 300 same person pairs whose ages differ by exactly the gap and 300 different person pairs with the same exact gap (seed 15). Thresholds are always chosen on nine folds and tested on the tenth. A pair with an undetected face counts as a non match. This is a reconstruction, so the numbers must not be compared digit for digit with published AgeDB results.

| Gap (years) | Pairs | No face | Accuracy ± SD over folds | 95% CI | Error | Error against 5 year gap | AUC | EER |
|---|---|---|---|---|---|---|---|---|
| 5 | 6000 | 6 | 98.67% ± 0.51% | 98.34% to 98.93% | 1.33% | 1.00x | 0.99338 | 1.83% |
| 10 | 6000 | 6 | 98.93% ± 0.50% | 98.64% to 99.16% | 1.07% | 0.80x | 0.99447 | 1.40% |
| 20 | 6000 | 7 | 98.42% ± 0.50% | 98.07% to 98.70% | 1.58% | 1.19x | 0.99120 | 2.23% |
| 30 | 5968 | 5 | 98.66% ± 0.35% | 98.33% to 98.92% | 1.34% | 1.01x | 0.99256 | 1.89% |

True accept rate at a false accept limit of 1.0% (threshold set on nine folds, measured on the tenth).

| Gap (years) | Threshold | TAR ± SD over folds | 95% CI (pooled) | Measured FAR (mean) | Worst fold FAR |
|---|---|---|---|---|---|
| 5 | 0.189 | 97.97% ± 0.74% | 97.40% to 98.41% | 1.00% | 2.67% |
| 10 | 0.171 | 98.57% ± 0.72% | 98.07% to 98.93% | 1.00% | 1.67% |
| 20 | 0.179 | 97.47% ± 0.70% | 96.84% to 97.97% | 0.97% | 2.00% |
| 30 | 0.154 | 97.98% ± 0.60% | 97.41% to 98.43% | 1.07% | 2.00% |

True accept rate at a false accept limit of 0.1% (threshold set on nine folds, measured on the tenth).

| Gap (years) | Threshold | TAR ± SD over folds | 95% CI (pooled) | Measured FAR (mean) | Worst fold FAR |
|---|---|---|---|---|---|
| 5 | 0.267 | 97.27% ± 1.08% | 96.62% to 97.79% | 0.13% | 1.00% |
| 10 | 0.235 | 98.03% ± 1.02% | 97.47% to 98.47% | 0.13% | 0.67% |
| 20 | 0.244 | 96.67% ± 1.22% | 95.96% to 97.25% | 0.13% | 0.67% |
| 30 | 0.223 | 96.76% ± 0.86% | 96.07% to 97.34% | 0.13% | 0.67% |

| Gap (years) | Mean same person similarity | Mean different person similarity |
|---|---|---|
| 5 | 0.571 | 0.016 |
| 10 | 0.552 | 0.012 |
| 20 | 0.499 | 0.012 |
| 30 | 0.450 | 0.013 |

## 3. Open set identification

Note. The project plan reports identification on FG-NET and verification on AgeDB. This section runs the identification code on AgeDB because FG-NET is not on the laptop yet, so treat it as a rehearsal of the method on a larger set.

Each person is enrolled with their youngest adult photo and probed with their oldest. 566 people have two or more usable adult photos. For the open set test, 40% of the people are held out as unknowns in each of 100 random splits (340 enrolled, 113 unknowns set the threshold, 113 other unknowns measure the false positive rate).

| Target FPIR | Threshold (mean ± SD) | TPIR (mean ± SD over splits) | TPIR 2.5th to 97.5th percentile | Measured FPIR on held out unknowns (mean ± SD) |
|---|---|---|---|---|
| 1% | 0.316 ± 0.038 | 65.3% ± 10.6% | 40.0% to 79.3% | 1.7% ± 1.5% |
| 10% | 0.250 ± 0.005 | 81.4% ± 1.6% | 78.1% to 84.1% | 10.2% ± 4.2% |

TPIR counts a probe as correct only when the right name is ranked first and the score reaches the threshold. With 113 unknowns setting the threshold, a 1% limit allows 1 of them through, so the 1% row rests on very few people.

Closed set rank 1 with all 566 people enrolled (for comparison with prior work only) is 84.6% (81.4% to 87.4%). Rank 1 among the enrolled people in the open set splits is 86.6% ± 1.4%.

| Gap between enrolled photo and probe (years) | People | Rank 1 (95% CI) | Mean own similarity | Lowest own similarity |
|---|---|---|---|---|
| 0 to 9 | 2 | 100.0% (34.2% to 100.0%) | 0.636 | 0.624 |
| 10 to 19 | 14 | 78.6% (52.4% to 92.4%) | 0.384 | 0.080 |
| 20 to 29 | 41 | 92.7% (80.6% to 97.5%) | 0.451 | -0.026 |
| 30+ | 509 | 84.1% (80.7% to 87.0%) | 0.350 | -0.144 |

## 4. Enrolment strategy and combination rule (fixed photo budget)

566 people have four or more usable adult photos (the two youngest, a middle one and the oldest). The probe is always the oldest photo. One period means the two youngest photos. Spread means the youngest photo and the photo nearest the middle of the age range. The threshold is calibrated separately for every configuration, on the same 100 splits, so the rows are paired.

| Configuration | TPIR at FPIR 1% (mean ± SD) | Gain over one photo (mean, 2.5th to 97.5th percentile) | Threshold | Measured FPIR |
|---|---|---|---|---|
| 1 photo, youngest | 66.2% ± 11.0% | baseline | 0.312 | 1.8% |
| 2 photos, one period, max | 77.0% ± 11.0% | +10.8 points (-2.4 to +18.5) | 0.333 | 1.9% |
| 2 photos, one period, mean | 82.5% ± 4.8% | +16.3 points (+6.2 to +41.5) | 0.315 | 1.7% |
| 2 photos, spread, max | 88.7% ± 8.4% | +22.5 points (+2.4 to +39.8) | 0.349 | 1.7% |
| 2 photos, spread, mean | 90.1% ± 4.4% | +23.9 points (+12.5 to +50.9) | 0.339 | 1.8% |

| Configuration | TPIR at FPIR 10% (mean ± SD) | Gain over one photo (mean, 2.5th to 97.5th percentile) | Threshold | Measured FPIR |
|---|---|---|---|---|
| 1 photo, youngest | 81.4% ± 1.6% | baseline | 0.249 | 10.6% |
| 2 photos, one period, max | 91.2% ± 1.2% | +9.8 points (+7.2 to +12.2) | 0.265 | 10.5% |
| 2 photos, one period, mean | 91.1% ± 1.2% | +9.7 points (+6.9 to +12.1) | 0.259 | 10.5% |
| 2 photos, spread, max | 96.2% ± 0.9% | +14.9 points (+11.8 to +17.4) | 0.274 | 10.6% |
| 2 photos, spread, mean | 96.5% ± 0.6% | +15.2 points (+12.5 to +18.2) | 0.268 | 10.4% |

Closed set rank 1 on the same people, with McNemar's exact test against the single photo baseline.

| Configuration | Rank 1 (95% CI) | Probes gained | Probes lost | McNemar p | Mean own similarity | Years from probe to nearest reference |
|---|---|---|---|---|---|---|
| 1 photo, youngest | 84.6% (81.4% to 87.4%) |  |  |  | 0.360 | 47.6 |
| 2 photos, one period, max | 93.3% (90.9% to 95.1%) | 52 | 3 | < 0.0001 | 0.416 | 44.8 |
| 2 photos, one period, mean | 93.8% (91.5% to 95.5%) | 56 | 4 | < 0.0001 | 0.425 | 44.8 |
| 2 photos, spread, max | 97.5% (95.9% to 98.5%) | 75 | 2 | < 0.0001 | 0.493 | 24.1 |
| 2 photos, spread, mean | 97.2% (95.5% to 98.3%) | 73 | 2 | < 0.0001 | 0.495 | 24.1 |

Caution. Spread places a reference closer in age to the probe (last column), so part of any gain comes from a smaller age gap and not from the spread itself.

## 5. Same person similarity against age gap

All 247730 pairs of usable adult photos of the same person. A straight line fit gives -0.046 similarity per 10 years of gap.

| Age gap (years) | Pairs | Mean similarity | SD | 5th percentile |
|---|---|---|---|---|
| 0 to 4 | 45917 | 0.589 | 0.129 | 0.386 |
| 5 to 9 | 45099 | 0.564 | 0.126 | 0.359 |
| 10 to 14 | 36325 | 0.540 | 0.122 | 0.339 |
| 15 to 19 | 29446 | 0.514 | 0.121 | 0.315 |
| 20 to 24 | 24136 | 0.489 | 0.121 | 0.286 |
| 25 to 29 | 19371 | 0.466 | 0.116 | 0.276 |
| 30 to 34 | 15039 | 0.443 | 0.116 | 0.248 |
| 35 to 39 | 11540 | 0.422 | 0.115 | 0.229 |
| 40 to 44 | 8470 | 0.402 | 0.113 | 0.204 |
| 45+ | 12387 | 0.373 | 0.115 | 0.162 |

## 6. Quality signals (input for the quality gate)

For each usable photo, its mean similarity to the same person's other photos is compared with three signals the enrolment log already records. A positive rho means a higher signal goes with a photo that matches its own person better.

| Signal | Photos | Spearman rho | p | Own similarity, lowest quarter | Own similarity, highest quarter | Quartile cut points |
|---|---|---|---|---|---|---|
| detector score | 16160 | +0.285 | 3.1e-300 | 0.485 | 0.546 | 0.84 / 0.86 / 0.88 |
| face size (pixels) | 16160 | +0.183 | 2.3e-122 | 0.489 | 0.531 | 94.28 / 125.42 / 167.56 |
| raw code length | 16160 | -0.025 | 0.0015 | 0.526 | 0.519 | 21.37 / 22.53 / 23.70 |

## Caveats to state with these numbers

* This AgeDB copy is a third party download with 567 people in the file names where the paper reports 568. Its provenance still has to be recorded.
* The verification pairs are a reconstruction of the protocol, not the official lists.
* Photos of the same person share pairs, so the pairs are not fully independent and the Wilson intervals are approximate.
* The people are public figures, mostly photographed professionally. Relatives, who look more alike, are not represented among the impostors.
* The age labels come from the file names and were not checked.
* No restoration, no quality gate and one reference per person unless section 4 says otherwise. This is the baseline the later conditions are compared with.

## Files

* `verification_by_gap.csv`
* `identification_by_gap.csv`
* `enrolment_strategies.csv`
* `similarity_by_gap.csv`
* `quality_signals.csv`
* `photos_with_no_face.csv`
* `verification_error.png`
* `verification_scores.png`
* `identification_gap.png`
* `similarity_by_gap.png`
