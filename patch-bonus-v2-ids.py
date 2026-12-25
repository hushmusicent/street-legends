#!/usr/bin/env python3
"""Street Legends: point Bonus bundles at the fresh v2 Play products.

Old Bonus products were deleted in Play Console on 2026-12-25 and rebuilt
from scratch as *_v2. This swaps the four product IDs in:
  - frontend/components/BonusBundles.tsx  (SKUS + BUNDLE_META keys)
  - backend/server.py                     (BONUS_BUNDLE_PRODUCTS keys)
Grants, prices, verification and consumption are untouched.
Idempotent: re-running prints SKIP lines and changes nothing.
"""
import os
import re
import sys

MARKER = "BONUS_V2_IDS_OK"
PACKAGE = "com.emergent.streetempiretest.xfvyzd"
FRONTEND = os.path.join("frontend", "components", "BonusBundles.tsx")
BACKEND = os.path.join("backend", "server.py")
APP_JSON = os.path.join("frontend", "app.json")

PAIRS = [
    ("bonus_cash_100k", "bonus_cash_100k_v2"),
    ("bonus_cash_250k", "bonus_cash_250k_v2"),
    ("bonus_pack_500k", "bonus_pack_500k_v2"),
    ("bonus_pack_1m", "bonus_pack_1m_v2"),
]


def read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def main():
    # Project identity check: only Street Legends carries this package name.
    try:
        app_json = read(APP_JSON)
    except OSError:
        app_json = ""
    if PACKAGE not in app_json:
        print("BONUS_V2_IDS_WRONG_PROJECT: package %s not found in %s; nothing written" % (PACKAGE, APP_JSON))
        return 1

    problems = []
    for path, needle in ((FRONTEND, "/iap/grant-bonus"), (BACKEND, "BONUS_BUNDLE_PRODUCTS")):
        try:
            src = read(path)
        except OSError as e:
            print("WARNING: cannot read %s (%s)" % (path, e))
            problems.append(path)
            continue
        if needle not in src:
            print("WARNING: %s not found in %s" % (needle, path))
            problems.append(path)
        new = src
        for old, v2 in PAIRS:
            new, n = re.subn(r"\b" + re.escape(old) + r"(?!_v2)\b", v2, new)
            if n:
                print("OK: %s %s -> %s (%d)" % (path, old, v2, n))
            elif v2 in new:
                print("SKIP: %s already has %s" % (path, v2))
            else:
                print("WARNING: %s has neither %s nor %s" % (path, old, v2))
                problems.append("%s:%s" % (path, old))
        if new != src:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new)
        # Verify final state of this file.
        final = read(path)
        for old, v2 in PAIRS:
            if v2 not in final:
                problems.append("%s missing %s" % (path, v2))
            if re.search(r"\b" + re.escape(old) + r"(?!_v2)\b", final):
                problems.append("%s still has bare %s" % (path, old))

    if problems:
        print("BONUS_V2_IDS_INCOMPLETE: " + "; ".join(sorted(set(problems))))
        return 1
    print(MARKER)
    return 0


if __name__ == "__main__":
    sys.exit(main())
