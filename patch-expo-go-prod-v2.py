#!/usr/bin/env python3
"""Expo Go -> production backend, v2 (hardcode, no conditional).

v1 used Constants.executionEnvironment === 'storeClient' to pick the
production backend in Expo Go; login still failed for both accounts, so
either the bundle was cached, the patch was not in the loaded bundle, or
the storeClient check did not fire. v2 removes the conditional entirely:
API_URL is hardcoded to production in api.ts and shootout-simulator.tsx,
and the login screen gets a visible "LIVE SERVER" line so a fresh bundle
can be confirmed on sight. Handles both the original env version and the
v1-patched version of each file.
"""
import os
import re
import sys

PACKAGE = "com.emergent.streetempiretest.xfvyzd"
PROD = "https://gta-quest-map.emergent.host"
TARGETS = ["frontend/services/api.ts", "frontend/app/shootout-simulator.tsx"]
LOGIN = "frontend/app/login.tsx"
API_RE = re.compile(r"^(export\s+)?const\s+API_URL\s*=.*$", re.MULTILINE)
CONSTANTS_IMPORT_RE = re.compile(
    r"^import\s+Constants\s+from\s+['\"]expo-constants['\"];?\s*\n", re.MULTILINE
)
LIVE_LINE = (
    "              <Text style={{ color: '#2ecc71', fontSize: 13, "
    "fontWeight: '700', letterSpacing: 2, marginTop: 6 }}>● LIVE SERVER</Text>"
)
SUBTITLE_RE = re.compile(
    r"^([ \t]*<Text style=\{styles\.subtitle\}>Login to continue your adventure</Text>)[ \t]*$",
    re.MULTILINE,
)
TITLE_RE = re.compile(
    r"^([ \t]*<Text style=\{styles\.title\}>WELCOME BACK</Text>)[ \t]*$",
    re.MULTILINE,
)


def patch_api_file(path):
    if not os.path.exists(path):
        print(f"WARNING missing {path}, skipped")
        return
    with open(path, encoding="utf-8") as f:
        text = f.read()

    def repl(m):
        export = "export " if m.group(1) else ""
        return f"{export}const API_URL = '{PROD}';"

    new_text, count = API_RE.subn(repl, text, count=1)
    if count == 0:
        print(f"WARNING API_URL anchor not found in {path}")
        new_text = text
    elif new_text == text:
        print(f"SKIP {path} API_URL already hardcoded to production")
    else:
        print(f"hardcoded API_URL to production in {path}")

    # Drop the v1 expo-constants import if nothing else uses Constants.
    if CONSTANTS_IMPORT_RE.search(new_text):
        without_import = CONSTANTS_IMPORT_RE.sub("", new_text, count=1)
        if "Constants" not in without_import:
            new_text = without_import
            print(f"removed unused expo-constants import from {path}")

    with open(path, "w", encoding="utf-8") as f:
        f.write(new_text)


def patch_login():
    if not os.path.exists(LOGIN):
        print(f"WARNING missing {LOGIN}, LIVE SERVER line not added")
        return
    with open(LOGIN, encoding="utf-8") as f:
        text = f.read()
    if "LIVE SERVER" in text:
        print(f"SKIP {LOGIN} already shows LIVE SERVER")
        return
    for name, pattern in (("subtitle", SUBTITLE_RE), ("title", TITLE_RE)):
        new_text, count = pattern.subn(
            lambda m: m.group(1) + "\n" + LIVE_LINE, text, count=1
        )
        if count:
            with open(LOGIN, "w", encoding="utf-8") as f:
                f.write(new_text)
            print(f"added LIVE SERVER line to {LOGIN} after {name}")
            return
    print(f"WARNING login anchor not found in {LOGIN}, LIVE SERVER line not added")
    with open(LOGIN, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    try:
        with open("frontend/app.json", encoding="utf-8") as f:
            identity = f.read()
    except OSError:
        identity = ""
    if PACKAGE not in identity:
        print("EXPO_GO_PROD_V2_WRONG_PROJECT")
        return 1

    for path in TARGETS:
        patch_api_file(path)
    patch_login()

    print("EXPO_GO_PROD_V2_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
