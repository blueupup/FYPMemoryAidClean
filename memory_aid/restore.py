import os
import shutil
import subprocess
import tempfile
import time

import cv2
import numpy as np

from . import config

METHODS = ("gfpgan_fadefix", "gfpgan")


class RestoreError(RuntimeError):
    pass


def available():
    return os.path.exists(config.RESTORE_PYTHON) and os.path.exists(config.RESTORE_TOOL)


def unfade(img):
    out = img.astype(np.float32)
    for c in range(3):
        lo, hi = np.percentile(out[..., c], (1, 99))
        out[..., c] = (out[..., c] - lo) / max(hi - lo, 1) * 255
    return np.clip(out, 0, 255).astype(np.uint8)


def restore(img, method=None):
    method = method or config.DEFAULT_METHOD
    if method not in METHODS:
        raise ValueError(f"unknown restoration method {method!r}")
    if not available():
        raise RestoreError("the restoration environment was not found (see RESTORE_PYTHON and RESTORE_TOOL in config.py)")

    tmp = tempfile.mkdtemp(prefix="memory_aid_restore_")
    try:
        inputs = []                                           # (label, input path)
        if method == "gfpgan_fadefix":
            inputs.append(("fade fix + GFPGAN", os.path.join(tmp, "fadefix.png")))
            cv2.imwrite(inputs[-1][1], unfade(img))
        inputs.append(("GFPGAN", os.path.join(tmp, "input.png")))   # PNG, so no JPEG damage is added
        cv2.imwrite(inputs[-1][1], img)

        outdir = os.path.join(tmp, "out")
        cmd = [config.RESTORE_PYTHON, "-W", "ignore", config.RESTORE_TOOL, "--model", "gfpgan",
               "--outdir", outdir, "--inputs", *[p for _, p in inputs]]

        start = time.perf_counter()
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=config.RESTORE_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise RestoreError(f"restoration took longer than {config.RESTORE_TIMEOUT} s and was stopped")
        seconds = time.perf_counter() - start
        if done.returncode != 0:
            raise RestoreError("the restoration helper failed:\n" + (done.stderr or done.stdout)[-800:])

        candidates = []
        for label, path in inputs:
            stem = os.path.splitext(os.path.basename(path))[0]
            name = f"{stem}__gfpgan.png"                       # the helper's naming rule
            out = cv2.imread(os.path.join(outdir, name))
            if out is not None:
                candidates.append((label, out))
        if not candidates:
            raise RestoreError("the restoration helper wrote no image")
        return candidates, seconds
    finally:
        shutil.rmtree(tmp, ignore_errors=True)                # the photo never stays on disk
