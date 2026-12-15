# =============================================================================
# setup_helper.py: the two jobs of setup.bat that are easier in Python
# =============================================================================
#   python tools\setup_helper.py patch      re-apply the two library fixes in .venv-restore
#   python tools\setup_helper.py download   download the model files and check each one
#
# Uses only Python's standard library, so it runs with either environment's Python.
# Safe to run again: a fix already in place, or a file already downloaded and correct, is skipped.
# =============================================================================

import hashlib
import os
import sys
import urllib.request
import zipfile

BUILD_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))     # the folder setup.bat is in
SITE = os.path.join(BUILD_DIR, ".venv-restore", "Lib", "site-packages")

# ---------- the two library fixes (both were made by hand when the restoration environment was first built) ----------
# (file, original text, fixed text). Each original text appears exactly once in the file pip installs.
PATCHES = [
    # basicsr 1.4.2 imports a torchvision module that was removed in torchvision 0.17, so it cannot even be imported
    ("basicsr/data/degradations.py",
     "from torchvision.transforms.functional_tensor import rgb_to_grayscale\n",
     "from torchvision.transforms.functional import rgb_to_grayscale  # patched: functional_tensor was removed in torchvision 0.17\n"),
    # facexlib 0.3.0 can return a broken picture after pasting the repaired face back (values outside 0 to 255)
    ("facexlib/utils/face_restoration_helper.py",
     "        if np.max(upsample_img) > 256:  # 16-bit image\n",
     "        # patched (FYP): clip first. Resizing overshoots below 0 and above 255; without this, negatives wrapped\n"
     "        # to white and one value above 256 turned the whole image into a near black 16 bit image.\n"
     "        upsample_img = np.clip(upsample_img, 0, 255)\n"
     "        if np.max(upsample_img) > 256:  # 16-bit image\n"),
]

# ---------- the model files: where each one goes, where it comes from, and its SHA-256 fingerprint ----------
# The fingerprints are of the files this build was tested with, so a download that differs is refused.
INSIGHTFACE_ZIP = "https://github.com/deepinsight/insightface/releases/download/model-zoo/buffalo_l.zip"   # as insightface 2.0 uses
FILES = [
    # (where it goes, address, sha256, zip member or None)
    ("models/buffalo_l/det_10g.onnx", INSIGHTFACE_ZIP,
     "5838f7fe053675b1c7a08b633df49e7af5495cee0493c7dcf6697200b85b5b91", "det_10g.onnx"),
    ("models/buffalo_l/w600k_r50.onnx", INSIGHTFACE_ZIP,
     "4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43", "w600k_r50.onnx"),
    ("tools/weights/GFPGANv1.4.pth", "https://github.com/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth",
     "e2cd4703ab14f4d01fd1383a8a8b266f9a5833dacee8e6a79d3bf21a1b6be5ad", None),
    ("tools/gfpgan/weights/detection_Resnet50_Final.pth",
     "https://github.com/xinntao/facexlib/releases/download/v0.1.0/detection_Resnet50_Final.pth",
     "6d1de9c2944f2ccddca5f5e010ea5ae64a39845a86311af6fdf30841b0a5a16d", None),
    ("tools/gfpgan/weights/parsing_parsenet.pth",
     "https://github.com/xinntao/facexlib/releases/download/v0.2.2/parsing_parsenet.pth",
     "3d558d8d0e42c20224f13cf5a29c79eba2d59913419f945545d8cf7b72920de2", None),
]


def patch():
    for rel, original, fixed in PATCHES:
        path = os.path.join(SITE, *rel.split("/"))
        if not os.path.exists(path):
            sys.exit(f"  {rel} was not found. Was the photo repair environment installed?")
        with open(path, encoding="utf-8", newline="") as f:      # newline="": keep the file's own line endings
            text = f.read()
        if "\r\n" in text:                                       # a file saved by a Windows editor: match its endings
            original, fixed = original.replace("\n", "\r\n"), fixed.replace("\n", "\r\n")
        if fixed in text:
            print(f"  {rel}: already fixed")
            continue
        if text.count(original) != 1:
            sys.exit(f"  {rel}: the line to fix was not found. The installed version is not the one this build expects.")
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text.replace(original, fixed))
        print(f"  {rel}: fixed")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch(url, dest):
    """Download url to dest, showing progress. Writes to dest.part first, so a broken download never looks finished."""
    part = dest + ".part"
    with urllib.request.urlopen(url, timeout=60) as response, open(part, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done, shown = 0, -1
        for block in iter(lambda: response.read(1 << 20), b""):
            out.write(block)
            done += len(block)
            step = done * 10 // total if total else -1
            if step != shown:
                shown = step
                print(f"    {done / 1e6:,.0f} of {total / 1e6:,.0f} MB", flush=True)
    os.replace(part, dest)


def download():
    zips = {}                                                    # a zip that holds several files is fetched only once
    for rel, url, want, member in FILES:
        dest = os.path.join(BUILD_DIR, *rel.split("/"))
        if os.path.exists(dest) and sha256(dest) == want:
            print(f"  {rel}: already there")
            continue
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        print(f"  {rel}: downloading", flush=True)
        if member is None:
            fetch(url, dest)
        else:
            if url not in zips:
                zips[url] = os.path.join(BUILD_DIR, "models", os.path.basename(url))
                fetch(url, zips[url])
            with zipfile.ZipFile(zips[url]) as z:
                name = next((n for n in z.namelist() if os.path.basename(n) == member), None)
                if name is None:
                    sys.exit(f"  {member} is not inside {os.path.basename(url)}")
                with z.open(name) as src, open(dest, "wb") as out:
                    for block in iter(lambda: src.read(1 << 20), b""):
                        out.write(block)
        if sha256(dest) != want:
            os.remove(dest)
            sys.exit(f"  {rel}: the downloaded file is not the one this build was tested with, so it was removed")
        print(f"  {rel}: downloaded and checked")
    for path in zips.values():                                   # only two files of the zip are used
        os.remove(path)


if __name__ == "__main__":
    jobs = {"patch": patch, "download": download}
    if len(sys.argv) != 2 or sys.argv[1] not in jobs:
        sys.exit("usage: python tools\\setup_helper.py patch | download")
    jobs[sys.argv[1]]()
