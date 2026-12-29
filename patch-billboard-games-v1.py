#!/usr/bin/env python3
"""Street Legends: Hush Music games on the billboards.

Adds 4 game slides (Hand / Board / Show / Paper Games) to the
existing 30s billboard rotation (logo -> King album -> ASIS),
making 7 slides: 0 logo, 1 King album, 2 ASIS, 3 Hand, 4 Board,
5 Show, 6 Paper. Game slide tap popup: PLAY FREE button ->
https://hushmusicent.com/apps. Existing slide tap behavior
unchanged. Frontend only, no Deploy. Idempotent.
"""
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/app")
INDEX = ROOT / "frontend" / "app" / "(tabs)" / "index.tsx"
GAMEMAP = ROOT / "frontend" / "components" / "GameMap.tsx"
APPJSON = ROOT / "frontend" / "app.json"
BASE = "https://raw.githubusercontent.com/hushmusicent/street-legends/main/frontend/assets"
GAMES = [
    ("HAND", "hand", "Hush Music Hand Games"),
    ("BOARD", "board", "Hush Music Board Games"),
    ("SHOW", "show", "Hush Music Show Games"),
    ("PAPER", "paper", "Hush Music Paper Games"),
]
warnings = []

V3_PICKER = """            const adIdx = billboardAdNow();
            const adUri = adIdx === 2 ? ASIS_AD : adIdx === 1 ? ALBUM_AD : BILLBOARD_AD;
            const adTitle = adIdx === 2 ? 'ASIS - Real As It Gets' : adIdx === 1 ? 'King Veno - The Calvin Thomas King Album' : 'Hush Music Ent.';
            const adLink = adIdx === 2 ? 'https://ditto.fm/real-as-it-gets' : adIdx === 1 ? 'https://ditto.fm/the-calvin-thomas-king-album' : 'https://www.hushmusicent.com';
            const adButton = adIdx === 0 ? 'VISIT SITE' : 'LISTEN NOW';
            const adAspect = adIdx === 0 ? 3 / 2 : 1;"""

GAMES_PICKER = """            const adIdx = billboardAdNow();
            const GAME_ADS = [HAND_AD, BOARD_AD, SHOW_AD, PAPER_AD];
            const GAME_TITLES = ['Hush Music Hand Games', 'Hush Music Board Games', 'Hush Music Show Games', 'Hush Music Paper Games'];
            const adUri = adIdx >= 3 ? GAME_ADS[adIdx - 3] : adIdx === 2 ? ASIS_AD : adIdx === 1 ? ALBUM_AD : BILLBOARD_AD;
            const adTitle = adIdx >= 3 ? GAME_TITLES[adIdx - 3] : adIdx === 2 ? 'ASIS - Real As It Gets' : adIdx === 1 ? 'King Veno - The Calvin Thomas King Album' : 'Hush Music Ent.';
            const adLink = adIdx >= 3 ? 'https://hushmusicent.com/apps' : adIdx === 2 ? 'https://ditto.fm/real-as-it-gets' : adIdx === 1 ? 'https://ditto.fm/the-calvin-thomas-king-album' : 'https://www.hushmusicent.com';
            const adButton = adIdx >= 3 ? 'PLAY FREE' : adIdx === 0 ? 'VISIT SITE' : 'LISTEN NOW';
            const adAspect = (adIdx === 1 || adIdx === 2) ? 1 : 3 / 2;"""

V3_THUMB_FN = """    var billboardThumbNow = function () {
      var idx = Math.floor(Date.now() / 30000) % 3;
      return idx === 2 ? ASIS_THUMB : idx === 1 ? ALBUM_THUMB : BILLBOARD_THUMB;
    };"""

GAMES_THUMB_FN = """    var billboardThumbNow = function () {
      var idx = Math.floor(Date.now() / 30000) % 7;
      var gameThumbs = [HAND_THUMB, BOARD_THUMB, SHOW_THUMB, PAPER_THUMB];
      return idx >= 3 ? gameThumbs[idx - 3] : idx === 2 ? ASIS_THUMB : idx === 1 ? ALBUM_THUMB : BILLBOARD_THUMB;
    };"""


def fetch_b64(url, label):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read().decode("utf-8").strip()
    if len(data) < 1000 or "<" in data[:50]:
        raise ValueError("%s download looks wrong (len %d)" % (label, len(data)))
    return data


def insert_after_prefix(src, prefix, insert_text, label):
    lines = src.split("\n")
    for i, line in enumerate(lines):
        if line.startswith(prefix):
            lines.insert(i + 1, insert_text)
            return "\n".join(lines), True
    warnings.append("%s anchor not found: %s" % (label, prefix[:60]))
    return src, False


