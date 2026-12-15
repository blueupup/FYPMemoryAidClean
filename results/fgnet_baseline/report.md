# FGNET baseline results (no restoration)

Produced by `benchmark.py` on 17 November 2026 at 01:19. Every number below was measured on this laptop by the live build pipeline. Nothing here is estimated or copied from a paper.

## 1. Setup and counts

| Item | Value |
|---|---|
| Pipeline | SCRFD detector at 320, five landmark alignment to 112 x 112, frozen ArcFace (buffalo_l), unit length codes |
| Face chosen when a photo shows several | The face nearest the image centre |
| Restoration | None (this is the baseline) |
| Images listed | 1002 (0 files skipped because the name did not fit the pattern) |
| People | 82 |
| Ages | 0 to 69 |
| Adult images (age 18 and over) | 362 of 64 people |
| Adult images with no detectable face | 0 of 362, 0.00% (0.00% to 1.05%) |
| People with two or more usable adult photos | 59 |
| Time per image (read, detect, align, embed) | median 588 ms, 95th percentile 730 ms |
| Detector score of usable faces | median 0.84, lowest 0.62 |
| Face size of usable faces (shorter side) | median 266 px, smallest 178 px |

The photos with no detectable face are listed in `photos_with_no_face.csv`. Under the gated policy these are the only photos that would be sent to restoration, so they are the workload of the restoration experiment.

## 3. Open set identification

Each person is enrolled with their youngest adult photo and probed with their oldest. 59 people have two or more usable adult photos. For the open set test, 40% of the people are held out as unknowns in each of 100 random splits (35 enrolled, 12 unknowns set the threshold, 12 other unknowns measure the false positive rate).

| Target FPIR | Threshold (mean ± SD) | TPIR (mean ± SD over splits) | TPIR 2.5th to 97.5th percentile | Measured FPIR on held out unknowns (mean ± SD) |
|---|---|---|---|---|
| 1% | 0.290 ± 0.034 | 98.3% ± 1.7% | 94.3% to 100.0% | 8.4% ± 10.5% |
| 10% | 0.255 ± 0.028 | 98.9% ± 1.4% | 97.1% to 100.0% | 15.1% ± 12.6% |

TPIR counts a probe as correct only when the right name is ranked first and the score reaches the threshold. With 12 unknowns setting the threshold, a 1% limit allows 0 of them through, so the 1% row rests on very few people.

Closed set rank 1 with all 59 people enrolled (for comparison with prior work only) is 100.0% (93.9% to 100.0%). Rank 1 among the enrolled people in the open set splits is 100.0% ± 0.0%.

| Gap between enrolled photo and probe (years) | People | Rank 1 (95% CI) | Mean own similarity | Lowest own similarity |
|---|---|---|---|---|
| 0 to 9 | 19 | 100.0% (83.2% to 100.0%) | 0.669 | 0.489 |
| 10 to 19 | 14 | 100.0% (78.5% to 100.0%) | 0.515 | 0.361 |
| 20 to 29 | 17 | 100.0% (81.6% to 100.0%) | 0.489 | 0.386 |
| 30+ | 9 | 100.0% (70.1% to 100.0%) | 0.438 | 0.236 |

## 4. Enrolment strategy and combination rule (fixed photo budget)

42 people have four or more usable adult photos (the two youngest, a middle one and the oldest). The probe is always the oldest photo. One period means the two youngest photos. Spread means the youngest photo and the photo nearest the middle of the age range. The threshold is calibrated separately for every configuration, on the same 100 splits, so the rows are paired.

| Configuration | TPIR at FPIR 1% (mean ± SD) | Gain over one photo (mean, 2.5th to 97.5th percentile) | Threshold | Measured FPIR |
|---|---|---|---|---|
| 1 photo, youngest | 97.5% ± 3.0% | baseline | 0.280 | 10.2% |
| 2 photos, one period, max | 97.6% ± 2.4% | +0.0 points (-4.0 to +4.0) | 0.293 | 11.2% |
| 2 photos, one period, mean | 98.1% ± 2.0% | +0.6 points (-4.0 to +8.0) | 0.295 | 12.2% |
| 2 photos, spread, max | 100.0% ± 0.0% | +2.5 points (+0.0 to +10.1) | 0.308 | 9.8% |
| 2 photos, spread, mean | 100.0% ± 0.0% | +2.5 points (+0.0 to +10.1) | 0.309 | 10.9% |

