#!/usr/bin/env python3
"""Street Legends GPS v2: no directions box, geocode near the player.

Hush 2026-12-28: "This direction box needs taken off. Do not zoom that
far out. Only zoom as far as the here to there."
- Frontend: removes the turn-by-turn steps panel (search bar stays small
  under the cash total), sends player center lat/lon with geocode.
  showRoute already fitBounds(route bounds, padding 40) - verified, kept.
- Backend: /api/nav/geocode accepts optional lat/lon; searches a
  viewbox around the player first (bounded=1), falls back to unbounded.

Run from /app (Street Legends project):
  cd /app && curl -sL "https://raw.githubusercontent.com/hushmusicent/street-legends/main/patch-nav-gps-v2.py" -o patch-nav-gps-v2.py && python3 patch-nav-gps-v2.py
Then one Deploy (backend) + fresh Android build (frontend).
Marker: NAV_GPS_V2_OK. Idempotent.
"""
import re
import sys
from pathlib import Path

MARKER = "NAV_GPS_V2_OK"
FRONT = Path("frontend/components/GameMap.tsx")
BACK = Path("backend/server.py")
APPJSON = Path("frontend/app.json")

NEW_GEOCODE = '''@api_router.get("/nav/geocode")
async def nav_geocode(
    q: str = Query(..., min_length=1, max_length=200),
    lat: float = Query(None),
    lon: float = Query(None),
):
    """Geocode an address via Nominatim. Returns {ok, lat, lon, name}.

    With player lat/lon, search a viewbox around the player first
    (bounded=1) so "2730 chestnut" near Toledo finds Toledo, not a
    same-named street states away. Falls back to an unbounded search.
    """
    attempts = []
    if lat is not None and lon is not None:
        viewbox = f"{lon - 0.6},{lat + 0.45},{lon + 0.6},{lat - 0.45}"
        attempts.append({"q": q, "format": "json", "limit": 1,
                         "viewbox": viewbox, "bounded": 1})
    attempts.append({"q": q, "format": "json", "limit": 1})
    results = []
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            for params in attempts:
                r = await client.get(
                    NAV_NOMINATIM_URL,
                    params=params,
                    headers={"User-Agent": NAV_USER_AGENT},
                )
                r.raise_for_status()
                results = r.json()
                if results:
                    break
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=502, detail=f"Geocoder error: {e.response.status_code}")
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Geocoder unavailable: {e}")
    if not results:
        raise HTTPException(status_code=404, detail="Address not found")
    top = results[0]
    return {
        "ok": True,
        "lat": float(top["lat"]),
        "lon": float(top["lon"]),
        "name": top.get("display_name", q),
    }'''


def patch_frontend(warnings):
    if not FRONT.exists():
        warnings.append(f"{FRONT} not found")
        return ""
    src = FRONT.read_text()
    orig = src

    # 1. Remove steps panel JSX
    panel = re.compile(
        r"      \{navRoute \? \(\n        <View style=\{styles\.navStepsPanel\}>.*?\n      \) : null\}\n",
        re.DOTALL,
    )
    n = len(panel.findall(src))
    if n:
        src = panel.sub("", src)
        print(f"OK: directions steps panel removed ({n}x)")
    elif "styles.navStepsPanel" not in src:
        print("SKIP: directions steps panel already gone")
    else:
        warnings.append("steps panel JSX anchor not matched")

    # 2. Remove now-unused steps styles (cleanly anchored blocks)
    removed = 0
    for name in ["navStepsPanel", "navStepsHeader", "navStepsTitle",
                 "navStepsMeta", "navStepsList", "navStepRow",
                 "navStepNum", "navStepText", "navStepDist"]:
        pat = re.compile(r"  " + name + r": \{.*?\n  \},\n", re.DOTALL)
        src, c = pat.subn("", src)
        removed += c
    print(f"OK: unused steps styles removed ({removed} blocks)")

    # 3. Geocode sends player center
    old = "api.get('/nav/geocode', { params: { q } })"
    new = ("api.get('/nav/geocode', { params: { q, "
           "lat: center.latitude, lon: center.longitude } })")
    if new in src:
        print("SKIP: geocode already sends player lat/lon")
    elif src.count(old) == 1:
        src = src.replace(old, new, 1)
        print("OK: geocode now sends player lat/lon")
    else:
        warnings.append(f"geocode call anchor matched {src.count(old)}x")

    # 4. fitBounds: route bounds + padding only
    if "map.fitBounds(routeLine.getBounds(), { padding: [40, 40] })" in src:
        print("OK: fitBounds already fits route only with padding 40")
    elif "map.fitBounds(routeLine.getBounds())" in src:
        src = src.replace("map.fitBounds(routeLine.getBounds())",
                          "map.fitBounds(routeLine.getBounds(), { padding: [40, 40] })")
        print("OK: fitBounds padding added")
    else:
        warnings.append("fitBounds call not found")

    if src != orig:
        FRONT.write_text(src)
    return src


def patch_backend(warnings):
    if not BACK.exists():
        warnings.append(f"{BACK} not found")
        return ""
    src = BACK.read_text()
    orig = src
    if '"bounded": 1' in src and "viewbox" in src:
        print("SKIP: geocode viewbox already present")
    else:
        pat = re.compile(
            r'@api_router\.get\("/nav/geocode"\).*?(?=\n\n@api_router\.get\("/nav/route"\))',
            re.DOTALL,
        )
        n = len(pat.findall(src))
        if n == 1:
            src = pat.sub(lambda m: NEW_GEOCODE, src, count=1)
            print("OK: geocode endpoint now searches near player first")
        else:
            warnings.append(f"nav_geocode function anchor matched {n}x")
    if src != orig:
        BACK.write_text(src)
    return src


def main():
    if not APPJSON.exists() or "com.emergent.streetempiretest.xfvyzd" not in APPJSON.read_text():
        print("NAV_GPS_V2_WRONG_PROJECT")
        sys.exit(1)
    warnings = []
    front = patch_frontend(warnings)
    back = patch_backend(warnings)
    checks = {
        "steps panel JSX absent": "styles.navStepsPanel" not in front,
        "geocode sends lat/lon": "lat: center.latitude, lon: center.longitude" in front,
        "fitBounds route+padding": "map.fitBounds(routeLine.getBounds(), { padding: [40, 40] })" in front,
        "search bar small untouched": "top: 86" in front and "width: 190" in front,
        "backend viewbox bounded": "viewbox" in back and '"bounded": 1' in back,
        "backend fallback kept": back.count('"format": "json"') >= 2,
    }
    for name, ok in checks.items():
        print(("OK: " if ok else "FAIL: ") + name)
    for w in warnings:
        print("WARNING: " + w)
    if all(checks.values()) and not warnings:
        print(MARKER)
    else:
        print("NAV_GPS_V2_INCOMPLETE")
        sys.exit(1)


if __name__ == "__main__":
    main()
