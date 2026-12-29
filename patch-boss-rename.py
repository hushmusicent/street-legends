#!/usr/bin/env python3
"""Rename TV/movie boss names in Street Legends game code to original names.

Approved by Hush 2026-12-28 (game only, not videos):
  The Kingpin -> King Malone      Don Corleone -> Don G
  El Chapo -> El Toro             Tony Montana -> Tony Vega
  Pablo Escobar -> Big Warden     The Joker -> Silas Kane
  Bane -> Brick                   Thanos -> Titan
  The Godfather -> The Patriarch  (Vinnie The Viper stays)

Renames in backend/server.py and frontend .ts/.tsx source under /app.
Whole-word, case-insensitive, longest names first. Skips node_modules,
.expo, android build dirs, frontend/assets (base64 image data), and
oversized files. Idempotent.
"""
import os
import re
import sys

PACKAGE = "com.emergent.streetempiretest.xfvyzd"
ROOT = os.getcwd()

# (old, new) - longest first so "The Kingpin" wins over "Kingpin", etc.
RENAMES = [
    ("The Godfather", "The Patriarch"),
    ("Pablo Escobar", "Big Warden"),
    ("Don Corleone", "Don G"),
    ("Tony Montana", "Tony Vega"),
    ("The Kingpin", "King Malone"),
    ("The Joker", "Silas Kane"),
    ("El Chapo", "El Toro"),
    ("Godfather", "The Patriarch"),
    ("Kingpin", "King Malone"),
    ("Thanos", "Titan"),
    ("Joker", "Silas Kane"),
    ("Bane", "Brick"),
]
# Canonical pairs for reporting / verification.
CANONICAL = [
    ("The Kingpin", "King Malone"),
    ("Don Corleone", "Don G"),
    ("El Chapo", "El Toro"),
    ("Tony Montana", "Tony Vega"),
    ("Pablo Escobar", "Big Warden"),
    ("The Joker", "Silas Kane"),
    ("Bane", "Brick"),
    ("Thanos", "Titan"),
    ("The Godfather", "The Patriarch"),
]
PATTERNS = [(re.compile(r"\b" + re.escape(old) + r"\b", re.IGNORECASE), old, new)
            for old, new in RENAMES]

SKIP_DIRS = {"node_modules", ".expo", "android", ".git", "assets", "__pycache__"}
MAX_BYTES = 1500000


def identity_ok():
    path = os.path.join(ROOT, "frontend", "app.json")
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return PACKAGE in f.read()
    except OSError:
        return False


def target_files():
    files = []
    server = os.path.join(ROOT, "backend", "server.py")
    if os.path.isfile(server):
        files.append(server)
    else:
        print("WARNING: backend/server.py not found")
    fe = os.path.join(ROOT, "frontend")
    for dirpath, dirnames, filenames in os.walk(fe):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if fn.endswith((".ts", ".tsx")):
                p = os.path.join(dirpath, fn)
                try:
                    if os.path.getsize(p) > MAX_BYTES:
                        print(f"WARNING: skipping oversized {os.path.relpath(p, ROOT)}")
                        continue
                except OSError:
                    continue
                files.append(p)
    return files


def main():
    if not identity_ok():
        print("BOSS_RENAME_WRONG_PROJECT")
        return 1

    totals = {old: 0 for old, _ in CANONICAL}
    new_present = {new: False for _, new in CANONICAL}
    changed_files = 0

    for path in target_files():
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
        except OSError as e:
            print(f"WARNING: cannot read {os.path.relpath(path, ROOT)}: {e}")
            continue
        original = text
        for pat, old, new in PATTERNS:
            text, n = pat.subn(new, text)
            if n:
                canon_old = next((o for o, nw in CANONICAL if nw == new), old)
                totals[canon_old] += n
        for _, new in CANONICAL:
            if new in text:
                new_present[new] = True
        if text != original:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            changed_files += 1
            print(f"OK: renamed in {os.path.relpath(path, ROOT)}")

    ok = True
    for old, new in CANONICAL:
        if totals[old] > 0:
            print(f"OK: {old} -> {new} x{totals[old]}")
        elif new_present[new]:
            print(f"SKIP: {old} already renamed to {new}")
        else:
            print(f"WARNING: neither {old} nor {new} found")
            ok = False

    # Verify no old names remain in any scanned file.
    for path in target_files():
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
        except OSError:
            continue
        for pat, old, new in PATTERNS:
            if pat.search(text):
                print(f"WARNING: {old} still present in {os.path.relpath(path, ROOT)}")
                ok = False

    print(f"files changed: {changed_files}")
    if ok:
        print("BOSS_RENAME_OK")
        return 0
    print("BOSS_RENAME_INCOMPLETE")
    return 1


if __name__ == "__main__":
    sys.exit(main())
