#!/usr/bin/env python3
"""Street Legends GPS v4: geocode never 502s, fallback chain.

Hush 2026-12-29: after v3, search showed "Directions unavailable"
(search bar/cash fix landed). Prod probe: /api/nav/route 200 but
/api/nav/geocode?q=taco bell&lat=..&lon=.. returned 502 HTML
repeatedly, while Nominatim direct works and nearest Taco Bell is
68 m away. v3 raised HTTPException 502 on any Nominatim error
(likely prod IP/UA rejected 403/429, or constants missing live).

v4 backend only:
- Self-heal NAV_NOMINATIM_URL / NAV_USER_AGENT / NAV_OVERPASS_URL /
  NAV_PHOTON_URL constants and math/httpx/re imports if missing.
- NEVER 502 on upstream failure. Chain: Nominatim (bounded stages
  as v3) -> Photon (photon.komoot.io, lat/lon biased) -> Overpass
  name search around player (15 km); category words also Overpass
  amenities (5 km, widen 15 km) as v3. Each source try/except
  logged, continue to next; merge/dedupe/sort nearest, up to 6,
  same response shape plus "source" naming contributing services.
  Only 404 if every source returns nothing.
- Proper UA with contact + Accept-Language en, per-source
  timeout <= 8 s.

Run from /app (Street Legends project), then ONE Deploy.
Expo Go reload not needed (backend only). Marker: NAV_GPS_V4_OK.
Idempotent.
"""
import re
import sys
from pathlib import Path

MARKER = "NAV_GPS_V4_OK"
BACK = Path("backend/server.py")
APPJSON = Path("frontend/app.json")

