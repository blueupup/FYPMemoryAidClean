import warnings
from dataclasses import dataclass

import numpy as np

warnings.filterwarnings("ignore", category=FutureWarning, module="insightface")

from . import config

_models = None


@dataclass
class Face:
    bbox: np.ndarray        # x1, y1, x2, y2
    kps: np.ndarray         # five landmarks (two eyes, nose, two mouth corners)
    det_score: float        # SCRFD confidence, 0 to 1

    @property
    def size(self):
        return float(min(self.bbox[2] - self.bbox[0], self.bbox[3] - self.bbox[1]))   # shorter side of the box, in pixels


def load():
    global _models
    if _models is None:
        from insightface.app import FaceAnalysis
        app = FaceAnalysis(name=config.MODEL_PACK, root=config.MODEL_ROOT, allowed_modules=["detection", "recognition"],
                           providers=["CPUExecutionProvider"])
        app.prepare(ctx_id=-1, det_size=config.DET_SIZE)
        _models = (app.models["detection"], app.models["recognition"])
    return _models


def detect(img, size=None):
    detector, _ = load()
    bboxes, kpss = detector.detect(img, input_size=size, max_num=0, metric="default")
    return [Face(b[:4], k, float(b[4])) for b, k in zip(bboxes, kpss)]


def largest(faces):
    return max(faces, key=lambda f: f.size)


def centre(faces, img):

    h, w = img.shape[:2]
    return min(faces, key=lambda f: ((f.bbox[0] + f.bbox[2]) / 2 - w / 2) ** 2 + ((f.bbox[1] + f.bbox[3]) / 2 - h / 2) ** 2)


def embed(img, face):
    from insightface.utils import face_align
    _, recogniser = load()
    aligned = face_align.norm_crop(img, landmark=face.kps, image_size=112)
    raw = recogniser.get_feat(aligned).flatten()
    norm = float(np.linalg.norm(raw))
    return (raw / norm).astype(np.float32), norm


def warm_up():
    # The first call through ONNX Runtime is much slower than the rest, so spend it before the user asks anything.
    load()
    blank = np.zeros((240, 320, 3), np.uint8)
    detect(blank)
    _, recogniser = _models
    recogniser.get_feat(np.zeros((112, 112, 3), np.uint8))