def main():
    # Identity check first: write nothing in the wrong project.
    try:
        appjson = APPJSON.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        appjson = ""
    if "com.emergent.streetempiretest.xfvyzd" not in appjson:
        print("BILLBOARD_GAMES_WRONG_PROJECT")
        sys.exit(1)

    # ---- index.tsx (popup) ----
    if INDEX.exists():
        src = INDEX.read_text(encoding="utf-8", errors="ignore")
        orig = src
        for const, slug, _title in GAMES:
            if ("const %s_AD" % const) not in src:
                try:
                    b64 = fetch_b64("%s/billboard-game-%s.jpg.b64.txt" % (BASE, slug), slug)
                except Exception as e:
                    warnings.append("download %s slide failed: %s" % (slug, e))
                    continue
                anchor = 'const ASIS_AD = "data:image/jpeg;base64,'
                if anchor not in src:
                    anchor = 'const ALBUM_AD = "data:image/jpeg;base64,'
                src, _ = insert_after_prefix(
                    src, anchor,
                    'const %s_AD = "data:image/jpeg;base64,%s";' % (const, b64),
                    "index.tsx %s_AD" % const)
            else:
                print("SKIP: %s_AD already present" % const)
        # Rotation helper mod 3 -> mod 7 (whitespace tolerant).
        if "billboardAdNow" in src:
            src, n = re.subn(r"(billboardAdNow\s*=\s*\(\)\s*=>\s*Math\.floor\(Date\.now\(\)\s*/\s*30000\)\s*%\s*)3\b",
                             r"\g<1>7", src, count=1)
            if n:
                print("OK: billboardAdNow rotation now 7 slides")
            elif "% 7" in src:
                print("SKIP: billboardAdNow already mod 7")
            else:
                warnings.append("billboardAdNow mod-3 anchor not matched")
        else:
            warnings.append("billboardAdNow helper not found in index.tsx")
        # Popup picker.
        if GAMES_PICKER in src:
            print("SKIP: games popup picker already present")
        elif V3_PICKER in src:
            src = src.replace(V3_PICKER, GAMES_PICKER, 1)
            print("OK: popup picker now includes 4 games")
        else:
            warnings.append("billboard popup picker anchor not found in index.tsx")
        if src != orig:
            INDEX.write_text(src, encoding="utf-8")
            print("OK: index.tsx written")
    else:
        warnings.append("index.tsx not found: %s" % INDEX)

    # ---- GameMap.tsx (marker thumbs) ----
    if GAMEMAP.exists():
        gsrc = GAMEMAP.read_text(encoding="utf-8", errors="ignore")
        gorig = gsrc
        for const, slug, _title in GAMES:
            if ("var %s_THUMB" % const) not in gsrc:
                try:
                    b64 = fetch_b64("%s/billboard-game-%s-thumb.jpg.b64.txt" % (BASE, slug), slug + " thumb")
                except Exception as e:
                    warnings.append("download %s thumb failed: %s" % (slug, e))
                    continue
                anchor = '    var ASIS_THUMB = "data:image/jpeg;base64,'
                if anchor not in gsrc:
                    anchor = '    var ALBUM_THUMB = "data:image/jpeg;base64,'
                gsrc, _ = insert_after_prefix(
                    gsrc, anchor,
                    '    var %s_THUMB = "data:image/jpeg;base64,%s";' % (const, b64),
                    "GameMap.tsx %s_THUMB" % const)
            else:
                print("SKIP: %s_THUMB already present" % const)
        if GAMES_THUMB_FN in gsrc:
            print("SKIP: games thumb picker already present")
        elif V3_THUMB_FN in gsrc:
            gsrc = gsrc.replace(V3_THUMB_FN, GAMES_THUMB_FN, 1)
            print("OK: billboardThumbNow rotation now 7 slides")
        else:
            gsrc2, n = re.subn(r"(billboardThumbNow[\s\S]{0,200}?%\s*)3(\s*;)",
                               r"\g<1>7\g<2>", gsrc, count=1)
            if n:
                gsrc = gsrc2
                warnings.append("thumb picker exact anchor missed; mod changed to 7 only, game thumbs may not show")
            else:
                warnings.append("billboardThumbNow anchor not found in GameMap.tsx")
        if gsrc != gorig:
            GAMEMAP.write_text(gsrc, encoding="utf-8")
            print("OK: GameMap.tsx written")
    else:
        warnings.append("GameMap.tsx not found: %s" % GAMEMAP)

    # ---- verify ----
    checks = []
    try:
        src = INDEX.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        src = ""
    try:
        gsrc = GAMEMAP.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        gsrc = ""
    for const, _slug, title in GAMES:
        checks.append(("%s_AD const" % const, ("const %s_AD" % const) in src))
        checks.append(("%s_THUMB var" % const, ("var %s_THUMB" % const) in gsrc))
        checks.append(("%s title" % const, title in src))
    checks.append(("popup games link", "https://hushmusicent.com/apps" in src))
    checks.append(("popup PLAY FREE", "'PLAY FREE'" in src))
    checks.append(("index mod 7", bool(re.search(r"billboardAdNow[\s\S]{0,120}?%\s*7\b", src))))
    checks.append(("gamemap mod 7", bool(re.search(r"billboardThumbNow[\s\S]{0,200}?%\s*7\b", gsrc))))
    checks.append(("gamemap game thumbs wired", "gameThumbs[idx - 3]" in gsrc))
    for label, ok in checks:
        print(("OK: " if ok else "MISSING: ") + label)
    for w in warnings:
        print("WARNING: " + w)
    if all(ok for _l, ok in checks):
        print("BILLBOARD_GAMES_OK")
    else:
        print("BILLBOARD_GAMES_INCOMPLETE")


if __name__ == "__main__":
    main()