NEW_GEOCODE = '''# NAV_GPS_V4: geocode fallback chain, never 502 on upstream failure.
NAV_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NAV_PHOTON_URL = "https://photon.komoot.io/api/"
NAV_OVERPASS_URL = "https://overpass-api.de/api/interpreter"
NAV_USER_AGENT = "StreetLegends/1.0 (contact: hushmusicent419@gmail.com)"
NAV_HEADERS = {"User-Agent": NAV_USER_AGENT, "Accept-Language": "en"}
NAV_CATEGORY_AMENITIES = {
    "restaurant": ["restaurant", "fast_food"],
    "restaurants": ["restaurant", "fast_food"],
    "food": ["restaurant", "fast_food", "cafe"],
    "fast food": ["fast_food"],
    "gas station": ["fuel"],
    "gas": ["fuel"],
    "fuel": ["fuel"],
    "grocery": ["supermarket", "convenience"],
    "groceries": ["supermarket", "convenience"],
    "store": ["supermarket", "convenience", "department_store"],
    "pharmacy": ["pharmacy"],
    "drug store": ["pharmacy"],
    "hotel": ["hotel"],
    "motel": ["motel", "hotel"],
    "park": ["park"],
    "bar": ["bar", "pub"],
    "coffee": ["cafe"],
    "cafe": ["cafe"],
    "bank": ["bank"],
    "atm": ["atm"],
    "hospital": ["hospital"],
    "gym": ["gym", "fitness_centre"],
    "church": ["place_of_worship"],
    "school": ["school"],
    "parking": ["parking"],
    "car wash": ["car_wash"],
    "liquor store": ["alcohol"],
    "liquor": ["alcohol"],
}


def _nav_haversine_m(lat1, lon1, lat2, lon2):
    """Great-circle distance in meters between two lat/lon points."""
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371000.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def _nav_result(name, address, ilat, ilon, lat, lon):
    if lat is None or lon is None:
        return {"name": name, "address": address, "lat": ilat, "lon": ilon,
                "distance_m": None, "distance_mi": None}
    dist_m = _nav_haversine_m(lat, lon, ilat, ilon)
    return {
        "name": name,
        "address": address,
        "lat": ilat,
        "lon": ilon,
        "distance_m": round(dist_m, 1),
        "distance_mi": round(dist_m / 1609.344, 2),
    }


def _nav_merge_results(existing, new_items):
    """Merge result dicts, dedupe same name within ~150 m."""
    added = 0
    for item in new_items:
        dupe = False
        for old in existing:
            if old["name"].strip().lower() == item["name"].strip().lower() and \\
                    _nav_haversine_m(old["lat"], old["lon"], item["lat"], item["lon"]) < 150:
                dupe = True
                break
        if not dupe:
            existing.append(item)
            added += 1
    return added


def _nav_sort(results, lat, lon):
    if lat is not None and lon is not None:
        results.sort(key=lambda i: i["distance_m"])


async def _nav_nominatim(client, q, lat, lon):
    """Bounded stages around player, widening; nearest options."""
    if lat is None or lon is None:
        stages = [(None, {"q": q, "format": "json", "limit": 6,
                           "addressdetails": 1, "namedetails": 1})]
    else:
        stages = []
        for dlon, dlat in [(0.06, 0.045), (0.18, 0.135), (0.6, 0.45)]:
            viewbox = f"{lon - dlon},{lat + dlat},{lon + dlon},{lat - dlat}"
            extent_m = min(
                _nav_haversine_m(lat, lon, lat + dlat, lon),
                _nav_haversine_m(lat, lon, lat, lon + dlon),
            )
            stages.append((extent_m, {"q": q, "format": "json", "limit": 20,
                                       "addressdetails": 1, "namedetails": 1,
                                       "viewbox": viewbox, "bounded": 1}))
        stages.append((None, {"q": q, "format": "json", "limit": 20,
                               "addressdetails": 1, "namedetails": 1}))
    results = []
    for extent_m, params in stages:
        r = await client.get(NAV_NOMINATIM_URL, params=params,
                             headers=NAV_HEADERS, timeout=8)
        r.raise_for_status()
        fresh = []
        for item in r.json() or []:
            try:
                ilat = float(item["lat"])
                ilon = float(item["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            display = item.get("display_name", q)
            name = (item.get("name") or
                    (item.get("namedetails") or {}).get("name") or
                    display.split(",")[0]).strip()
            addr = item.get("address") or {}
            street = " ".join(x for x in [addr.get("house_number", ""),
                                          addr.get("road", "")] if x).strip()
            city = addr.get("city") or addr.get("town") or addr.get("village") or ""
            address = ", ".join(x for x in [street, city] if x) or \\
                ", ".join(display.split(",")[1:3]).strip()
            fresh.append(_nav_result(name, address, ilat, ilon, lat, lon))
        _nav_merge_results(results, fresh)
        _nav_sort(results, lat, lon)
        if lat is not None:
            if len(results) >= 6 and extent_m is not None and \\
                    results[5]["distance_m"] <= extent_m:
                break
            if extent_m is None:
                break
        elif results:
            break
    return results


async def _nav_photon(client, q, lat, lon):
    """Photon (Komoot) place search, biased to player lat/lon."""
    params = {"q": q, "limit": 20, "lang": "en"}
    if lat is not None and lon is not None:
        params["lat"] = lat
        params["lon"] = lon
    r = await client.get(NAV_PHOTON_URL, params=params,
                         headers=NAV_HEADERS, timeout=8)
    r.raise_for_status()
    out = []
    for feat in (r.json() or {}).get("features", []):
        coords = (feat.get("geometry") or {}).get("coordinates") or []
        if len(coords) != 2:
            continue
        try:
            ilon = float(coords[0])
            ilat = float(coords[1])
        except (TypeError, ValueError):
            continue
        props = feat.get("properties") or {}
        street = " ".join(x for x in [str(props.get("housenumber", "")),
                                      props.get("street", "")] if x).strip()
        name = (props.get("name") or street or q).strip()
        address = ", ".join(x for x in [street, props.get("city", ""),
                                        props.get("state", "")] if x)
        out.append(_nav_result(name, address, ilat, ilon, lat, lon))
    _nav_sort(out, lat, lon)
    return out


def _nav_overpass_parse(payload, lat, lon):
    out = []
    for el in (payload or {}).get("elements", []):
        tags = el.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        ilat = el.get("lat")
        ilon = el.get("lon")
        if ilat is None and el.get("center"):
            ilat = el["center"].get("lat")
            ilon = el["center"].get("lon")
        if ilat is None or ilon is None:
            continue
        street = " ".join(x for x in [tags.get("addr:housenumber", ""),
                                      tags.get("addr:street", "")] if x).strip()
        address = ", ".join(x for x in [street, tags.get("addr:city", "")] if x)
        out.append(_nav_result(name, address, float(ilat), float(ilon), lat, lon))
    _nav_sort(out, lat, lon)
    return out


async def _nav_overpass(client, query, lat, lon):
    r = await client.post(NAV_OVERPASS_URL, data={"data": query},
                          headers=NAV_HEADERS, timeout=8)
    r.raise_for_status()
    return _nav_overpass_parse(r.json(), lat, lon)


async def _nav_overpass_category(client, amenities, lat, lon, radius_m):
    """Nearby named amenities from Overpass, as result dicts."""
    amenity_re = "|".join(amenities)
    query = (
        "[out:json][timeout:8];("
        f'nwr["amenity"~"^({amenity_re})$"]["name"](around:{radius_m},{lat},{lon});'
        ");out center 40;"
    )
    return await _nav_overpass(client, query, lat, lon)


async def _nav_overpass_name(client, q, lat, lon, radius_m=15000):
    """Named places matching the search text around the player."""
    safe = re.sub(r"[^A-Za-z0-9 ]+", " ", q).strip()
    safe = re.sub(r"\\s+", " ", safe)
    if not safe:
        return []
    query = (
        "[out:json][timeout:8];("
        f'nwr["name"~"{safe}",i](around:{radius_m},{lat},{lon});'
        ");out center 40;"
    )
    return await _nav_overpass(client, query, lat, lon)


@api_router.get("/nav/geocode")
async def nav_geocode(
    q: str = Query(..., min_length=1, max_length=200),
    lat: float = Query(None),
    lon: float = Query(None),
):
    """Nearest options for a place/category search near the player.

    Fallback chain Nominatim -> Photon -> Overpass name search
    (category words also Overpass amenities). Never 502s on an
    upstream failure; 404 only if every source returns nothing.
    Returns {ok, lat, lon, name, distance_m, source, results:[...]}
    with up to 6 options sorted nearest first.
    """
    amenities = NAV_CATEGORY_AMENITIES.get(q.strip().lower(), [])
    results = []
    sources = []
    async with httpx.AsyncClient(timeout=8) as client:
        try:
            found = await _nav_nominatim(client, q, lat, lon)
            if _nav_merge_results(results, found):
                sources.append("nominatim")
        except Exception as e:
            logger.warning("nav nominatim failed for %r: %s", q, e)
        _nav_sort(results, lat, lon)
        if len(results) < 3:
            try:
                found = await _nav_photon(client, q, lat, lon)
                if _nav_merge_results(results, found):
                    sources.append("photon")
            except Exception as e:
                logger.warning("nav photon failed for %r: %s", q, e)
            _nav_sort(results, lat, lon)
        if amenities and lat is not None and lon is not None:
            try:
                found = await _nav_overpass_category(
                    client, amenities, lat, lon, 5000)
                if _nav_merge_results(results, found):
                    sources.append("overpass")
                if len(results) < 3:
                    found = await _nav_overpass_category(
                        client, amenities, lat, lon, 15000)
                    if _nav_merge_results(results, found) and \\
                            "overpass" not in sources:
                        sources.append("overpass")
            except Exception as e:
                logger.warning("nav overpass category failed for %r: %s", q, e)
            _nav_sort(results, lat, lon)
        if len(results) < 3 and not amenities and \\
                lat is not None and lon is not None:
            try:
                found = await _nav_overpass_name(client, q, lat, lon)
                if _nav_merge_results(results, found) and \\
                        "overpass" not in sources:
                    sources.append("overpass")
            except Exception as e:
                logger.warning("nav overpass name failed for %r: %s", q, e)
            _nav_sort(results, lat, lon)
    if not results:
        raise HTTPException(status_code=404, detail="Address not found")
    results = results[:6]
    top = results[0]
    logger.info("nav_geocode %r -> %d options via %s, nearest %s (%s m)",
                q, len(results), "+".join(sources) or "none",
                top["name"], top["distance_m"])
    return {
        "ok": True,
        "lat": top["lat"],
        "lon": top["lon"],
        "name": top["name"],
        "distance_m": top["distance_m"],
        "source": "+".join(sources),
        "results": results,
    }'''


