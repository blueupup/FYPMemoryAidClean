# Quality floor for enrolment photos (10 December 2026)

Produced by `quality_floor.py`. The full tables are in `tables.md`, and every number per photo version is in `variants.csv` and `restored.csv`. Every number was measured on this laptop.

## The question

The quality gate restores a photo only when the detector finds no face in it. When the detector does find a face in a damaged photo, the photo was enrolled as it is, however poor it was. This test asks how poor such a photo can be before its code makes a bad template, which quality signal shows it, and whether a poor photo should be restored or refused.

## How it was tested

* **People.** 200 AgeDB people drawn at random (seed 21) from those with at least four usable adult photos. One photo per person was drawn at random as the enrolment photo. The person's other adult photos were the probes, standing in for later visits.
* **Damage.** The enrolment photo was damaged with the Project 3 settings (brief, section 15.3). Blur, noise, low resolution, JPEG compression and fading were each applied at levels 1 to 4, and so was the combined "old photo" chain. A "small" series shrank the whole photo until the face was 64, 48, 32, 24 or 16 pixels across. With the clean photo that gives up to 30 versions per person, 5,970 in all (a small version was skipped when the face was already that small).
* **Scoring.** Every version went through the app's own detector and embedder. When a face was found, its code became the person's template in a gallery of five people (this person and four other sampled people with their clean enrolment codes). The threshold was set the way the app sets it, at the score that 1% of the LFW strangers reach against the gallery (4,160 strangers, after 121 LFW people who are also AgeDB identities were left out). For each version the test records TPIR (the share of the person's probes named correctly), how often the person's probes were named as one of the other four people, and how often the other four people's probes were given this person's name.
* **Restoration.** 120 detected damaged versions, 30 from each of four detector score bands, were restored exactly as the app restores (fade fix plus GFPGAN, and plain GFPGAN when the first gives no face) and scored again in the same gallery.
* **Check.** Every clean photo gave the same code as the benchmark cache (cosine 1.0000), so the test runs through the same pipeline as the benchmark.

## Findings

1. **The detector score shows a poor template, and face size alone does not.** With the clean photo the person was recognised on 97.0% of later visits. Damaged versions with a detector score of 0.85 or more lost 0.2 points on average, but versions below 0.70 lost 16 to 38 points.

| Detector score | Versions | Recognised (TPIR) | Drop from the clean photo (95% CI) | Own visits named as someone else |
|---|---|---|---|---|
| 0.50 to 0.60 | 45 | 72.6% | 25.8 (15.5 to 36.7) | 4.35% |
| 0.60 to 0.65 | 40 | 57.3% | 38.2 (25.6 to 51.4) | 1.29% |
| 0.65 to 0.70 | 93 | 80.3% | 16.2 (10.2 to 22.6) | 0.44% |
| 0.70 to 0.75 | 194 | 82.3% | 7.4 (4.9 to 10.2) | 0.60% |
| 0.75 to 0.80 | 578 | 88.8% | 5.9 (4.7 to 7.3) | 0.33% |
| 0.80 to 0.85 | 2,168 | 95.5% | 2.1 (1.8 to 2.5) | 0.11% |
| 0.85 to 1.00 | 2,426 | 97.4% | 0.2 (0.1 to 0.3) | 0.04% |

   Face size was a weak signal. Faces of 16 to 24 pixels lost 6.1 points on average, and the bands above that did not fall in order (for example 40 to 48 pixels lost more than 24 to 40 pixels).

2. **A poor template also gives wrong names.** Below a detector score of 0.70, the person's own later visits were named as another enrolled person in 1.64% of cases, against 0.12% for the versions kept. This is the false positive the survey worried about most (NFR1), and it happens to the person whose photo was poor. In the other direction, no damaged template took another person's photos in any version (0.0% in every band), so in this setup a poor template harmed its own person and not the others.

3. **Restoring a poor but detectable photo made it worse, at every quality level.** Restoration produced a face in all 120 versions (2 needed plain GFPGAN), but recognition fell in every band, and the codes moved further from the clean photo (mean similarity to the clean code 0.70 before restoration, 0.60 after).

| Detector score of the damaged version | Versions | Recognised as it is | Recognised after restoration | Change (95% CI) |
|---|---|---|---|---|
| 0.50 to 0.60 | 30 | 76.5% | 61.9% | −14.7 (−26.0 to −4.7) |
| 0.60 to 0.70 | 30 | 63.9% | 51.3% | −12.6 (−22.6 to −4.4) |
| 0.70 to 0.80 | 30 | 84.8% | 69.4% | −15.5 (−25.1 to −6.9) |
| 0.80 to 1.00 | 30 | 97.9% | 95.1% | −2.8 (−6.4 to −0.6) |
| All | 120 | 80.8% | 69.4% | −11.4 (−16.1 to −7.0) |

   This repeats the Project 17 result (restoration lowered identity on every photo that was already usable) on 120 damaged AgeDB versions across four quality bands, instead of one person and three real photos.

4. **The floor was set at a detector score of 0.70.** The rule used was to refuse at most 1% of ordinary photos, matching the 1% false positive target used for the threshold. A floor of 0.70 refuses 0.5% of all 16,161 usable AgeDB photos in the benchmark cache, and 3.3% of the damaged versions with a face. The versions it refuses lost 23.8 points of recognition on average, against 1.9 points for the versions it keeps. A floor of 0.75 would refuse 1.4% of ordinary photos, above the rule. Because finding 3 shows that restoration makes these photos worse, a photo below the floor is refused and another photo is requested, not restored.

## Caveats to state with these numbers

* The damage is synthetic, applied to AgeDB photos, so the circularity guard in brief section 5 applies. Real damaged prints have not been tested against the floor.
* The rule for choosing the cutoff (refuse at most 1% of ordinary photos) was settled during this analysis, after the tables were produced, not written down beforehand.
* The bands below 0.70 are small (45, 40 and 93 versions), so their confidence intervals are wide.
* The gallery has five people and AgeDB identities are public figures photographed professionally. The share of ordinary family snapshots that the floor refuses may differ from 0.5%.
* The floor applies only to photos used as they are. Photos with no detectable face that are then restored are not checked against it, because this test did not cover that path. Ten of the 120 restored versions here had detector scores below 0.70.
* The detector score belongs to this detector (SCRFD from `buffalo_l` at 320). Changing the detector or its input size needs the test to be run again.
* Only the default restoration method (fade fix plus GFPGAN) was tested. CodeFormer was not part of this test.
* A face quality model such as CR-FIQA was not used. The floor uses the detector score that the gate already had, which this test shows is informative, but it is not a measure of identity quality as such.
