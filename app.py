import argparse
import os
import sys

from memory_aid import config
from memory_aid.matcher import RULES
from memory_aid.store import Store


def cmd_enrol(store, args):
    from memory_aid import enrolment, pipeline
    print("Loading the recognition models...")
    pipeline.load()
    enrolled = 0
    for photo in args.photos:
        r = enrolment.enrol_photo(store, args.name, photo, policy=args.policy, method=args.method,
                                  use_largest=args.largest, age=args.age, note=args.note, force=args.force)
        if r.enrolled:
            enrolled += 1
            how = "left untouched" if r.decision == "as is" else f"restored with {r.reason}"
            extra = "" if r.drift is None else f", drift {r.drift:.2f}"
            print(f"  ENROLLED  {r.photo}: {how} (detector {r.det_score:.2f}{extra})")
        else:
            print(f"  REJECTED  {r.photo}: {r.reason}")
        for w in r.warnings:
            print(f"            warning: {w}")
    total = len(store.gallery().get(store.find_name(args.name) or "", []))
    print(f"{enrolled} of {len(args.photos)} photos enrolled. {args.name} now has {total} reference(s).")
    if total and (args.relationship is not None or args.about is not None):
        store.set_info(args.name, args.relationship, args.about)
    if enrolled:
        print("Only the codes were stored. The photos were not copied anywhere.")
        print("The gallery changed, so run 'calibrate' again before relying on the threshold.")
    return 0 if enrolled else 1


def cmd_list(store, args):
    if not store.names():
        print("Nobody is enrolled yet.")
        return 0
    for name in store.names():
        refs = [r for r in store.refs if r["person"] == name]
        d = store.info(name)
        details = "".join(f", {v}" for v in (d["relationship"], d["about"]) if v)
        print(f"{name}: {len(refs)} reference(s){details}")
        for r in refs:
            how = "as is" if r.get("decision") == "as is" else f"restored ({r.get('method')})"
            age = "" if r.get("age_in_photo") is None else f", age in photo {r['age_in_photo']}"
            note = f", {r['note']}" if r.get("note") else ""
            print(f"    {r['enrolled'][:10]}  {how}{age}{note}")
    s = store.settings
    state = "calibrated" if store.calibration_is_current() else "NOT calibrated for this gallery"
    print(f"\nthreshold {s['threshold']} ({state}), rule {s['rule']}")
    return 0


def cmd_remove(store, args):
    removed = store.remove(args.name)
    if not removed:
        print(f"{args.name} is not enrolled.")
        return 1
    print(f"Removed {args.name} completely ({removed} reference(s)).")
    return 0


def cmd_info(store, args):
    name = store.find_name(args.name)
    if name is None:
        print(f"{args.name} is not enrolled. Enrol a photo first, then add the details.")
        return 1
    if args.relationship is not None or args.about is not None:
        store.set_info(name, args.relationship, args.about)
    d = store.info(name)
    print(f"{name}: relationship '{d['relationship']}', about '{d['about']}'")
    return 0


def cmd_ui(store, args):
    from memory_aid import ui
    ui.run(store, camera=args.camera, screen=args.screen)
    return 0


def cmd_calibrate(store, args):
    from memory_aid.calibrate import calibrate
    if args.rule:
        store.settings["rule"] = args.rule
    try:
        c = calibrate(store, args.fpir)
    except (ValueError, FileNotFoundError) as e:
        print(e)
        return 1
    lo, hi = c["measured_fpir_ci95"]
    print(f"gallery: {c['gallery']}   rule: {c['rule']}")
    print(f"threshold {c['threshold']} for a target FPIR of {c['target_fpir']:.1%} "
          f"(set on {c['strangers_used_to_set']} strangers)")
    print(f"measured on {c['strangers_used_to_test']} other strangers: {c['false_positives_on_test']} named wrongly, "
          f"FPIR {c['measured_fpir']:.2%} (95% CI {lo:.2%} to {hi:.2%})")
    print(f"highest score any stranger reached: {c['highest_stranger_score']}")
    print("Caveat: these strangers are unrelated public figures. Relatives of an enrolled person look more alike,")
    print("so the real false positive rate in a family setting will be higher than this.")
    return 0


def cmd_threshold(store, args):
    store.settings["threshold"] = args.value
    store.settings["calibration"] = None                  # a hand set threshold is not a calibrated one
    store.save_settings()
    print(f"threshold set to {args.value} by hand (not calibrated)")
    return 0