def _ensure_import(src, module, warnings):
    if re.search(r"^import " + module + r"(\s|$)", src, re.MULTILINE) or \
            re.search(r"^from " + module + r" import", src, re.MULTILINE):
        print(f"SKIP: import {module} already present")
        return src
    src, n = re.subn(r"^(import \w+.*)$", r"\1\nimport " + module, src,
                     count=1, flags=re.MULTILINE)
    if n == 1:
        print(f"OK: added import {module}")
    else:
        src = f"import {module}\n" + src
        print(f"OK: prepended import {module}")
    return src


def patch_backend(warnings):
    if not BACK.exists():
        warnings.append(f"{BACK} not found")
        return ""
    src = BACK.read_text()
    orig = src
    if "NAV_GPS_V4" in src and "_nav_photon" in src:
        print("SKIP: v4 geocode fallback chain already present")
    else:
        pat = re.compile(
            r"(?:NAV_CATEGORY_AMENITIES = \{.*?\n\}\n)?"
            r"(?:NAV_OVERPASS_URL = .*\n)?"
            r"(?:def _nav_haversine_m.*?)?"
            r'@api_router\.get\("/nav/geocode"\).*?'
            r'(?=\n\n@api_router\.get\("/nav/route"\))',
            re.DOTALL,
        )
        n = len(pat.findall(src))
        if n == 1:
            src = pat.sub(lambda m: NEW_GEOCODE, src, count=1)
            print("OK: geocode fallback chain installed (nominatim/photon/overpass)")
        else:
            warnings.append(f"nav_geocode function anchor matched {n}x")
    for module in ("math", "httpx", "re"):
        src = _ensure_import(src, module, warnings)
    if src != orig:
        BACK.write_text(src)
    return src


