#!/usr/bin/env python3
"""Street Legends GPS v3: nearest options list, bar below cash.

Hush 2026-12-29: "taco bell" routed far NE though one is down the
street; search bar covers cash; "It should give a few options of
Taco Bell or if I put restaurants it should give suggestions of
restaurants near me".
- Backend: /api/nav/geocode returns up to 6 nearest options sorted
  by distance ({ok, lat, lon, name, distance_m} = nearest, plus
  results:[{name, address, lat, lon, distance_m, distance_mi}]).
  Nominatim bounded viewbox around player (~5km, widen 15km+,
  unbounded last resort), limit 20, nearest-first by haversine.
  Category words (restaurants, gas station, grocery, pharmacy,
  hotel, park, bar, coffee...) also query Overpass amenities
  around the player (5km, widen 15km if <3), merged + deduped.
- Frontend: suggestion list under the search bar (name, mi,
  address), tap one to route (existing line/pin/zoom), X clears
  list + route. Search bar top 86 -> 122 so cash is fully visible.

Run from /app (Street Legends project), then ONE Deploy (backend)
and full Expo Go reload (frontend). Marker: NAV_GPS_V3_OK.
Idempotent.
"""
import re
import sys
from pathlib import Path

MARKER = "NAV_GPS_V3_OK"
FRONT = Path("frontend/components/GameMap.tsx")
BACK = Path("backend/server.py")
APPJSON = Path("frontend/app.json")

NEW_GEOCODE = '''NAV_CATEGORY_AMENITIES = {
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
NAV_OVERPASS_URL = "https://overpass-api.de/api/interpreter"


def _nav_haversine_m(lat1, lon1, lat2, lon2):
    """Great-circle distance in meters between two lat/lon points."""
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371000.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def _nav_result(name, address, ilat, ilon, lat, lon):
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
    for item in new_items:
        dupe = False
        for old in existing:
            if old["name"].strip().lower() == item["name"].strip().lower() and \\
                    _nav_haversine_m(old["lat"], old["lon"], item["lat"], item["lon"]) < 150:
                dupe = True
                break
        if not dupe:
            existing.append(item)
    return existing


async def _nav_overpass_category(client, amenities, lat, lon, radius_m):
    """Nearby named amenities from Overpass, as result dicts."""
    amenity_re = "|".join(amenities)
    query = (
        "[out:json][timeout:12];("
        f'nwr["amenity"~"^({amenity_re})$"]["name"](around:{radius_m},{lat},{lon});'
        ");out center 40;"
    )
    r = await client.post(
        NAV_OVERPASS_URL,
        data={"data": query},
        headers={"User-Agent": NAV_USER_AGENT},
    )
    r.raise_for_status()
    out = []
    for el in (r.json() or {}).get("elements", []):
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
    return out


@api_router.get("/nav/geocode")
async def nav_geocode(
    q: str = Query(..., min_length=1, max_length=200),
    lat: float = Query(None),
    lon: float = Query(None),
):
    """Nearest options for a place/category search near the player.

    Returns {ok, lat, lon, name, distance_m, results:[...]} where the
    top-level fields are the nearest option (old frontend compat) and
    results holds up to 6 options sorted nearest first.
    """
    if lat is None or lon is None:
        stages = [(None, {"q": q, "format": "json", "limit": 6,
                           "addressdetails": 1, "namedetails": 1})]
        amenities = []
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
        amenities = NAV_CATEGORY_AMENITIES.get(q.strip().lower(), [])

    results = []
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            for extent_m, params in stages:
                r = await client.get(
                    NAV_NOMINATIM_URL,
                    params=params,
                    headers={"User-Agent": NAV_USER_AGENT},
                )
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
                    if lat is None or lon is None:
                        fresh.append({"name": name, "address": address,
                                      "lat": ilat, "lon": ilon,
                                      "distance_m": None, "distance_mi": None})
                    else:
                        fresh.append(_nav_result(name, address, ilat, ilon, lat, lon))
                _nav_merge_results(results, fresh)
                if lat is not None:
                    results.sort(key=lambda i: i["distance_m"])
                    # Stop widening once we hold 6 and the 6th is inside
                    # this box extent, so nothing outside can beat them.
                    if len(results) >= 6 and extent_m is not None and \\
                            results[5]["distance_m"] <= extent_m:
                        break
                    if extent_m is None:
                        break
                elif results:
                    break
            if amenities and lat is not None and lon is not None:
                try:
                    found = await _nav_overpass_category(
                        client, amenities, lat, lon, 5000)
                    _nav_merge_results(results, found)
                    if len(results) < 3:
                        found = await _nav_overpass_category(
                            client, amenities, lat, lon, 15000)
                        _nav_merge_results(results, found)
                except Exception as e:
                    logger.warning("nav overpass category search failed: %s", e)
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=502, detail=f"Geocoder error: {e.response.status_code}")
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Geocoder unavailable: {e}")
    if not results:
        raise HTTPException(status_code=404, detail="Address not found")
    if lat is not None and lon is not None:
        results.sort(key=lambda i: i["distance_m"])
    results = results[:6]
    top = results[0]
    logger.info("nav_geocode %r -> %d options, nearest %s (%s m)",
                q, len(results), top["name"], top["distance_m"])
    return {
        "ok": True,
        "lat": top["lat"],
        "lon": top["lon"],
        "name": top["name"],
        "distance_m": top["distance_m"],
        "results": results,
    }'''

