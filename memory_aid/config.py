import os

BUILD_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # the "Live Build" folder

# ---------- recognition (frozen, nothing is trained) ----------
MODEL_PACK = "buffalo_l"          # SCRFD detector (det_10g) + ArcFace ResNet50 (w600k_r50)
MODEL_ROOT = BUILD_DIR            # InsightFace reads MODEL_ROOT\models\buffalo_l (the two model files this build uses)
DET_SIZE = (320, 320)             # Project 7: 640 missed tightly cropped faces, 320 did not
EMBEDDING_SIZE = 512

# ---------- matching ----------
DEFAULT_THRESHOLD = 0.4           # conservative start (Project 10). Replace it with "calibrate" once people are enrolled
DEFAULT_RULE = "max"              # how a person's references are combined: "max" or "mean"
DEFAULT_FPIR = 0.01               # calibration target: at most 1% of unknown people may be given a name
CONFIDENCE_GOOD_FPIR = 0.001      # "Good match" = a score that fewer than 1 in 1,000 strangers reach against this gallery.
                                  # "Strong match" = above every stranger's score. Both measured on the calibration strangers
CONFIDENCE_SAME_PICTURE = 0.9     # a stranger scoring this high is the very same picture (an enrolled LFW photo), not a
                                  # different person, so it is left out of the "strong" level. Different people never get near it

# ---------- enrolment and the quality gate ----------
DEFAULT_POLICY = "gated"          # "gated" (restore only unusable photos), "never" or "always"
DEFAULT_METHOD = "gfpgan_fadefix" # "gfpgan_fadefix" or "gfpgan" (CodeFormer, compared in Project 17, was removed to save space)
MIN_DET_SCORE = 0.5               # SCRFD's own confidence threshold in InsightFace
DUPLICATE_WARNING = 0.30          # warn when a new reference looks this similar to a DIFFERENT enrolled person
# The quality floor (results/quality_floor). A photo in which the detector DOES find a face is still refused when the
# face is below either level, because its code would make a poor template. Applies to the gated policy only.
# None switches a level off.
FLOOR_DET_SCORE = 0.7             # AgeDB test: below 0.7 a damaged photo lost 24 points of recognition and its person was
                                  # named as someone else 14 times as often. Refuses 0.5% of ordinary AgeDB photos.
                                  # Restoring these photos made them worse still (-13 to -15 points), so they are refused
FLOOR_FACE_PX = None              # face size alone was a weak signal (16 to 24 px faces lost about 6 points), so no size floor

# ---------- restoration (separate environment and process, enrolment only) ----------
RESTORE_PYTHON = os.path.join(BUILD_DIR, ".venv-restore", "Scripts", "python.exe")
RESTORE_TOOL = os.path.join(BUILD_DIR, "tools", "restore_tool.py")             # with tools\weights and tools\gfpgan
RESTORE_TIMEOUT = 900             # seconds. Loading a model takes about 30 s, one face 10 to 25 s on this CPU

# ---------- calibration pool (strangers used as "unknown" people) ----------
LFW_CODES = os.path.join(BUILD_DIR, "calibration", "lfw_codes.npy")          # copy of the Project 13 cache, 7,701 codes
LFW_PATHS = os.path.join(BUILD_DIR, "calibration", "lfw_paths.txt")          # only the folder names (the people) are read
CALIBRATION_SEED = 0

# ---------- storage (codes only, never photographs) ----------
DEFAULT_DATA_DIR = os.path.join(BUILD_DIR, "data")
GALLERY_FILE = "gallery.npz"              # the templates, one 512 number code per reference
META_FILE = "gallery_meta.json"           # who each code belongs to and how it was enrolled
SETTINGS_FILE = "settings.json"           # threshold, rule and the calibration record
ENROL_LOG = "enrolment_log.csv"           # one line per enrolment attempt (NFR7)
LIVE_LOG = "recognition_log.csv"          # one line per live request (NFR5 latency, NFR7)

# ---------- live app ----------
CAMERA_INDEX = 0
RESULT_SECONDS = 4                # how long an answer stays on screen

# ---------- window (ui.py) ----------
UI_RESULT_SECONDS = 20            # an answer stays up long enough to read slowly, then clears so it is never stale
UI_MAX_PHOTOS = 6                 # photos per "add" step, so the list stays readable
CAMERA_MIN_FACE = 80              # pixels. A webcam photo with a smaller face asks the person to come closer

# ---------- several people in front of the camera (the "Several people at once" switch, off by default) ----------
# Off, the window answers one person at a time (Project 12: naming the wrong person in a group is the worst outcome).
# On, two or more faces get the same safeguards as video call mode. The threshold was calibrated for ONE face per
# request, so every extra face is one more chance of a wrong name: the evaluation figures are for the switch off.
GROUP_MAX_FACES = 4               # only the largest faces are looked at
GROUP_MIN_FACE = 48               # pixels, the same floor as video call mode. A smaller face is never named
GROUP_TAG_SECONDS = 8             # how long the snapshot with the name tags stays in place of the live picture

# ---------- screen mode (screen.py): naming the people in a video call or anywhere on the screen ----------
# An optional extra. The camera window is the system the report evaluates. None of the benchmark
# figures were measured on screen captures, small tiles or compressed video.
SCREEN_DET_SIZE = (640, 640)      # a whole screen is shrunk to this for detection. 320 would lose the small faces of a call
SCREEN_MAX_FACES = 6              # only the largest faces are looked at, to limit the time and the chances of a wrong name
SCREEN_MIN_FACE = 48              # pixels. A smaller face is never named, it is too small to trust
SCREEN_EVERY_SECONDS = 5          # the pause between checks when "Keep checking" is on
SCREEN_TAG_SECONDS = 8            # how long the name tags stay on the faces after a single check
SCREEN_HIDE_FROM_CAPTURE = False   # keep the panel and the tags out of screen captures and screen sharing