def main():
    if not APPJSON.exists() or "com.emergent.streetempiretest.xfvyzd" not in APPJSON.read_text():
        print("NAV_GPS_V4_WRONG_PROJECT")
        sys.exit(1)
    warnings = []
    back = patch_backend(warnings)
    checks = {
        "v4 block present": "NAV_GPS_V4" in back and "_nav_photon" in back,
        "constants defined": all(c in back for c in (
            "NAV_NOMINATIM_URL =", "NAV_PHOTON_URL =",
            "NAV_OVERPASS_URL =", "NAV_USER_AGENT =")),
        "imports present": all(
            re.search(r"^import " + m + r"(\s|$)", back, re.MULTILINE)
            for m in ("math", "httpx", "re")),
        "no 502 raise in geocode": "status_code=502" not in back.split(
            '"/nav/geocode"')[-1].split('"/nav/route"')[0]
        if '"/nav/geocode"' in back else False,
        "fallback chain": "_nav_overpass_name" in back
        and "_nav_overpass_category" in back
        and '"source": "+".join(sources)' in back,
        "options list shape": '"results": results' in back and "results[:6]" in back,
    }
    for name, ok in checks.items():
        print(("OK: " if ok else "FAIL: ") + name)
    for w in warnings:
        print("WARNING: " + w)
    if all(checks.values()) and not warnings:
        print(MARKER)
    else:
        print("NAV_GPS_V4_INCOMPLETE")
        sys.exit(1)


if __name__ == "__main__":
    main()