SUGGEST_JSX = """      {navSuggestions.length > 0 ? (
        <View style={styles.navSuggestList}>
          {navSuggestions.map((s: any, i: number) => (
            <TouchableOpacity
              key={`${s.lat},${s.lon},${i}`}
              style={styles.navSuggestRow}
              activeOpacity={0.7}
              onPress={() => handleNavPick(s)}
            >
              <View style={{ flex: 1 }}>
                <Text style={styles.navSuggestName} numberOfLines={1}>{s.name}</Text>
                {s.address ? (
                  <Text style={styles.navSuggestAddr} numberOfLines={1}>{s.address}</Text>
                ) : null}
              </View>
              <Text style={styles.navSuggestDist}>
                {s.distance_mi != null ? `${Number(s.distance_mi).toFixed(1)} mi` : ''}
              </Text>
            </TouchableOpacity>
          ))}
        </View>
      ) : null}
"""

SUGGEST_STYLES = """  navSuggestList: {
    position: 'absolute',
    top: 162,
    right: 56,
    width: 272,
    backgroundColor: 'rgba(18,18,22,0.94)',
    borderRadius: 12,
    paddingVertical: 4,
    zIndex: 11,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.3,
    shadowRadius: 4,
    elevation: 5,
  },
  navSuggestRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 12,
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderBottomColor: 'rgba(255,255,255,0.08)',
  },
  navSuggestName: {
    color: '#fff',
    fontSize: 13,
    fontWeight: 'bold',
  },
  navSuggestAddr: {
    color: '#B0B3B8',
    fontSize: 11,
    marginTop: 1,
  },
  navSuggestDist: {
    color: '#FFD54F',
    fontSize: 12,
    fontWeight: 'bold',
    marginLeft: 8,
  },
"""

ROUTE_TO_FN = """  const routeToDest = async (dest: any) => {
    const rt = await api.get('/nav/route', {
      params: {
        from_lat: center.latitude,
        from_lon: center.longitude,
        to_lat: dest.lat,
        to_lon: dest.lon,
      },
    });
    const d = rt.data;
    const newRoute = {
      coords: d.coordinates,
      destName: dest.name,
      destLat: dest.lat,
      destLon: dest.lon,
      distance_m: d.distance_m,
      duration_s: d.duration_s,
      steps: d.steps || [],
    };
    setNavRoute(newRoute);
    sendRouteToMap(newRoute);
  };

  const handleNavPick = async (dest: any) => {
    if (navSearching) return;
    setNavSearching(true);
    setNavError('');
    setNavSuggestions([]);
    try {
      await routeToDest(dest);
    } catch (e: any) {
      const status = e?.response?.status;
      setNavRoute(null);
      pushClearRoute();
      setNavError(status === 404 ? 'No driving route found' : 'Directions unavailable - try again');
    } finally {
      setNavSearching(false);
    }
  };

"""


def patch_backend(warnings):
    if not BACK.exists():
        warnings.append(f"{BACK} not found")
        return ""
    src = BACK.read_text()
    orig = src
    if "NAV_CATEGORY_AMENITIES" in src and '"results": results' in src:
        print("SKIP: nearest-options geocode already present")
    else:
        pat = re.compile(
            r'(?:def _nav_haversine_m.*?)?@api_router\.get\("/nav/geocode"\).*?(?=\n\n@api_router\.get\("/nav/route"\))',
            re.DOTALL,
        )
        n = len(pat.findall(src))
        if n == 1:
            src = pat.sub(lambda m: NEW_GEOCODE, src, count=1)
            print("OK: geocode now returns nearest options list")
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


