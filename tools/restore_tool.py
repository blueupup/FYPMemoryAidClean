# =============================================================================
# restore_tool.py: the restoration helper (runs in .venv-restore, NOT in .venv)
# =============================================================================
# progression16.py runs in your normal .venv and starts THIS script as a separate
# process with the restore environment's Python. That is the same design the
# live build will use at enrolment: the main app asks this helper to restore a
# photo, waits, then reads the restored image back from disk.
#
# Usage (progression16.py builds these commands for you):
#   .venv-restore\Scripts\python.exe tools\restore_tool.py --model gfpgan --outdir OUT --inputs a.png b.png
#
# The model's imports happen inside its load function, never at the top of this file.
# (CodeFormer, the second model compared in Project 17, was removed from this build to save space.)
# =============================================================================

# pyright: reportMissingImports=false
# The line above tells VS Code's checker (Pylance) not to underline imports it cannot find IN THIS FILE.
# VS Code checks files with your normal .venv, which deliberately has no torch; this file runs in
# .venv-restore, where torch is installed.

import argparse   # reads the --model, --outdir and --inputs options
import json       # writes the timing results to a small text file progression16.py can read
import os
import time       # perf_counter for timing

import cv2        # this environment has its own OpenCV, used only to read and write images

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))          # the folder this file is in (tools)
GFPGAN_WEIGHTS = os.path.join(TOOLS_DIR, "weights", "GFPGANv1.4.pth")   # the official GFPGAN v1.4 weights
SEED = 0          # GFPGAN adds RANDOM noise inside its network, so two runs on the same photo differ slightly
                  # (measured: mean pixel difference 0.25). Setting this seed before every restoration makes
                  # each output exactly repeatable, which matters when Project 17 measures them.


def output_name(input_path):
    stem = os.path.splitext(os.path.basename(input_path))[0]    # "damaged_L3.png" -> "damaged_L3"
    return f"{stem}__gfpgan.png"                                # double underscore separates input name and method


def load_gfpgan():
    # GFPGAN looks for its helper models (face detector, face parser) in the folder "gfpgan/weights"
    # RELATIVE TO THE CURRENT FOLDER. They were downloaded into tools/gfpgan/weights during setup,
    # so switch to tools first, otherwise it would download them again somewhere else.
    os.chdir(TOOLS_DIR)
    from gfpgan import GFPGANer                                 # imported here, after the folder switch above
    restorer = GFPGANer(model_path=GFPGAN_WEIGHTS,
                        upscale=1,             # keep the output the same size as the input (the default doubles it)
                        arch="clean",          # the architecture v1.4 uses (no custom compiled operations)
                        channel_multiplier=2,  # must match how v1.4 was trained
                        bg_upsampler=None)     # do not touch the background, only the face

    def restore(img):
        # has_aligned=False: the input is a normal photo, so GFPGAN detects and aligns the face itself
        # only_center_face=True: if several faces are found, restore only the middle one
        # paste_back=True: put the restored face back into the full image
        _, faces, out = restorer.enhance(img, has_aligned=False, only_center_face=True, paste_back=True)
        return out, len(faces)                                  # (restored image, number of faces restored)

    return restore                                              # a function that remembers the loaded model


def main():
    parser = argparse.ArgumentParser(description="Restore faces with GFPGAN")
    parser.add_argument("--model", choices=["gfpgan"], required=True)    # kept so the command the app builds stays the same
    parser.add_argument("--outdir", required=True)
    parser.add_argument("--inputs", nargs="+", required=True)
    parser.add_argument("--force", action="store_true")       # redo outputs that already exist
    args = parser.parse_args()

    # Turn every path into a full path NOW, because the load functions change the current folder
    outdir = os.path.abspath(args.outdir)
    inputs = [os.path.abspath(p) for p in args.inputs]
    os.makedirs(outdir, exist_ok=True)

    jobs = [(p, os.path.join(outdir, output_name(p))) for p in inputs]   # one output per input
    todo = [job for job in jobs if args.force or not os.path.exists(job[1])]   # skip finished outputs
    print(f"{args.model}: {len(jobs)} outputs, {len(jobs) - len(todo)} already exist, {len(todo)} to restore",
          flush=True)                                           # flush: show the line immediately, not at the end
    if not todo:
        return

    start = time.perf_counter()
    restore = load_gfpgan()
    load_seconds = time.perf_counter() - start                 # loading the model happens once per process
    print(f"  model loaded in {load_seconds:.1f} s", flush=True)

    import torch                                                # already loaded by the model, so this costs nothing

    log_path = os.path.join(outdir, f"timings_{args.model}.json")
    old = json.load(open(log_path)) if os.path.exists(log_path) else {"results": []}
    results = {r["output"]: r for r in old["results"]}        # keep timings from earlier runs, keyed by output name

    for path, out_path in todo:
        img = cv2.imread(path)
        if img is None:
            print(f"  cannot read {path}", flush=True)
            continue
        torch.manual_seed(SEED)                                 # same random noise every time = repeatable output
        t = time.perf_counter()
        out, faces = restore(img)
        seconds = time.perf_counter() - t                       # restoration only, model already loaded
        cv2.imwrite(out_path, out)
        name = os.path.basename(out_path)
        results[name] = dict(input=os.path.basename(path), output=name, model=args.model,
                             faces=faces, seconds=round(seconds, 2))
        print(f"  {name}: {faces} face(s), {seconds:.1f} s", flush=True)

    with open(log_path, "w") as f:
        json.dump(dict(model=args.model, load_seconds=round(load_seconds, 2),
                       results=list(results.values())), f, indent=2)


if __name__ == "__main__":
    main()
