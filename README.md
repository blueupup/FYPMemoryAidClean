# Memory aid live build

The working system for the FYP (handoff brief sections 3 and 6). It enrols people from photographs, including old and damaged ones, stores only a mathematical code for each photo, and names the person in front of the webcam on request. When it is not confident it says "Not sure".

This folder runs by itself. Since 16 November 2026 it holds its own copies of everything it used to borrow from the practice ladder in `Simple FYP Progression`, so that folder is no longer needed to run the build. The ladder was copied from, not changed.

| Folder | What it holds | Size |
|---|---|---|
| `.venv` | The recognition environment (InsightFace, ONNX Runtime, OpenCV) | 441 MB |
| `.venv-restore` | The restoration environment (PyTorch, GFPGAN) | 1,005 MB |
| `tools` | `restore_tool.py` and the GFPGAN weights | 519 MB |
| `models/buffalo_l` | The two recognition model files this build uses (`det_10g.onnx`, `w600k_r50.onnx`) | 182 MB |
| `calibration` | The LFW stranger codes used to set the threshold | 16 MB |

Three things still sit outside the folder.

* **Python 3.12 itself.** Both environments are tied to the Python installed on this laptop (`pyvenv.cfg` in each names it). On another computer, install Python 3.12 and run `setup.bat` (below). Copying the two `.venv` folders to another computer is not reliable.
* **The benchmark datasets.** `benchmark.py` reads AgeDB and FG-NET from the folders named at its top. The app does not need them.
* **`pip.exe` inside the copied environments** still points at the old location. Use `.venv\Scripts\python.exe -m pip` instead.

## Setting up on a new computer

The two environments and the model files are not part of the code, so a fresh copy of this folder has to build them once.

1. Install **Python 3.12 (64-bit)** from python.org.
2. Put this folder somewhere with a short path, for example `C:\MemoryAid`. PyTorch has very long file names, and Windows refuses paths over 260 characters.
3. Double click **`setup.bat`**. It needs an internet connection, downloads about 1.5 GB and takes 10 to 20 minutes.
4. When it says "Setup finished", double click `Memory Aid.bat`. Nobody is added yet: add people through Family, then press "Adjust now".

What `setup.bat` does, in order:

