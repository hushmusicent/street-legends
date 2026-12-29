#!/usr/bin/env python3
"""Street Legends GPS v3: nearest place wins, search bar below cash.

Hush 2026-12-29: searched "taco bell" at 41.62464,-83.61659, route
went far NE though one is down the street; search bar covers cash.
- Backend: /api/nav/geocode asks Nominatim for up to 20 results in a
  bounded viewbox around the player, widening progressively
  (0.05 -> 0.2 -> 1.0 deg, then unbounded last resort), and returns
  the NEAREST by haversine distance, not the first result. Response
  shape unchanged ({ok, lat, lon, name} + distance_m).
- Frontend: navSearchBar top 86 -> 122, navErrorBar 126 -> 162, so
  the cash pill is fully visible above the bar. Route/zoom unchanged.

Run from /app (Street Legends project), then ONE Deploy (backend) and
full Expo Go reload (frontend bar). Marker: NAV_GPS_V3_OK. Idempotent.
"""
import re
import sys
from pathlib import Path

MARKER = "NAV_GPS_V3_OK"
FRONT = Path("frontend/components/GameMap.tsx")
BACK = Path("backend/server.py")
APPJSON = Path("frontend/app.json")

NEW_GEOCODE = '''def _nav_haversine_m(lat1, lon1, lat2, lon2):
    """Great-circle distance in meters between two lat/lon points."""
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371000.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


@api_router.get("/nav/geocode")
async def nav_geocode(
    q: str = Query(..., min_length=1, max_length=200),
    lat: float = Query(None),
    lon: float = Query(None),
):
    """Geocode via Nominatim, nearest result to the player wins.

    Returns {ok, lat, lon, name, distance_m}. With player lat/lon,
    search bounded viewboxes widening progressively and pick the
    nearest of all results seen (not Nominatim's first). Unbounded
    search is only a last resort, still nearest among returned.
    """
    if lat is None or lon is None:
        attempts = [{"q": q, "format": "json", "limit": 1}]
        stages = [(None, attempts[0])]
    else:
        stages = []
        for dlon, dlat in [(0.05, 0.04), (0.2, 0.15), (1.0, 0.75)]:
            viewbox = f"{lon - dlon},{lat + dlat},{lon + dlon},{lat - dlat}"
            # Smallest half-extent of this box in meters: once the best
            # result is closer than this, nothing outside can beat it.
            extent_m = min(
                _nav_haversine_m(lat, lon, lat + dlat, lon),
                _nav_haversine_m(lat, lon, lat, lon + dlon),
            )
            stages.append((extent_m, {"q": q, "format": "json", "limit": 20,
                                       "viewbox": viewbox, "bounded": 1}))
        stages.append((None, {"q": q, "format": "json", "limit": 20}))

    seen = {}
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            for extent_m, params in stages:
                r = await client.get(
                    NAV_NOMINATIM_URL,
                    params=params,
                    headers={"User-Agent": NAV_USER_AGENT},
                )
                r.raise_for_status()
                for item in r.json() or []:
                    try:
                        ilat = float(item["lat"])
                        ilon = float(item["lon"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    key = (round(ilat, 6), round(ilon, 6))
                    if key not in seen:
                        seen[key] = item
                if seen and lat is not None and extent_m is not None:
                    best_m = min(
                        _nav_haversine_m(lat, lon, float(i["lat"]), float(i["lon"]))
                        for i in seen.values()
                    )
                    if best_m <= extent_m:
                        break
                if seen and extent_m is None:
                    break
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=502, detail=f"Geocoder error: {e.response.status_code}")
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Geocoder unavailable: {e}")
    if not seen:
        raise HTTPException(status_code=404, detail="Address not found")
    if lat is None or lon is None:
        top = next(iter(seen.values()))
        return {"ok": True, "lat": float(top["lat"]), "lon": float(top["lon"]),
                "name": top.get("display_name", q), "distance_m": None}
    top = min(seen.values(),
              key=lambda i: _nav_haversine_m(lat, lon, float(i["lat"]), float(i["lon"])))
    dist_m = _nav_haversine_m(lat, lon, float(top["lat"]), float(top["lon"]))
    logger.info("nav_geocode %r -> %s (%.0f m from player)",
                q, top.get("display_name", q), dist_m)
    return {
        "ok": True,
        "lat": float(top["lat"]),
        "lon": float(top["lon"]),
        "name": top.get("display_name", q),
        "distance_m": round(dist_m, 1),
    }'''


