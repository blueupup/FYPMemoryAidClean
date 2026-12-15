# Unit test results (2026-12-11 15:56)

33 of 33 passed.

## enrolment.py

| TC | Input | Expected | Actual | Status |
|---|---|---|---|---|
| TC1 | Photo: A text file named notes.jpg; Name / option: Lee | This file could not be opened as a picture. | This file could not be opened as a picture. | Passed |
| TC2 | Photo: clean.png (clear photo of Lee); Name / option: Lee | Added. The photo was clear enough to use as it is. | Added. The photo was clear enough to use as it is. | Passed |
| TC3 | Photo: A photo of two people; Name / option: Person A | Not added. This photo shows more than one person. Please crop it to one person. | Not added. This photo shows more than one person. Please crop it to one person. | Passed |
| TC4 | Photo: The same photo of two people; Name / option: Person A, with --largest (command line only) | Added. The photo was clear enough to use as it is. | Added. The photo was clear enough to use as it is. | Passed |
| TC5 | Photo: A very noisy photo in which a face is still found (detector score 0.61); Name / option: Person B | Not added. The face in this photo is too small or too unclear to recognise safely. Please try a sharper photo, or take one with the camera if the person is here. | Not added. The face in this photo is too small or too unclear to recognise safely. Please try a sharper photo, or take one with the camera if the person is here. | Passed |
| TC6 | Photo: damaged_L1.png (another photo of Lee); Name / option: Tan (a different name) | Not added. This looks like Lee, who is already added. | Not added. This looks like Lee, who is already added. | Passed |
| TC7 | Photo: damaged_L1.png; Name / option: Tan, after answering Yes to "Is it really a different person?" | Added. The photo was clear enough to use as it is. Please check: it looks a little like Lee. | Added. The photo was clear enough to use as it is. Please check: it looks a little like Lee. | Passed |
| TC8 | Photo: damaged_L3.png (old photo damage level 3, no face found); Name / option: Lee | Added. The photo was repaired first. | Added. The photo was repaired first. [fade fix + GFPGAN, 52 s] | Passed |
| TC9 | Photo: damaged_L4.png (old photo damage level 4); Name / option: Lee | Not added. No face could be found, even after repairing the photo. Please try another photo. | Not added. No face could be found, even after repairing the photo. Please try another photo. | Passed |
| TC10 | Photo: damaged_L3.png; Name / option: Lee, with --policy never (command line only) | REJECTED: no face found, and restoration is switched off | REJECTED: no face found, and restoration is switched off | Passed |
| TC11 | Photo: Look inside the data folder after TC1 to TC10 | No photograph in the data folder | No photograph in the data folder | Passed |

## matcher.py

| TC | Input | Expected | Actual | Status |
|---|---|---|---|---|
| TC1 | Gallery: Nobody enrolled; Probe and threshold: Any face, threshold 0.30 | Not sure (no name) | Not sure (no name) | Passed |
| TC2 | Gallery: A, one code; Probe and threshold: The same code as A, threshold 0.30 | Named A, score 1.00 | Named A, score 1.00 | Passed |
| TC3 | Gallery: A, one code; Probe and threshold: A face unlike A (score 0), threshold 0.30 | Not sure (no name), best guess A, score 0.00 | Not sure (no name), best guess A, score 0.00 | Passed |
| TC4 | Gallery: A, one code; Probe and threshold: Score exactly 0.50, threshold 0.50 | Named A (a score equal to the threshold is accepted) | Named A (a score equal to the threshold is accepted) | Passed |
| TC5 | Gallery: A, two codes from different ages; Probe and threshold: The same as A's first code, max rule then mean rule | Max rule score 1.00, mean rule score 0.71 | Max rule score 1.00, mean rule score 0.71 | Passed |
| TC6 | Gallery: A and B; Probe and threshold: Scores 0.60 for A and 0.50 for B, threshold 0.30 | Named A, runner up B (0.50) | Named A, runner up B (0.50) | Passed |

## calibrate.py

| TC | Input | Expected | Actual | Status |
|---|---|---|---|---|
| TC1 | Input: 100 stranger scores (0.01 to 1.00); Target: At most 1% of strangers named | Threshold 0.991, 1 of 100 strangers at or above it | Threshold 0.991, 1 of 100 strangers at or above it | Passed |
| TC2 | Input: A gallery with nobody enrolled; Target: 1% | Error: nobody is enrolled yet, so there is nothing to calibrate against | Error: nobody is enrolled yet, so there is nothing to calibrate against | Passed |
| TC3 | Input: A gallery of Lee (two photos) and Person C (one photo); Target: 1% | Threshold saved, set on 2140 strangers and checked on 2141 others, calibration up to date | Threshold saved, set on 2140 strangers and checked on 2141 others, calibration up to date (threshold 0.163, 0.89% of the checking strangers named) | Passed |

## live.py

| TC | Input | Expected | Actual | Status |
|---|---|---|---|---|
| TC1 | Camera picture: Nobody in view (a black picture); Gallery: Lee and Person C | I cannot see a face | I cannot see a face | Passed |
| TC2 | Camera picture: Two people in view; Gallery: Lee and Person C | One person at a time, please | One person at a time, please | Passed |
| TC3 | Camera picture: Lee (a photo not used for enrolment); Gallery: Lee and Person C | This is Lee, your grandson. He is studying at APU. | This is Lee, your grandson. He is studying at APU. | Passed |
| TC4 | Camera picture: A stranger who is not enrolled; Gallery: Lee and Person C | I am not sure who this is | I am not sure who this is | Passed |
| TC5 | Camera picture: (sentence only) name Mei, relationship and reminder given; Gallery: your granddaughter, She visits on Sundays. | This is Mei, your granddaughter. She visits on Sundays. | This is Mei, your granddaughter. She visits on Sundays. | Passed |
| TC6 | Camera picture: (sentence only) name Mei, no details; Gallery: none | This is Mei | This is Mei | Passed |
| TC7 | Camera picture: An answer where the runner up also passes the threshold; Gallery: Lee and Person C | Borderline match, It also looks like Person C. | Borderline match, It also looks like Person C. | Passed |
| TC8 | Camera picture: Read the recognition log after TC3 | One line with time, outcome, scores and response time, and no name | One line with time, outcome, scores and response time, and no name | Passed |

## store.py

| TC | Input | Expected | Actual | Status |
|---|---|---|---|---|
| TC1 | Action: Look up "lee" in small letters; Gallery: Lee | Lee | Lee | Passed |
| TC2 | Action: Add a second photo under "LEE"; Gallery: Lee | 1 person (Lee) with 2 photos | 1 person (Lee) with 2 photos | Passed |
| TC3 | Action: Save details for "Ali", who is not enrolled; Gallery: Lee | Refused (False) | Refused (False) | Passed |
| TC4 | Action: Remove Lee, then open the gallery again; Gallery: Lee, 2 photos, with details | 2 photos removed, nobody left, no details left, no problems found | 2 photos removed, nobody left, no details left, no problems found | Passed |
| TC5 | Action: Remove "Ali", who is not enrolled; Gallery: Empty | 0 photos removed | 0 photos removed | Passed |