| Step | What happens |
|---|---|
| 1 | Finds Python 3.12 and checks that it is 64-bit |
| 2 | Builds `.venv` from `requirements-recognition.txt` and `requirements-evaluation.txt` |
| 3 | Builds `.venv-restore` and installs the CPU version of PyTorch from PyTorch's own site (the `+cpu` builds are not on PyPI) |
| 4 | Installs GFPGAN and the rest of `tools/requirements-restore.txt`, then re-applies two one-line fixes to installed libraries (`tools/setup_helper.py patch`): `basicsr` imports a torchvision module removed in torchvision 0.17, and `facexlib` can return a broken picture without a clip |
| 5 | Downloads the two recognition models (from InsightFace's `buffalo_l` pack) and the three GFPGAN files from their official GitHub releases (`tools/setup_helper.py download`). Each file is checked against the SHA-256 fingerprint of the file this build was tested with, so a changed download is refused |
| 6 | Checks the repair libraries load and runs `app.py check` |

Running it again is safe: finished steps are checked and skipped. The model files are downloaded rather than included because of their size and because InsightFace's pretrained models are released for non-commercial research use.

## How to run it

The easy way is to double click `Memory Aid.bat`, which opens the window described in the next section.

For the command line, open a terminal in this folder. Every command goes through `memoryaid.bat`, which starts `app.py` with the recognition environment.

| Command | What it does |
|---|---|
| `memoryaid ui` | Opens the window (the same as `Memory Aid.bat`, but the terminal stays open for messages) |
| `memoryaid ui --screen` | Opens straight in video call mode (the same as `Memory Aid (video call).bat`) |
| `memoryaid check` | Checks the gallery, the restoration environment and the calibration pool |
| `memoryaid enrol "Name" photo1.jpg photo2.jpg` | Enrols a person from one or more photos |
| `memoryaid list` | Shows who is enrolled and how each photo was handled |
| `memoryaid calibrate` | Sets the threshold for the current gallery at a fixed false positive rate |
| `memoryaid live` | Opens the webcam. SPACE asks who this is, V switches the voice, Q quits |
| `memoryaid identify photo.jpg` | Runs the live path on a photo file (no webcam needed) |
| `memoryaid info "Name" --relationship "your granddaughter" --about "She visits on Sundays"` | Shows or changes a person's details |
| `memoryaid remove "Name"` | Removes a person and their details completely |
| `memoryaid threshold 0.3` | Sets the threshold by hand (marks it as not calibrated) |

Useful options for `enrol` are `--age 30` (rough age in the photo, for age spread enrolment), `--note "wedding 1975"`, `--largest` (take the biggest face when a photo shows several people) and `--policy never` or `--policy always` (for experiments). Put `--data FOLDER` before the command to work on a separate gallery.

A normal first session looks like this.

```
memoryaid enrol "Grandma Mei" old_print.jpg --age 30 --note "wedding"
memoryaid enrol "Grandma Mei" recent.jpg --age 71
memoryaid calibrate
memoryaid live
```

## The window

There are two screens because there are two different users.

**The main screen** is for the person using the memory aid. It shows the camera, one large button ("Who is this?", or the space bar) and one large answer. A recognised person is shown and spoken as the name, then who they are, then the reminder, for example "This is Mei, your granddaughter. She visits on Sundays." When the system is not confident it says "I am not sure who this is. It is fine to ask them their name." in a calm colour. The answer clears after 20 seconds so an old answer is never left next to a new visitor. No scores or settings are shown.

Under each name is a confidence level, **Strong match**, **Good match** or **Borderline match**. It is not an accuracy or a probability. It compares the score with the scores of the 4,281 LFW strangers against the people currently enrolled.

| Level | When it is shown |
|---|---|
| Strong match | The score is higher than any stranger reached |
| Good match | Fewer than 1 in 1,000 strangers reach the score |
| Borderline match | The name passed the threshold (about 1 in 100 strangers) but not the 1 in 1,000 level. The note says "Close to the limit. Please check." |
| Borderline match | A second enrolled person also passes the threshold, whatever the score. The note says "It also looks like" the other person |

The levels are worked out again whenever the gallery changes. A stranger scoring 0.9 or more is left out of the strong level, because that can only be a copy of an enrolled picture (it happens when an LFW photo is enrolled for testing). The level also appears in the video call panel and in the output of `identify`. It is not spoken.

**The Family screen** is behind the small Family button, for the relative who sets the system up.

* **Add a person** takes a name, who they are to the user, an optional reminder, and up to six photos. Each photo gets a plain result, such as "Added. The photo was clear enough to use as it is", "Added. The photo was repaired first" or "Not added. No face could be found, even after repairing the photo".
* **Take a photo with the camera** adds a photo taken on the spot, which is the easy way to give someone a recent photo beside an old one. The camera window checks the photo before it can be used. It must show exactly one face, at least 80 pixels across, or it asks the person to try again. The photo stays in memory only. It is never written to disk, only its code is kept, and the enrolment log records it as "camera photo 1" with no file name. It then goes through the same quality gate and safety checks as a photo file.
* A photo that looks like someone who is already added is refused, and the relative is asked whether it really is a different person. Answering yes adds it anyway (the `--force` path).
* **Add more photos**, **Change details** and **Remove** act on the selected person. Remove asks first.
* The threshold is recalibrated automatically after every change made here, so `calibrate` never has to be typed.
* **Show technical details** adds the scores, threshold and timing under each answer, the calibration record on the Family screen, and a "Try with a photo file" button on the main screen. It is meant for demonstrations and report screenshots.

The window calls the same functions as the command line, so it changes nothing about how recognition or enrolment decide.

The look was redesigned on 16 November 2026 (rounded cards and buttons, switches in place of tick boxes, a circle with the person's initials beside each name, one person per row on the Family screen). It is drawn with Pillow, which the recognition environment already has, so no library was added. Only the appearance changed. The same scripted test was run again afterwards and gave the same results.

## Video call mode (optional)

An extra way to use the same gallery. It names the people it knows who are visible on the screen, for example in a Zoom, Google Meet or Teams call. Open it with the **Video call mode** button on the main screen, with `Memory Aid (video call).bat`, or with `memoryaid ui --screen`.

It is not a browser extension. It takes a picture of the main screen, finds the faces and matches them against the gallery, so it works with any program that shows faces.

* The main window hides and lets go of the webcam, so the call can use it. A small panel stays on top of the call.
* **Who is on screen?** checks once. **Keep checking** repeats it every 5 seconds.
* Each recognised person is listed with who they are and where they are on the screen, and a name tag is drawn under their face. The tags can be switched off.
* Faces it does not know are counted as "not recognised" and are never given a name.
* The panel and the tags are kept out of screen captures and screen sharing, so the other people in a shared screen do not see them (Windows 10 version 2004 or newer).

It is stricter than the camera window in three ways, because several faces in one picture mean several chances of a wrong name. Only the six largest faces are looked at. A face smaller than 48 pixels is never named. One person can be named only once per picture, so if two faces match the same person the weaker one becomes "not recognised".

**This mode is an extra, not the system the report evaluates.** Read these limits before quoting anything about it.

* No benchmark figure describes it. AgeDB and the calibration measure one clear face per request. Call video is small, compressed and often badly lit.
* The threshold is calibrated per face. With five strangers on the screen, the chance that at least one is wrongly named is roughly five times the calibrated rate.
* It runs face recognition on other people in a call. Only enrolled people can be named and nothing from the screen is saved, but the people in the call should be told, and the ethics section of the report has to cover it.
* Most call programs already show a name on each tile. What this adds is the relationship and the reminder, and recognition when the label is missing or unhelpful.
* Only the main screen is read. A call on a second monitor is not seen.

Tested once on 16 November 2026, on a mock call (a dark window with six face tiles), not on a real call. Two enrolled people were named (0.80 and 0.82), a second tile of the same person was correctly left unnamed, three strangers were "not recognised" (best scores 0.05 to 0.07), a 36 pixel face was "too small", and one check of the 1920 by 1080 screen took 1.4 to 1.6 seconds. With the tags hidden from capture, a capture taken while they were showing contained none of them. "Keep checking" and a real Zoom, Meet or Teams call have not been tested.

## What is inside

| File | Role | Brief |
|---|---|---|
| `memory_aid/config.py` | Every setting in one place | Section 15.2 |
| `memory_aid/pipeline.py` | Detect (SCRFD at 320), align (`norm_crop`), embed (frozen ArcFace), unit length | Sections 3 and 4 |
| `memory_aid/enrolment.py` | Enrolment path with the quality gate, safety checks and the enrolment log | Section 3, FR1 to FR3 |
| `memory_aid/restore.py` | Calls the restoration helper in `.venv-restore` as a separate process | Component 1, FR2 |
| `memory_aid/store.py` | Template store, codes only | FR5, FR6, FR9 |
| `memory_aid/matcher.py` | Open set identification with the max and mean rules | FR3, FR4 |
| `memory_aid/calibrate.py` | Threshold at a fixed FPIR, checked on held out strangers | Section 6 |
| `memory_aid/live.py` | Webcam recognition on request, optional voice, latency log | FR7, NFR5 |
| `memory_aid/ui.py` | The window, main screen and Family screen | FR8, NFR3 |
| `memory_aid/screen.py` | Video call mode: the small panel and the name tags on the screen | Optional extra |
| `app.py` | Command line | |
| `benchmark.py` | AgeDB (and FG-NET) runs through this exact pipeline. Results are in `results/` | Section 6 |
| `unit_tests.py` | The 33 unit test cases of the test plan (report section 5.2.1), run on throwaway galleries. Results in `results/unit_tests` | |
| `template_update.py` | Offline test of automatic template updating (not added to the app). Results in `results/template_update` | |
| `quality_floor.py` | Offline test that set the quality floor. Results in `results/quality_floor`. Needs `benchmark.py` and `template_update.py`, and the app does not need it | Section 3, quality gate |

The `data` folder is created on first use. It holds `gallery.npz` (the codes), `gallery_meta.json` (who each code belongs to, how it was enrolled, and the personal details typed in for each person), `settings.json` (threshold, rule, calibration record), `enrolment_log.csv` and `recognition_log.csv`. No photograph is ever written there. Treat the folder as sensitive biometric and personal data and do not attach it to the report. The personal details are never written to `recognition_log.csv`, which does not record names either.

## How the quality gate decides

1. The photo is given to the normal detector.
2. If a face is found but its detector score is below the quality floor (0.70, `FLOOR_DET_SCORE`), the photo is refused and a sharper photo is requested. It is not restored, because restoring such photos made them worse (see below).
3. If a face is found above the floor, the photo is enrolled untouched. Project 17 showed that every restoration lowered identity similarity on photos that were already usable, and the quality floor test repeated this on 120 damaged AgeDB photos.
4. If no face is found the photo is restored (fade correction plus GFPGAN by default, with plain GFPGAN as the second choice) and the normal detector checks the result.
5. If there is still no face the photo is rejected and another photo is requested.

The floor comes from an offline test (`quality_floor.py`, results in `results/quality_floor/report.md`, 10 December 2026). One photo each of 200 AgeDB people was damaged in 29 ways with the Project 3 settings and scored as a template in a five person gallery. Below a detector score of 0.70, a damaged photo lost 23.8 points of recognition on average (1.9 points above it), and its person's later visits were named as someone else 1.64% of the time (0.12% above it). Restoring photos below 0.70 lowered recognition further, by 12.6 to 14.7 points. The floor refuses 0.5% of ordinary AgeDB photos. Face size alone was a weak signal, so there is no size floor (`FLOOR_FACE_PX` is off). The floor applies to the gated policy only, so `--policy never` and `--policy always` behave as before, and it does not check photos that were restored.

Three safety checks follow, because a wrong template stays wrong for every future match.

* A photo that shows several faces is refused unless `--largest` is given.
* A face that matches a different enrolled person above the threshold is refused unless `--force` is given.
* Low similarity to the same person's earlier photos, similarity above 0.30 to another person, and strong restoration drift are reported as warnings and written to the log.

Restoration takes roughly a minute per photo on the laptop CPU. The photo and its restored versions exist only in a temporary folder while the helper runs, and that folder is deleted afterwards.

## Test results from the first run (15 November 2026)

Run on a throwaway gallery with files from the practice ladder. These are functional checks on very small data, not benchmark results.

| Test | Result |
|---|---|
| Enrol `clean.png` and `damaged_L1.png` (gated) | Both left untouched |
| Enrol `damaged_L3.png` (gated) | No face for SCRFD, restored with fade fix plus GFPGAN, enrolled (59 s including model load) |
| Enrol `damaged_L4.png` (gated) | Rejected, no usable face even after restoration |
| Enrol the same real photo under a second name | Refused (matches the first name at 1.00) |
| Enrol a photo with six faces | Refused, asks for a crop or `--largest` |
| Calibrate, gallery of one person with two references | Threshold 0.134 at a target FPIR of 1%. Measured on 2,141 held out strangers, 11 named wrongly, 0.51% (95% CI 0.29% to 0.92%) |
| Calibrate, gallery of two people with four references | Threshold 0.165. Measured 12 of 2,141, 0.56% (95% CI 0.32% to 0.98%) |
| Identify a held out photo of Lee | Lee, 0.771 to 0.797, 600 to 795 ms |
| Identify two strangers who are not enrolled | Not sure (best scores 0.028 and 0.081) |
| Identify after removing Lee | Not sure |

The webcam window (`memoryaid live`) and the voice were not run in this test, because they need someone at the camera.

## Test results for the window (16 November 2026)

Run by a script that drove the real window on a throwaway gallery, with files from the practice ladder and the voice replaced by a recorder. Functional checks only.

| Test | Result |
|---|---|
| Main screen with nobody enrolled | Button disabled, "Nobody has been added yet" |
| Add a person with no name, then with a wrong age | Both stopped with a plain message |
| Add Lee with a clear photo and `damaged_L3.png` | Clear photo used as it is. Level 3 repaired then added, with a "please check" note. Threshold recalibrated to 0.153 automatically |
| Add `damaged_L4.png` | Not added, another photo requested |
| Add the same face under a second name, answer "No" | Not added, nobody new created |
| Add more photos to Lee | Added, list shows 3 photos |
| Recognise a held out photo of Lee | "Lee, your grandson, He is studying at APU." Spoken sentence matched. Score 0.728 |
| Recognise a stranger (LFW photo) | "I am not sure who this is" (best score 0.065) |
| Recognise a picture with no face | "I cannot see a face" |
| Ask with the camera off | "The camera is not working" |
| Change details, then remove Lee | Details updated. After removal no codes and no details were left, health check clean |

In the second run the camera was switched on part way through and one request on a live frame was answered "Lee" at 0.802. That is a single unplanned request, not a test of the camera path. The camera preview, the voice through the speakers and the file choosers have not been tested properly by a person.

The camera photo option was tested on 19 November 2026 with a stand in camera that played back saved photos, so the real webcam was not used. A picture with no face, one with two faces and one with a face too small were each refused with the right message. A good photo showed its face box, was added to the list, and was enrolled "as is" next to a photo file. The same face taken again under a second name was refused. Removing a photo from the list worked. No new file appeared on disk apart from the five usual files in the data folder. The real webcam has not been tried with this option.

The confidence levels were tested on 24 November 2026 on a throwaway gallery of five people (two of Lee's photos, an LFW photo, and two FG-NET childhood photos). With the threshold at 0.175, the levels were 0.218 (good) and 0.251 (strong). A held out photo of Lee (0.728) and an FG-NET adult tested against their age 7 photo (0.447) were Strong. An FG-NET adult tested against their baby photo (0.186) was Borderline with "Close to the limit". With a second name enrolled from another photo of Lee, the answer became Borderline with "It also looks like Lee". A stranger got "not sure" with no level. Each boundary was also checked directly. These are functional checks, not a measure of how well the levels predict a correct name.

The quality floor was tested on 10 December 2026 on a throwaway gallery. `clean.png`, `damaged_L1.png` and `damaged_L2.png` (detector 0.81, 0.80 and 0.75) were enrolled untouched. A damaged AgeDB photo with detector score 0.61 was refused with the poor quality message, and one at 0.74 was enrolled. The same 0.61 photo was enrolled with `--policy never`, which confirms that the floor only changes the gated policy. The window shows the refusal as "Not added. The face in this photo is too small or too unclear to recognise safely." The restoration path was not run again, because its code did not change.

## Not built yet

* **A face image quality model.** The brief names CR-FIQA or the MagFace magnitude. The gate uses detection as its test of "usable", with the detector score as a quality floor (0.70, set by `quality_floor.py`). The face size and the raw code length are logged as well. A dedicated quality model is still not used, the floor was set on synthetic damage only, and photos that needed restoring are not checked against it.
* **The rest of the benchmark.** The AgeDB baseline is done (`results/agedb_baseline`). The FG-NET baseline is done too (`results/fgnet_baseline`, 17 November 2026), with a section on childhood photos. An offline test of automatic template updating (`template_update.py`, results in `results/template_update`, 2 December 2026) found it unsafe or unhelpful, so it was not added to the app. No restoration condition has been run. Neither dataset can test the gated policy as it stands, because the detector found a face in every FG-NET photo and in all but 10 AgeDB photos, so that experiment needs damaged enrolment photos. The quality floor test (`results/quality_floor`) damages AgeDB enrolment photos synthetically and covers the detected but poor case, but the full restoration condition is still to run.
* **Peak memory measurement** and the controlled latency protocol from section 15.1. The live app already prints the median and 95th percentile after the first request.
* **An evaluation of the window with real users.** The window exists, but nothing here shows that an older person or a relative can use it (NFR3). The personal details are stored as plain text next to the codes, with no password on the Family screen.

## Caveats to keep next to any number from this build

* The calibration strangers are unrelated public figures from LFW (4,281 people, one photo each). Relatives of an enrolled person look more alike, so the real false positive rate in a family setting will be higher.
* With one or two people enrolled, a 1% FPIR gives a low threshold (0.13 to 0.17). It rises as the gallery grows, so calibrate again after every change. `list` and `live` say when the calibration is out of date.
* The default threshold before calibration is 0.4, which is strict. A restored level 3 template scored about 0.3 against live photos in Project 17, so it would answer "Not sure" until the gallery is calibrated.
* The fade correction has only been shown to help on synthetic fading.
* The default restoration method (fade fix plus GFPGAN) is not settled. In `p17_results.csv` it led on the synthetic levels, but on the three real black and white photos CodeFormer at w 1 stayed closer to the person every time (0.594, 0.590 and 0.527 against 0.571, 0.577 and 0.464). At level 3 the fade fixed template also had the closest stranger of the three high fidelity options (0.255 against 0.176 for plain GFPGAN and 0.224 for CodeFormer at w 1). One person and three photos, so this is a question for the restoration experiment. CodeFormer was removed from this build on 15 December 2026 to save space (0.56 GB). It was only reachable from the command line, and the comparison above was run before it was removed.
* When the normal detector finds no face, the restorer works on the face nearest the centre of the photo. In an old group photo that may not be the intended person, and the several faces check cannot catch it because the other faces stay undetected. Crop a damaged group photo to the right person before enrolling it.
