# Template updating, offline test (2 December 2026)

Produced by `template_update.py` from the face codes cached by `benchmark.py`. No image was read and nothing in the app was changed. Every number was measured on this laptop.

## The question

If the memory aid stored a person's live face code as an extra reference each time it recognised them confidently, would it keep up as people age, and how often would it store a face under the wrong person?

## How it was tested

The open set setup is the same as in the benchmark. In each of 100 random splits, 60% of the people are enrolled with their youngest photo and 40% are unknown visitors. The oldest photo of everyone is held back as the final test. Every photo in between is a visit, and visits happen in rounds (everyone's first visit, then everyone's second, and so on), so strangers get chances to be stored wrongly too. A visit is stored under whoever it matches best when it passes the rule. The decision levels come from the LFW strangers against the starting gallery, as in the app. At the end the threshold is calibrated again for every rule at a fixed FPIR, and TPIR is measured on the oldest photos.

| Rule | When a visit is stored |
|---|---|
| Youngest photo only | Never (the baseline) |
| Update at the threshold | The best score passes the threshold (about 1 in 100 strangers) |
| Update on a Strong match | The best score is higher than any LFW stranger reached, and no second person passes the threshold |
| Strong match, relative confirms | As above, and a relative who is always right rejects every wrong one |
| Every visit added correctly | Every visit of an enrolled person is stored under the right name (an upper bound, like a family adding every photo) |

The AgeDB baseline reproduces the benchmark exactly (81.4% at FPIR 10%, 65.3% at FPIR 1%), which confirms the setup matches.

## Findings

1. **Updating at the threshold is harmful everywhere.** TPIR at FPIR 10% fell from 81.4% to 11.1% on AgeDB. About 40% of stored visits went to the wrong person, mostly strangers (55% for FG-NET from childhood). Once a stranger is stored wrongly, their later visits match that stored code, so the error repeats on every visit.
2. **Updating on a Strong match without a check gave no gain and added risk.** On AgeDB the change was -1.9 points (-8.5 to +9.7), 1.0% of stored visits went to the wrong person, about 7 of 340 enrolled people ended up with a wrong reference per split, and the spread of TPIR at FPIR 1% almost doubled (SD 10.6 to 19.8 points). On FG-NET adults it lost 25.3 points with 10.6% of stored visits wrong.
3. **With a relative confirming, it was safe but still did not help on AgeDB** (-1.0 points, -7.9 to +9.9) or FG-NET adults (+0.9 points, already at the ceiling). From childhood photos it gained 9.2 points, but the interval (-7.9 to +21.1) includes no gain.
4. **Why it did not help.** On 10 AgeDB splits, people the system already named correctly received 12.2 confirmed updates on average. People it named wrongly received 4.0, and 66% of them received none, because their visits rarely reach the Strong level (their youngest photo scored only 0.124 against their oldest on average, against 0.397 for the others). Updating rescued 19% of the people it got wrong but cost 3% of the people it got right, because extra references also attract other people's faces. The two roughly cancel.
5. **Recent references are valuable when they are correct.** Storing every visit correctly lifted TPIR at FPIR 10% by 16.7 points on AgeDB (to 98.1%) and by 69.4 points from childhood photos (to 99.3%). The gain is real, but automatic updating cannot reach it, because it only updates people it already recognises well.

## Conclusion

Automatic template updating should not be added to the memory aid. A recent photo is what helps, and it has to come from a person who knows who is in it, which supports family led enrolment. The cascade in finding 1 is also a direct illustration of the brief's argument that a gallery side error is persistent.

## Limits of this test

* Visits are the dataset's photos ordered by age, not real visits over time, and the share of strangers (40% of people) is an arbitrary choice.
* The relative is assumed to be always right, so the confirmed rule is a best case.
* The decision levels are computed once on the starting gallery. The app recomputes them as the gallery grows, which would raise the Strong level a little, so poisoning may be slightly overestimated here.
* Visits in one round are stored after the round, as if they happened on the same day.
* FG-NET has only 10 to 13 unknowns per split, and its measured FPIR overshot the 10% target (12% to 18%), as in the FG-NET baseline. LFW based levels also transfer poorly to FG-NET's scanned photos.

