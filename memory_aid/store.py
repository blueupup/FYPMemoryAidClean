import csv
import json
import os
from datetime import datetime

import numpy as np

from . import config


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)             # swap in one step, so a crash never leaves half a file


def append_csv(path, row):
    # row is a dict. The header is written once, when the file is new.
    new = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(row))
        if new:
            writer.writeheader()
        writer.writerow(row)


class Store:
    def __init__(self, data_dir=None):
        self.dir = os.path.abspath(data_dir or config.DEFAULT_DATA_DIR)
        os.makedirs(self.dir, exist_ok=True)
        self.codes = np.zeros((0, config.EMBEDDING_SIZE), np.float32)
        self.refs = []                # one dict per row of self.codes
        self.people = {}              # {name: {"relationship": ..., "about": ...}}, one entry per PERSON
        self.settings = {"threshold": config.DEFAULT_THRESHOLD, "rule": config.DEFAULT_RULE, "calibration": None}
        self._load()

    def path(self, name):
        return os.path.join(self.dir, name)


    def _load(self):
        if os.path.exists(self.path(config.GALLERY_FILE)) and os.path.exists(self.path(config.META_FILE)):
            self.codes = np.load(self.path(config.GALLERY_FILE))["codes"].astype(np.float32)
            with open(self.path(config.META_FILE), encoding="utf-8") as f:
                data = json.load(f)
            self.refs = data["references"]
            self.people = data.get("people", {})          # galleries made before personal details existed still open
        if os.path.exists(self.path(config.SETTINGS_FILE)):
            with open(self.path(config.SETTINGS_FILE), encoding="utf-8") as f:
                self.settings.update(json.load(f))

    def save(self):
        tmp = self.path("gallery.tmp.npz")
        np.savez(tmp, codes=self.codes)
        os.replace(tmp, self.path(config.GALLERY_FILE))
        _write_json(self.path(config.META_FILE), {"references": self.refs, "people": self.people})

    def save_settings(self):
        _write_json(self.path(config.SETTINGS_FILE), self.settings)


    def names(self):
        return list(dict.fromkeys(r["person"] for r in self.refs))      # in order of first enrolment, no repeats

    def find_name(self, name):
        # "lee" finds "Lee", so the same person is never enrolled twice under two spellings
        for existing in self.names():
            if existing.lower() == name.strip().lower():
                return existing
        return None

    def gallery(self):
        # {name: (k, 512) array} with that person's k references
        out = {}
        for name in self.names():
            rows = [i for i, r in enumerate(self.refs) if r["person"] == name]
            out[name] = self.codes[rows]
        return out

    def add(self, name, code, info):
        name = self.find_name(name) or name.strip()
        ref = {"person": name, "enrolled": datetime.now().isoformat(timespec="seconds"), **info}
        self.codes = np.vstack([self.codes, code[None, :].astype(np.float32)])
        self.refs.append(ref)
        self.save()
        return name

    def remove(self, name):
        name = self.find_name(name)
        if name is None:
            return 0
        keep = [i for i, r in enumerate(self.refs) if r["person"] != name]
        removed = len(self.refs) - len(keep)
        self.codes = self.codes[keep]
        self.refs = [self.refs[i] for i in keep]
        self.people.pop(name, None)                       # FR6: the personal details go with the person
        self.save()
        return removed


    def info(self, name):
        # always a dict with both keys, so callers never have to check
        saved = self.people.get(self.find_name(name) or "", {})
        return {"relationship": saved.get("relationship", ""), "about": saved.get("about", "")}

    def set_info(self, name, relationship=None, about=None):
        # None leaves a field as it is, "" clears it. Only an enrolled person can have details.
        name = self.find_name(name)
        if name is None:
            return False
        details = self.info(name)
        if relationship is not None:
            details["relationship"] = relationship.strip()
        if about is not None:
            details["about"] = about.strip()
        if details["relationship"] or details["about"]:
            self.people[name] = details
        else:
            self.people.pop(name, None)
        self.save()
        return True

    def fingerprint(self):
        # Changes whenever the gallery changes. A calibrated threshold is only valid for the gallery it was measured on.
        counts = {}
        for r in self.refs:
            counts[r["person"]] = counts.get(r["person"], 0) + 1
        return ";".join(f"{n}={k}" for n, k in sorted(counts.items()))

    def calibration_is_current(self):
        cal = self.settings.get("calibration")
        return bool(cal) and cal.get("gallery") == self.fingerprint() and cal.get("rule") == self.settings["rule"]

    def problems(self):
        found = []
        if len(self.refs) != len(self.codes):
            found.append(f"{len(self.codes)} codes but {len(self.refs)} metadata entries")
        if self.codes.ndim != 2 or self.codes.shape[1] != config.EMBEDDING_SIZE:
            found.append(f"wrong shape {self.codes.shape}")
        elif np.isnan(self.codes).any():
            found.append("a code contains NaN")
        elif len(self.codes) and not np.allclose(np.linalg.norm(self.codes, axis=1), 1.0, atol=1e-3):
            found.append("a code is not unit length")
        left_over = [n for n in self.people if n not in self.names()]
        if left_over:
            found.append("personal details kept for people who are not enrolled: " + ", ".join(left_over))
        return found