| Configuration | TPIR at FPIR 10% (mean ± SD) | Gain over one photo (mean, 2.5th to 97.5th percentile) | Threshold | Measured FPIR |
|---|---|---|---|---|
| 1 photo, youngest | 97.5% ± 3.0% | baseline | 0.280 | 10.2% |
| 2 photos, one period, max | 97.6% ± 2.4% | +0.0 points (-4.0 to +4.0) | 0.293 | 11.2% |
| 2 photos, one period, mean | 98.1% ± 2.0% | +0.6 points (-4.0 to +8.0) | 0.295 | 12.2% |
| 2 photos, spread, max | 100.0% ± 0.0% | +2.5 points (+0.0 to +10.1) | 0.308 | 9.8% |
| 2 photos, spread, mean | 100.0% ± 0.0% | +2.5 points (+0.0 to +10.1) | 0.309 | 10.9% |

Closed set rank 1 on the same people, with McNemar's exact test against the single photo baseline.

| Configuration | Rank 1 (95% CI) | Probes gained | Probes lost | McNemar p | Mean own similarity | Years from probe to nearest reference |
|---|---|---|---|---|---|---|
| 1 photo, youngest | 100.0% (91.6% to 100.0%) |  |  |  | 0.496 | 22.8 |
| 2 photos, one period, max | 100.0% (91.6% to 100.0%) | 0 | 0 | 1.0000 | 0.563 | 19.6 |
| 2 photos, one period, mean | 100.0% (91.6% to 100.0%) | 0 | 0 | 1.0000 | 0.580 | 19.6 |
| 2 photos, spread, max | 100.0% (91.6% to 100.0%) | 0 | 0 | 1.0000 | 0.658 | 11.5 |
| 2 photos, spread, mean | 100.0% (91.6% to 100.0%) | 0 | 0 | 1.0000 | 0.652 | 11.5 |

Caution. Spread places a reference closer in age to the probe (last column), so part of any gain comes from a smaller age gap and not from the spread itself.

## 5. Same person similarity against age gap

All 1164 pairs of usable adult photos of the same person. A straight line fit gives -0.063 similarity per 10 years of gap.

| Age gap (years) | Pairs | Mean similarity | SD | 5th percentile |
|---|---|---|---|---|
| 0 to 4 | 303 | 0.689 | 0.100 | 0.515 |
| 5 to 9 | 297 | 0.647 | 0.093 | 0.482 |
| 10 to 14 | 214 | 0.622 | 0.096 | 0.469 |
| 15 to 19 | 140 | 0.593 | 0.106 | 0.428 |
| 20 to 24 | 100 | 0.564 | 0.091 | 0.403 |
| 25 to 29 | 50 | 0.517 | 0.091 | 0.392 |
| 30 to 34 | 28 | 0.512 | 0.089 | 0.419 |
| 35 to 39 | 19 | 0.486 | 0.099 | 0.333 |
| 40 to 44 | 12 | 0.424 | 0.129 | 0.227 |
| 45+ | 1 | 0.569 | 0.000 | 0.569 |

## 6. Quality signals (input for the quality gate)

For each usable photo, its mean similarity to the same person's other photos is compared with three signals the enrolment log already records. A positive rho means a higher signal goes with a photo that matches its own person better.

| Signal | Photos | Spearman rho | p | Own similarity, lowest quarter | Own similarity, highest quarter | Quartile cut points |
|---|---|---|---|---|---|---|
| detector score | 337 | -0.046 | 0.4 | 0.640 | 0.623 | 0.79 / 0.84 / 0.86 |
| face size (pixels) | 337 | -0.184 | 0.00069 | 0.645 | 0.602 | 245.05 / 267.16 / 289.35 |
| raw code length | 337 | +0.011 | 0.84 | 0.628 | 0.632 | 21.31 / 22.35 / 23.32 |

## 7. Childhood photos