# Full tables

## agedb

566 people with three or more usable photos (16160 photos). Mean gap from the enrolled (youngest) photo to the test (oldest) photo 47.6 years. 100 splits of 340 enrolled people, 113 unknowns setting the threshold and 113 measuring the false positive rate. Decision levels from 4160 LFW strangers (121 LFW people left out because they are also AgeDB identities).

| Rule | TPIR at FPIR 1% | TPIR at FPIR 10% | Gain at 10% over youngest only (2.5th to 97.5th percentile) | Measured FPIR at 10% | Rank 1 | Years from probe to newest reference |
|---|---|---|---|---|---|---|
| youngest photo only | 65.3% ± 10.6% | 81.4% ± 1.6% | baseline | 10.2% | 86.6% | 47.5 |
| update at the threshold | 1.9% ± 1.5% | 11.1% ± 3.6% | -70.3 points (-77.4 to -61.5) | 10.0% | 92.7% | 5.0 |
| update on a Strong match | 65.7% ± 19.8% | 79.5% ± 5.5% | -1.9 points (-8.5 to +9.7) | 9.8% | 86.3% | 20.7 |
| update on a Strong match, relative confirms | 73.4% ± 9.6% | 80.4% ± 4.7% | -1.0 points (-7.9 to +9.9) | 9.7% | 86.3% | 20.7 |
| every visit added correctly (upper bound) | 96.4% ± 3.6% | 98.1% ± 0.4% | +16.7 points (+14.0 to +20.2) | 10.4% | 98.5% | 2.4 |

| Rule | Visits per split (strangers) | Added per split | Added to the wrong person | Of those, strangers | Refused by the relative | Enrolled people with a wrong reference | Levels used (threshold / Strong) |
|---|---|---|---|---|---|---|---|
| update at the threshold | 15254 (6224) | 14106.5 | 5659.39 (40.1% of added) | 5199.48 | 0.00 | 159.88 of 340 | 0.272 / 0.548 |
| update on a Strong match | 15254 (6224) | 3873.7 | 39.16 (1.0% of added) | 33.59 | 0.00 | 6.91 of 340 | 0.272 / 0.548 |
| update on a Strong match, relative confirms | 15254 (6224) | 3842.7 | 0.00 (0.0% of added) | 0.00 | 15.80 | 0.00 of 340 | 0.272 / 0.548 |
| every visit added correctly (upper bound) | 15254 (6224) | 9029.8 | 0.00 (0.0% of added) | 0.00 | 0.00 | 0.00 of 340 |  |

Run time 19.5 min.

## fgnet_child

64 people with three or more usable photos (773 photos). Mean gap from the enrolled (youngest) photo to the test (oldest) photo 31.7 years. 100 splits of 38 enrolled people, 13 unknowns setting the threshold and 13 measuring the false positive rate. Decision levels from 4281 LFW strangers.

| Rule | TPIR at FPIR 1% | TPIR at FPIR 10% | Gain at 10% over youngest only (2.5th to 97.5th percentile) | Measured FPIR at 10% | Rank 1 | Years from probe to newest reference |
|---|---|---|---|---|---|---|
| youngest photo only | 24.6% ± 7.4% | 29.9% ± 6.9% | baseline | 14.3% | 59.2% | 31.8 |
| update at the threshold | 4.1% ± 4.8% | 8.4% ± 8.4% | -21.5 points (-40.9 to +1.4) | 12.5% | 77.6% | 10.1 |
| update on a Strong match | 13.1% ± 11.8% | 23.3% ± 13.3% | -6.5 points (-34.2 to +21.1) | 13.8% | 44.5% | 21.9 |
| update on a Strong match, relative confirms | 38.2% ± 5.2% | 39.1% ± 5.1% | +9.2 points (-7.9 to +21.1) | 11.7% | 46.8% | 21.7 |
| every visit added correctly (upper bound) | 91.9% ± 17.4% | 99.3% ± 1.2% | +69.4 points (+55.3 to +80.3) | 13.1% | 99.3% | 3.2 |

