#!/usr/bin/env python3
"""Street Legends: install google-services.json for FCM push + wire app.json."""
import base64, json, sys
from pathlib import Path

PACKAGE = "com.emergent.streetempiretest.xfvyzd"
APPJSON = Path("frontend/app.json")
GS_PATH = Path("frontend/google-services.json")
GS_B64 = """ewogICJwcm9qZWN0X2luZm8iOiB7CiAgICAicHJvamVjdF9udW1iZXIiOiAiMTA0MzY4OTQ4NTU4
NSIsCiAgICAiZmlyZWJhc2VfdXJsIjogImh0dHBzOi8vcHJvamVjdC01NTY2NzZiMy1iYmNlLTRl
MDItOGNlLWRlZmF1bHQtcnRkYi5maXJlYmFzZWlvLmNvbSIsCiAgICAicHJvamVjdF9pZCI6ICJw
cm9qZWN0LTU1NjY3NmIzLWJiY2UtNGUwMi04Y2UiLAogICAgInN0b3JhZ2VfYnVja2V0IjogInBy
b2plY3QtNTU2Njc2YjMtYmJjZS00ZTAyLThjZS5maXJlYmFzZXN0b3JhZ2UuYXBwIgogIH0sCiAg
ImNsaWVudCI6IFsKICAgIHsKICAgICAgImNsaWVudF9pbmZvIjogewogICAgICAgICJtb2JpbGVz
ZGtfYXBwX2lkIjogIjE6MTA0MzY4OTQ4NTU4NTphbmRyb2lkOjZjY2QzOTM1M2JmYTI4MjM1Zjg4
YjAiLAogICAgICAgICJhbmRyb2lkX2NsaWVudF9pbmZvIjogewogICAgICAgICAgInBhY2thZ2Vf
bmFtZSI6ICJjb20uZW1lcmdlbnQuc3RyZWV0ZW1waXJldGVzdC54ZnZ5emQiCiAgICAgICAgfQog
ICAgICB9LAogICAgICAib2F1dGhfY2xpZW50IjogWwogICAgICAgIHsKICAgICAgICAgICJjbGll
bnRfaWQiOiAiMTA0MzY4OTQ4NTU4NS1jMmQ5dTRucTg0ZTducmkyaGZ1aTJjZzRzc3F1dDhnaC5h
cHBzLmdvb2dsZXVzZXJjb250ZW50LmNvbSIsCiAgICAgICAgICAiY2xpZW50X3R5cGUiOiAzCiAg
ICAgICAgfQogICAgICBdLAogICAgICAiYXBpX2tleSI6IFsKICAgICAgICB7CiAgICAgICAgICAi
Y3VycmVudF9rZXkiOiAiQUl6YVN5QmNGcXNqQ2J6Qlh2dXZxTG5NNnk3bDFYb1hXUnNNOWhJIgog
ICAgICAgIH0KICAgICAgXSwKICAgICAgInNlcnZpY2VzIjogewogICAgICAgICJhcHBpbnZpdGVf
c2VydmljZSI6IHsKICAgICAgICAgICJvdGhlcl9wbGF0Zm9ybV9vYXV0aF9jbGllbnQiOiBbCiAg
ICAgICAgICAgIHsKICAgICAgICAgICAgICAiY2xpZW50X2lkIjogIjEwNDM2ODk0ODU1ODUtYzJk
OXU0bnE4NGU3bnJpMmhmdWkyY2c0c3NxdXQ4Z2guYXBwcy5nb29nbGV1c2VyY29udGVudC5jb20i
LAogICAgICAgICAgICAgICJjbGllbnRfdHlwZSI6IDMKICAgICAgICAgICAgfQogICAgICAgICAg
XQogICAgICAgIH0KICAgICAgfQogICAgfQogIF0sCiAgImNvbmZpZ3VyYXRpb25fdmVyc2lvbiI6
ICIxIgp9"""

def main():
    if not APPJSON.exists():
        print("GOOGLE_SERVICES_WRONG_PROJECT"); return 1
    try:
        cfg = json.loads(APPJSON.read_text())
    except Exception as e:
        print(f"WARNING: app.json unreadable: {e}")
        print("GOOGLE_SERVICES_WRONG_PROJECT"); return 1
    expo = cfg.get("expo", cfg)
    android = expo.get("android", {}) if isinstance(expo, dict) else {}
    if android.get("package") != PACKAGE:
        print("GOOGLE_SERVICES_WRONG_PROJECT"); return 1

    warnings = []
    # verify embedded config before writing
    raw = base64.b64decode(GS_B64)
    gs = json.loads(raw)
    pkgs = [c.get("client_info", {}).get("android_client_info", {}).get("package_name")
            for c in gs.get("client", [])]
    if PACKAGE not in pkgs:
        print("WARNING: embedded google-services.json package mismatch, not writing it")
        warnings.append("package mismatch")
    else:
        if GS_PATH.exists() and GS_PATH.read_bytes() == raw:
            print("SKIP: frontend/google-services.json already installed")
        else:
            GS_PATH.write_bytes(raw)
            print("OK: wrote frontend/google-services.json")

    # app.json wiring (write even if anchors differ; JSON structure based)
    changed = False
    if not isinstance(expo, dict):
        warnings.append("expo key not an object"); expo = {}
    android = expo.setdefault("android", {})
    if android.get("googleServicesFile") != "./google-services.json":
        android["googleServicesFile"] = "./google-services.json"; changed = True
        print("OK: android.googleServicesFile set")
    else:
        print("SKIP: googleServicesFile already set")
    plugins = expo.setdefault("plugins", [])
    def has_plugin(name):
        return any(p == name or (isinstance(p, list) and p and p[0] == name) for p in plugins)
    if not has_plugin("expo-notifications"):
        plugins.append("expo-notifications"); changed = True
        print("OK: expo-notifications plugin added")
    else:
        print("SKIP: expo-notifications plugin present")
    perms = android.setdefault("permissions", [])
    if "android.permission.POST_NOTIFICATIONS" not in perms and "POST_NOTIFICATIONS" not in perms:
        perms.append("android.permission.POST_NOTIFICATIONS"); changed = True
        print("OK: POST_NOTIFICATIONS permission added")
    else:
        print("SKIP: POST_NOTIFICATIONS permission present")
    if changed:
        APPJSON.write_text(json.dumps(cfg, indent=2) + "\n")
        print("OK: app.json updated")
    for w in warnings:
        print(f"WARNING: {w}")
    print("GOOGLE_SERVICES_OK")
    return 0

if __name__ == "__main__":
    sys.exit(main())
