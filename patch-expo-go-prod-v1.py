#!/usr/bin/env python3
"""Expo Go -> production backend.

Emergent's Expo Go preview sets EXPO_PUBLIC_BACKEND_URL to the preview/test
backend (separate DB), so the real Mayor Veno login fails in Expo Go.
When running inside Expo Go (Constants.executionEnvironment === 'storeClient'),
point the API at the production backend instead. Built apps keep using
EXPO_PUBLIC_BACKEND_URL, falling back to production.
"""
import os
import re
import sys

PACKAGE = "com.emergent.streetempiretest.xfvyzd"
PROD = "https://gta-quest-map.emergent.host"
TARGETS = ["frontend/services/api.ts", "frontend/app/shootout-simulator.tsx"]
IMPORT_LINE = "import Constants from 'expo-constants';"
API_RE = re.compile(
    r"^(export\s+)?const\s+API_URL\s*=\s*process\.env\.EXPO_PUBLIC_BACKEND_URL[^\n]*$",
    re.MULTILINE,
)


def main():
    app_json = "frontend/app.json"
    try:
        with open(app_json, encoding="utf-8") as f:
            identity = f.read()
    except OSError:
        identity = ""
    if PACKAGE not in identity:
        print("EXPO_GO_PROD_WRONG_PROJECT")
        return 1

    for path in TARGETS:
        if not os.path.exists(path):
            print(f"WARNING missing {path}, skipped")
            continue
        with open(path, encoding="utf-8") as f:
            text = f.read()

        if "storeClient" in text and PROD in text and "expo-constants" in text:
            print(f"SKIP {path} already patched")
            continue

        def repl(m):
            export = "export " if m.group(1) else ""
            return (
                f"{export}const API_URL = Constants.executionEnvironment === 'storeClient' "
                f"? '{PROD}' "
                f": (process.env.EXPO_PUBLIC_BACKEND_URL || '{PROD}');"
            )

        new_text, count = API_RE.subn(repl, text, count=1)
        if count == 0:
            print(f"WARNING API_URL anchor not found in {path}")
            new_text = text
        else:
            print(f"patched API_URL in {path}")

        if "from 'expo-constants'" not in new_text and 'from "expo-constants"' not in new_text:
            lines = new_text.split("\n")
            insert_at = 0
            for i, line in enumerate(lines):
                if line.startswith("import "):
                    insert_at = i + 1
                    break
            lines.insert(insert_at, IMPORT_LINE)
            new_text = "\n".join(lines)
            print(f"added expo-constants import to {path}")

        with open(path, "w", encoding="utf-8") as f:
            f.write(new_text)

    print("EXPO_GO_PROD_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