| Rule | Visits per split (strangers) | Added per split | Added to the wrong person | Of those, strangers | Refused by the relative | Enrolled people with a wrong reference | Levels used (threshold / Strong) |
|---|---|---|---|---|---|---|---|
| update at the threshold | 671 (287) | 665.5 | 366.00 (55.0% of added) | 283.63 | 0.00 | 23.02 of 38 | 0.201 / 0.285 |
| update on a Strong match | 671 (287) | 114.5 | 31.60 (27.6% of added) | 21.10 | 0.00 | 5.25 of 38 | 0.201 / 0.285 |
| update on a Strong match, relative confirms | 671 (287) | 87.4 | 0.00 (0.0% of added) | 0.00 | 14.10 | 0.00 of 38 | 0.201 / 0.285 |
| every visit added correctly (upper bound) | 671 (287) | 383.6 | 0.00 (0.0% of added) | 0.00 | 0.00 | 0.00 of 38 |  |

Run time 0.3 min.

## fgnet

49 people with three or more usable photos (337 photos). Mean gap from the enrolled (youngest) photo to the test (oldest) photo 20.4 years. 100 splits of 29 enrolled people, 10 unknowns setting the threshold and 10 measuring the false positive rate. Decision levels from 4281 LFW strangers.

| Rule | TPIR at FPIR 1% | TPIR at FPIR 10% | Gain at 10% over youngest only (2.5th to 97.5th percentile) | Measured FPIR at 10% | Rank 1 | Years from probe to newest reference |
|---|---|---|---|---|---|---|
| youngest photo only | 97.9% ± 2.2% | 99.1% ± 1.5% | baseline | 16.3% | 100.0% | 20.7 |
| update at the threshold | 10.2% ± 9.8% | 20.3% ± 13.7% | -78.8 points (-96.6 to -49.9) | 17.6% | 100.0% | 3.6 |
| update on a Strong match | 50.5% ± 42.5% | 73.8% ± 35.6% | -25.3 points (-96.6 to +3.4) | 16.9% | 100.0% | 9.2 |
| update on a Strong match, relative confirms | 99.9% ± 0.6% | 100.0% ± 0.0% | +0.9 points (+0.0 to +3.4) | 17.5% | 100.0% | 8.9 |
| every visit added correctly (upper bound) | 100.0% ± 0.0% | 100.0% ± 0.0% | +0.9 points (+0.0 to +3.4) | 17.6% | 100.0% | 3.5 |

| Rule | Visits per split (strangers) | Added per split | Added to the wrong person | Of those, strangers | Refused by the relative | Enrolled people with a wrong reference | Levels used (threshold / Strong) |
|---|---|---|---|---|---|---|---|
| update at the threshold | 259 (117) | 236.0 | 94.27 (39.9% of added) | 94.27 | 0.00 | 11.26 of 29 | 0.209 / 0.307 |
| update on a Strong match | 259 (117) | 78.9 | 8.40 (10.6% of added) | 8.40 | 0.00 | 2.35 of 29 | 0.209 / 0.307 |
| update on a Strong match, relative confirms | 259 (117) | 72.2 | 0.00 (0.0% of added) | 0.00 | 4.15 | 0.00 of 29 | 0.209 / 0.307 |
| every visit added correctly (upper bound) | 259 (117) | 142.2 | 0.00 (0.0% of added) | 0.00 | 0.00 | 0.00 of 29 |  |

Run time 0.1 min.
