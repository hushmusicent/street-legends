#!/usr/bin/env python3
"""Street Legends push Firebase init v2: committed bare android folder.
Emergent builds from frontend/android directly; config plugins and
googleServicesFile never run. Wire google-services into gradle directly:
copy google-services.json to android/app/, classpath in root build.gradle,
apply plugin in app/build.gradle. Idempotent."""
import json, os, re, shutil, sys

APP = os.environ.get("APP_ROOT", "/app")
PKG = "com.emergent.streetempiretest.xfvyzd"
CLASSPATH = "com.google.gms:google-services:4.4.2"
PLUGIN = "com.google.gms.google-services"

def read(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f: return f.read()
    except OSError: return None

def write(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f: f.write(s)

# --- identity check, write nothing on mismatch ---
identity = ""
for p in [f"{APP}/frontend/app.json", f"{APP}/app.json",
          f"{APP}/frontend/android/app/build.gradle", f"{APP}/android/app/build.gradle",
          f"{APP}/frontend/google-services.json", f"{APP}/google-services.json"]:
    t = read(p)
    if t: identity += t
if PKG not in identity:
    print("PUSH_FIREBASE_INIT_V2_WRONG_PROJECT"); sys.exit(1)
print("OK identity", PKG)

# --- source google-services.json ---
src = None
for p in [f"{APP}/frontend/google-services.json", f"{APP}/google-services.json",
          f"{APP}/frontend/android/app/google-services.json", f"{APP}/android/app/google-services.json"]:
    t = read(p)
    if t and PKG in t:
        src = p; break
if not src:
    print("WARNING google-services.json with matching package not found - run patch-google-services-v1.py first, then re-run this")
else:
    print("OK google-services source", src)

roots = [r for r in [f"{APP}/frontend/android", f"{APP}/android"]
         if os.path.isfile(f"{r}/app/build.gradle")]
if not roots:
    print("WARNING no android root with app/build.gradle found under", APP)

def patch_root_gradle(path):
    t = read(path)
    if t is None:
        print("WARNING missing", path); return
    if "com.google.gms:google-services" in t:
        print("SKIP classpath already in", path)
    else:
        line = f"        classpath '{CLASSPATH}'\n"
        m = re.search(r"^([ \t]*)classpath[ \t]*\(?[ \t]*['\"][^'\"]+['\"].*\n", t, re.M)
        if m:
            indent = m.group(1)
            t = t[:m.end()] + f"{indent}classpath '{CLASSPATH}'\n" + t[m.end():]
            print("OK classpath added after existing classpath in", path)
        else:
            m = re.search(r"buildscript\s*\{.*?dependencies\s*\{\n", t, re.S)
            if m:
                t = t[:m.end()] + line + t[m.end():]
                print("OK classpath added in buildscript dependencies in", path)
            else:
                t = ("buildscript {\n    dependencies {\n" + line + "    }\n}\n\n") + t
                print("WARNING no buildscript dependencies anchor; prepended buildscript block in", path)
        write(path, t)
    for ln in (read(path) or "").splitlines():
        if "google-services" in ln: print("GREP", path + ":", ln.strip())

def patch_app_gradle(path):
    t = read(path)
    if t is None:
        print("WARNING missing", path); return
    if PLUGIN in t:
        print("SKIP plugin already in", path)
    else:
        m = re.search(r"^([ \t]*)id[ \t]+['\"]com\.android\.application['\"].*\n", t, re.M)
        if m:
            t = t[:m.end()] + f"{m.group(1)}id '{PLUGIN}'\n" + t[m.end():]
            print("OK plugin id added in plugins block in", path)
        else:
            m = re.search(r"^apply plugin:[ \t]*['\"]com\.android\.application['\"].*\n", t, re.M)
            if m:
                t = t[:m.end()] + f"apply plugin: '{PLUGIN}'\n" + t[m.end():]
                print("OK apply plugin added after com.android.application in", path)
            else:
                m = re.search(r"plugins\s*\{\n", t)
                if m:
                    t = t[:m.end()] + f"    id '{PLUGIN}'\n" + t[m.end():]
                    print("WARNING no com.android.application anchor; plugin id added at plugins block top in", path)
                else:
                    t = t.rstrip() + f"\n\napply plugin: '{PLUGIN}'\n"
                    print("WARNING no plugin anchors; apply plugin appended at end of", path)
        write(path, t)
    for ln in (read(path) or "").splitlines():
        if "google-services" in ln: print("GREP", path + ":", ln.strip())

for root in roots:
    print("OK android root", root)
    if src:
        dst = f"{root}/app/google-services.json"
        if os.path.abspath(src) == os.path.abspath(dst):
            print("SKIP google-services.json already at", dst)
        else:
            shutil.copyfile(src, dst)
            print("OK copied google-services.json ->", dst)
        chk = read(dst) or ""
        print("OK package in", dst, PKG in chk)
    patch_root_gradle(f"{root}/build.gradle")
    patch_app_gradle(f"{root}/app/build.gradle")

print("PUSH_FIREBASE_INIT_V2_OK")