Sections 3 to 6 use adult photos only, as the brief requires. This section asks a separate question. If the only photo of a person is from their childhood, does the system still know the adult? For each age band, every person with a usable photo in that band is enrolled with it (the youngest one in the band) and probed with their oldest adult photo. Everyone else enrolled in the same band acts as the other people in the gallery. The last row enrols an adult photo, for comparison.

| Age in enrolled photo | Photos listed | No face found | People | Mean gap to the adult photo (years) | Mean own similarity | 5th percentile | Mean other person similarity | 99th percentile other person |
|---|---|---|---|---|---|---|---|---|
| 0 to 5 | 233 | 0 | 57 | 30.9 | 0.150 | 0.003 | 0.016 | 0.161 |
| 6 to 10 | 178 | 0 | 52 | 23.9 | 0.325 | 0.148 | 0.030 | 0.199 |
| 11 to 15 | 164 | 0 | 53 | 19.9 | 0.433 | 0.252 | 0.035 | 0.218 |
| 16 to 17 | 65 | 0 | 46 | 15.7 | 0.540 | 0.374 | 0.032 | 0.231 |
| 18 and over | 362 | 0 | 59 | 17.3 | 0.545 | 0.384 | 0.032 | 0.218 |

| Age in enrolled photo | People | AUC | Rank 1 (95% CI) | TPIR at FPIR 1% (mean ± SD) | TPIR at FPIR 10% (mean ± SD) | Measured FPIR at 1% | Measured FPIR at 10% | Enrolled / set threshold / test |
|---|---|---|---|---|---|---|---|---|
| 0 to 5 | 57 | 0.8933 | 50.9% (38.3% to 63.4%) | 20.9% ± 8.4% | 28.9% ± 8.8% | 7.7% | 16.5% | 34 / 12 / 11 |
| 6 to 10 | 52 | 0.9837 | 90.4% (79.4% to 95.8%) | 74.8% ± 8.9% | 81.8% ± 7.0% | 7.7% | 15.6% | 31 / 11 / 10 |
| 11 to 15 | 53 | 0.9948 | 98.1% (90.1% to 99.7%) | 91.2% ± 5.9% | 95.0% ± 3.8% | 9.7% | 19.9% | 32 / 11 / 10 |
| 16 to 17 | 46 | 1.0000 | 100.0% (92.3% to 100.0%) | 99.1% ± 1.9% | 99.1% ± 1.9% | 12.6% | 12.6% | 28 / 9 / 9 |
| 18 and over | 59 | 0.9999 | 100.0% (93.9% to 100.0%) | 97.6% ± 2.2% | 98.8% ± 1.4% | 7.4% | 16.4% | 35 / 12 / 12 |

How to read this. Own similarity is the score between the enrolled photo and the same person as an adult. The system can only name the adult when that score is clearly above what different people score against each other (the last two columns of the first table). AUC is the chance that a same person score beats a different person score, where 0.5 is guessing and 1 is perfect.

Cautions. Each band has only a few dozen people, so the intervals are wide and the open set figures rest on about a dozen unknowns per split. A 1% FPIR limit allows none of them through, so that column mostly shows how unstable such a small test is. The mean gap differs between rows, so the age of the enrolled photo and the size of the gap cannot be separated here. The rows are not the same people, because not everyone has a photo in every band.

## Caveats to state with these numbers

* This FG-NET copy is a third party download (a Kaggle style archive with `images`, `points` and `Data_files` folders). Its provenance still has to be recorded.
* FG-NET is small (82 people). Most published work on it uses a leave one person out protocol, so these numbers must not be compared digit for digit with published results.
* The photos are scanned personal prints of mixed quality, some in black and white. That makes them closer to the photos a family would enrol than AgeDB is, but nothing here separates the effect of age from the effect of scan quality.
* Relatives, who look more alike than strangers, are not represented among the other people.
* Photos of the same person share pairs, so the pairs are not fully independent and the Wilson intervals are approximate.
* The age labels come from the file names and were not checked.
* No restoration, no quality gate and one reference per person unless section 4 says otherwise. This is the baseline the later conditions are compared with.

## Files

* `identification_by_gap.csv`
* `enrolment_strategies.csv`
* `similarity_by_gap.csv`
* `quality_signals.csv`
* `childhood_photos.csv`
* `identification_gap.png`
* `similarity_by_gap.png`
* `childhood_similarity.png`