def cmd_identify(store, args):
    import cv2
    from memory_aid import live, pipeline
    pipeline.warm_up()
    for photo in args.photos:
        img = cv2.imread(photo)
        if img is None:
            print(f"{os.path.basename(photo)}: cannot be read")
            continue
        r = live.recognise(img, store)
        a = r["answer"]
        detail = "" if a is None else f"  (best {a.best} {a.score:.3f}, runner up {a.runner_up} {a.runner_up_score:.3f})"
        if r["confidence"]:
            detail = f"  {r['confidence']} match{detail}"
        print(f"{os.path.basename(photo)}: {r['text']}{detail}  [{r['ms']:.0f} ms]")
    return 0


def cmd_live(store, args):
    from memory_aid import live
    live.run(store, voice=not args.quiet, camera=args.camera)
    return 0


def cmd_check(store, args):
    from memory_aid import restore
    problems = store.problems()
    print(f"data folder: {store.dir}")
    print(f"gallery: {len(store.names())} people, {len(store.codes)} references, "
          + ("no problems" if not problems else "PROBLEMS: " + "; ".join(problems)))
    print(f"restoration environment: {'found' if restore.available() else 'NOT FOUND (enrolment of unusable photos will be rejected)'}")
    print(f"calibration pool (LFW cache): {'found' if os.path.exists(config.LFW_CODES) else 'NOT FOUND'}")
    print(f"threshold {store.settings['threshold']}: "
          + ("calibrated for this gallery" if store.calibration_is_current() else "not calibrated for this gallery"))
    return 1 if problems else 0


def main():
    p = argparse.ArgumentParser(prog="memoryaid", description="Facial recognition memory aid (FYP live build)")
    p.add_argument("--data", default=None, help="gallery folder (default: the data folder next to app.py)")
    sub = p.add_subparsers(dest="command", required=True)

    e = sub.add_parser("enrol", help="enrol a person from one or more photos")
    e.add_argument("name")
    e.add_argument("photos", nargs="+")
    e.add_argument("--policy", choices=["gated", "never", "always"], default=config.DEFAULT_POLICY,
                   help="gated: restore only photos with no usable face (default). never or always: for experiments")
    e.add_argument("--method", choices=["gfpgan_fadefix", "gfpgan"], default=config.DEFAULT_METHOD)
    e.add_argument("--age", type=int, default=None, help="the person's rough age in these photos (for age spread enrolment)")
    e.add_argument("--note", default="", help="a short label, for example 'wedding 1975'")
    e.add_argument("--largest", action="store_true", help="if a photo shows several faces, take the biggest one")
    e.add_argument("--force", action="store_true", help="enrol even if the face matches another enrolled person")
    e.add_argument("--relationship", default=None, help="who they are to the user, for example 'your granddaughter'")
    e.add_argument("--about", default=None, help="one short thing to remember, for example 'She visits on Sundays'")
    e.set_defaults(run=cmd_enrol)

    n = sub.add_parser("info", help="show or change a person's details (said with the name when they are recognised)")
    n.add_argument("name")
    n.add_argument("--relationship", default=None)
    n.add_argument("--about", default=None)
    n.set_defaults(run=cmd_info)

    u = sub.add_parser("ui", help="open the window (large button for the user, Family area for setting up)")
    u.add_argument("--camera", type=int, default=None, help="camera number, or -1 to start without a camera")
    u.add_argument("--screen", action="store_true",
                   help="start in video call mode: a small panel that names the people visible on the screen")
    u.set_defaults(run=cmd_ui)

    sub.add_parser("list", help="show who is enrolled").set_defaults(run=cmd_list)

    r = sub.add_parser("remove", help="remove a person completely")
    r.add_argument("name")
    r.set_defaults(run=cmd_remove)

    c = sub.add_parser("calibrate", help="set the threshold at a fixed false positive rate for the current gallery")
    c.add_argument("--fpir", type=float, default=config.DEFAULT_FPIR, help="target share of unknown people named wrongly")
    c.add_argument("--rule", choices=RULES, default=None, help="also switch the combination rule")
    c.set_defaults(run=cmd_calibrate)

    t = sub.add_parser("threshold", help="set the threshold by hand")
    t.add_argument("value", type=float)
    t.set_defaults(run=cmd_threshold)

    i = sub.add_parser("identify", help="recognise the face in a photo file (the live path without a webcam)")
    i.add_argument("photos", nargs="+")
    i.set_defaults(run=cmd_identify)

    l = sub.add_parser("live", help="webcam recognition on request")
    l.add_argument("--quiet", action="store_true", help="start with the voice off")
    l.add_argument("--camera", type=int, default=None)
    l.set_defaults(run=cmd_live)

    sub.add_parser("check", help="check the gallery and the setup").set_defaults(run=cmd_check)

    args = p.parse_args()
    store = Store(args.data)
    sys.exit(args.run(store, args))


if __name__ == "__main__":
    main()