def _replace_once(src, old, new, label, warnings):
    if new in src:
        print(f"SKIP: {label} already present")
        return src
    if src.count(old) == 1:
        print(f"OK: {label}")
        return src.replace(old, new, 1)
    warnings.append(f"{label} anchor matched {src.count(old)}x")
    return src


def patch_frontend(warnings):
    if not FRONT.exists():
        warnings.append(f"{FRONT} not found")
        return ""
    src = FRONT.read_text()
    orig = src

    src = _move_top(src, "navSearchBar", 86, 122, warnings)
    src = _move_top(src, "navErrorBar", 126, 162, warnings)

    # Suggestions state
    src = _replace_once(
        src,
        "  const [navError, setNavError] = useState('');",
        "  const [navError, setNavError] = useState('');\n"
        "  const [navSuggestions, setNavSuggestions] = useState<any[]>([]);",
        "navSuggestions state", warnings)

    # routeToDest + handleNavPick helpers before handleNavGo
    src = _replace_once(
        src,
        "  const handleNavGo = async () => {",
        ROUTE_TO_FN + "  const handleNavGo = async () => {",
        "routeToDest/handleNavPick helpers", warnings)

    # handleNavGo: show options list when >1, route directly when 1
    old_body = """      const geo = await api.get('/nav/geocode', { params: { q, lat: center.latitude, lon: center.longitude } });
      const dest = geo.data;
      const rt = await api.get('/nav/route', {
        params: {
          from_lat: center.latitude,
          from_lon: center.longitude,
          to_lat: dest.lat,
          to_lon: dest.lon,
        },
      });
      const d = rt.data;
      const newRoute = {
        coords: d.coordinates,
        destName: dest.name,
        destLat: dest.lat,
        destLon: dest.lon,
        distance_m: d.distance_m,
        duration_s: d.duration_s,
        steps: d.steps || [],
      };
      setNavRoute(newRoute);
      sendRouteToMap(newRoute);"""
    new_body = """      const geo = await api.get('/nav/geocode', { params: { q, lat: center.latitude, lon: center.longitude } });
      const dest = geo.data;
      const options = Array.isArray(dest.results) ? dest.results : [];
      if (options.length > 1) {
        setNavSuggestions(options);
        setNavRoute(null);
        pushClearRoute();
        return;
      }
      setNavSuggestions([]);
      await routeToDest(options[0] || dest);"""
    src = _replace_once(src, old_body, new_body,
                        "handleNavGo shows options list", warnings)

    # X clears suggestions too; show X when list is up
    src = _replace_once(
        src,
        "    setNavRoute(null);\n    setNavAddress('');",
        "    setNavRoute(null);\n    setNavSuggestions([]);\n    setNavAddress('');",
        "clear button clears suggestions", warnings)
    src = _replace_once(
        src,
        "{(navAddress.length > 0 || navRoute) && (",
        "{(navAddress.length > 0 || navRoute || navSuggestions.length > 0) && (",
        "clear button visible with suggestions", warnings)

    # Suggestion list JSX above the error bar
    src = _replace_once(
        src,
        "      {navError && !navRoute ? (",
        SUGGEST_JSX + "      {navError && !navRoute ? (",
        "suggestion list JSX", warnings)

    # Suggestion styles after navErrorText block
    src = _replace_once(
        src,
        "  navErrorText: {\n    color: '#A50E0E',\n    fontSize: 13,\n  },\n",
        "  navErrorText: {\n    color: '#A50E0E',\n    fontSize: 13,\n  },\n" + SUGGEST_STYLES,
        "suggestion list styles", warnings)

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
        "backend options list": '"results": results' in back and "results[:6]" in back,
        "backend category/overpass": "NAV_CATEGORY_AMENITIES" in back and "overpass" in back,
        "backend nearest sort": 'results.sort(key=lambda i: i["distance_m"])' in back,
        "search bar below cash (top 122)": bool(re.search(
            r"navSearchBar: \{[^}]*?top: 122,", front, re.DOTALL)),
        "suggestion list UI": "navSuggestList" in front and "handleNavPick" in front,
        "suggestions state+clear": "navSuggestions" in front and "setNavSuggestions([])" in front,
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