def patch_backend(warnings):
    if not BACK.exists():
        warnings.append(f"{BACK} not found")
        return ""
    src = BACK.read_text()
    orig = src
    if "_nav_haversine_m" in src and "nearest result to the player wins" in src:
        print("SKIP: nearest-result geocode already present")
    else:
        pat = re.compile(
            r'@api_router\.get\("/nav/geocode"\).*?(?=\n\n@api_router\.get\("/nav/route"\))',
            re.DOTALL,
        )
        n = len(pat.findall(src))
        if n == 1:
            src = pat.sub(lambda m: NEW_GEOCODE, src, count=1)
            print("OK: geocode now returns nearest result to player")
        else:
            warnings.append(f"nav_geocode function anchor matched {n}x")
    if not re.search(r"^import math$", src, re.MULTILINE):
        src, n = re.subn(r"^(import \w+.*)$", r"\1\nimport math", src,
                         count=1, flags=re.MULTILINE)
        if n == 1:
            print("OK: added import math for haversine")
        else:
            src = "import math\n" + src
            print("OK: prepended import math for haversine")
    if src != orig:
        BACK.write_text(src)
    return src


def _move_top(src, style_name, old_top, new_top, warnings):
    pat = re.compile(
        r"(" + style_name + r": \{[^}]*?top: )" + str(old_top) + r"(,)",
        re.DOTALL,
    )
    src, n = pat.subn(r"\g<1>" + str(new_top) + r"\g<2>", src, count=1)
    if n == 1:
        print(f"OK: {style_name} top {old_top} -> {new_top}")
        return src
    already = re.compile(
        style_name + r": \{[^}]*?top: " + str(new_top) + r",", re.DOTALL)
    if already.search(src):
        print(f"SKIP: {style_name} already at top {new_top}")
    else:
        warnings.append(f"{style_name} top:{old_top} anchor not matched")
    return src


def patch_frontend(warnings):
    if not FRONT.exists():
        warnings.append(f"{FRONT} not found")
        return ""
    src = FRONT.read_text()
    orig = src
    src = _move_top(src, "navSearchBar", 86, 122, warnings)
    src = _move_top(src, "navErrorBar", 126, 162, warnings)
    if src != orig:
        FRONT.write_text(src)
    return src


def main():
    if not APPJSON.exists() or "com.emergent.streetempiretest.xfvyzd" not in APPJSON.read_text():
        print("NAV_GPS_V3_WRONG_PROJECT")
        sys.exit(1)
    warnings = []
    front = patch_frontend(warnings)
    back = patch_backend(warnings)
    checks = {
        "backend haversine nearest": "_nav_haversine_m" in back and "limit\": 20" in back,
        "backend progressive widening": "(0.05, 0.04), (0.2, 0.15), (1.0, 0.75)" in back,
        "backend response shape": '"ok": True' in back and '"distance_m"' in back,
        "search bar below cash (top 122)": bool(re.search(
            r"navSearchBar: \{[^}]*?top: 122,", front, re.DOTALL)),
        "error bar moved (top 162)": bool(re.search(
            r"navErrorBar: \{[^}]*?top: 162,", front, re.DOTALL)),
        "geocode sends lat/lon": "lat: center.latitude, lon: center.longitude" in front,
    }
    for name, ok in checks.items():
        print(("OK: " if ok else "FAIL: ") + name)
    for w in warnings:
        print("WARNING: " + w)
    if all(checks.values()) and not warnings:
        print(MARKER)
    else:
        print("NAV_GPS_V3_INCOMPLETE")
        sys.exit(1)


if __name__ == "__main__":
    main()
