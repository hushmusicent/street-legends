#!/usr/bin/env python3
"""Street Legends GPS v5: place search runs on the PHONE, not the server.

Evidence 2026-12-29: prod /api/nav/geocode returns 404 "Address not
found" after ~17s for taco bell / gas station / restaurants (v4 chain
Nominatim->Photon->Overpass all timing out from the Emergent server),
while /api/nav/route (OSRM) works 200 from prod and all three place
services answer fine from elsewhere. Conclusion: Emergent prod egress
cannot reach Nominatim/Photon/Overpass; the phone's internet can.

Frontend only, NO Deploy:
- handleNavGo no longer calls backend /nav/geocode. The phone calls
  Photon first (lat/lon biased), Nominatim bounded around the player
  if Photon is empty/fails/all-far, and Overpass amenities merged in
  for category words (restaurants, gas station, grocery, ...).
- Results deduped (same name <150m), sorted nearest first, top 6,
  shown in the existing v3 suggestion list; tap routes through the
  existing backend /nav/route flow. Single result routes directly.
  "Address not found" only when every source is empty.
- Search bar position / cash / route line / zoom unchanged.

Run from /app (Street Legends project), full Expo Go reload after.
Marker: NAV_GPS_V5_OK. Idempotent. Handles the v3-patched GameMap.
"""
import sys
from pathlib import Path

MARKER = "NAV_GPS_V5_OK"
FRONT = Path("frontend/components/GameMap.tsx")
APPJSON = Path("frontend/app.json")

HELPERS = """  // NAV_GPS_V5: place search runs on the phone (Photon/Nominatim/
  // Overpass direct), because the prod server cannot reach them.
  // Routing still uses backend /nav/route (OSRM) via routeToDest.
  const NAV_CATEGORY_AMENITIES: Record<string, string[]> = {
    restaurant: ['restaurant', 'fast_food'],
    restaurants: ['restaurant', 'fast_food'],
    food: ['restaurant', 'fast_food', 'cafe'],
    'fast food': ['fast_food'],
    'gas station': ['fuel'],
    gas: ['fuel'],
    fuel: ['fuel'],
    grocery: ['supermarket', 'convenience'],
    groceries: ['supermarket', 'convenience'],
    store: ['supermarket', 'convenience', 'department_store'],
    pharmacy: ['pharmacy'],
    'drug store': ['pharmacy'],
    hotel: ['hotel'],
    motel: ['motel', 'hotel'],
    park: ['park'],
    bar: ['bar', 'pub'],
    coffee: ['cafe'],
    cafe: ['cafe'],
    bank: ['bank'],
    atm: ['atm'],
    hospital: ['hospital'],
    gym: ['gym', 'fitness_centre'],
    church: ['place_of_worship'],
    school: ['school'],
    parking: ['parking'],
    'car wash': ['car_wash'],
    'liquor store': ['alcohol'],
    liquor: ['alcohol'],
  };

  const navHaversineM = (lat1: number, lon1: number, lat2: number, lon2: number) => {
    const p1 = (lat1 * Math.PI) / 180;
    const p2 = (lat2 * Math.PI) / 180;
    const dp = ((lat2 - lat1) * Math.PI) / 180;
    const dl = ((lon2 - lon1) * Math.PI) / 180;
    const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
    return 6371000 * 2 * Math.asin(Math.min(1, Math.sqrt(a)));
  };

  const navMakeResult = (name: string, address: string, ilat: number, ilon: number, plat: number, plon: number) => {
    const distM = navHaversineM(plat, plon, ilat, ilon);
    return {
      name,
      address,
      lat: ilat,
      lon: ilon,
      distance_m: Math.round(distM * 10) / 10,
      distance_mi: Math.round((distM / 1609.344) * 100) / 100,
    };
  };

  const navMergeResults = (existing: any[], fresh: any[]) => {
    for (const item of fresh) {
      const dupe = existing.some(
        (old) =>
          old.name.trim().toLowerCase() === item.name.trim().toLowerCase() &&
          navHaversineM(old.lat, old.lon, item.lat, item.lon) < 150
      );
      if (!dupe) existing.push(item);
    }
    return existing;
  };

  const navFetchJson = async (url: string, options: any = {}, timeoutMs = 10000) => {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      const res = await fetch(url, {
        ...options,
        headers: {
          // Nominatim/Overpass reject generic agents (403/406 without this).
          'User-Agent': 'StreetLegends/1.0 (contact: hushmusicent419@gmail.com)',
          Accept: 'application/json',
          ...(options.headers || {}),
        },
        signal: ctrl.signal,
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return await res.json();
    } finally {
      clearTimeout(timer);
    }
  };

  const navSearchPhoton = async (q: string, plat: number, plon: number, timeoutMs = 10000) => {
    const url =
      `https://photon.komoot.io/api/?q=${encodeURIComponent(q)}` +
      `&lat=${plat}&lon=${plon}&limit=20`;
    const data = await navFetchJson(url, { headers: { 'Accept-Language': 'en' } }, timeoutMs);
    const out: any[] = [];
    for (const f of data?.features || []) {
      const coords = f?.geometry?.coordinates;
      const p = f?.properties || {};
      if (!coords || coords.length < 2) continue;
      const name = String(p.name || q).trim();
      if (!name) continue;
      const street = [p.housenumber, p.street].filter(Boolean).join(' ');
      const address = [street, p.city].filter(Boolean).join(', ');
      out.push(navMakeResult(name, address, Number(coords[1]), Number(coords[0]), plat, plon));
    }
    return out;
  };

  const navSearchNominatim = async (q: string, plat: number, plon: number) => {
    const base =
      `https://nominatim.openstreetmap.org/search?q=${encodeURIComponent(q)}` +
      `&format=json&limit=20&addressdetails=1`;
    const viewbox = `${plon - 0.18},${plat + 0.135},${plon + 0.18},${plat - 0.135}`;
    let items = await navFetchJson(`${base}&viewbox=${viewbox}&bounded=1`, {
      headers: { 'Accept-Language': 'en' },
    });
    if (!Array.isArray(items) || items.length === 0) {
      items = await navFetchJson(base, { headers: { 'Accept-Language': 'en' } });
    }
    const out: any[] = [];
    for (const item of items || []) {
      const ilat = Number(item?.lat);
      const ilon = Number(item?.lon);
      if (!isFinite(ilat) || !isFinite(ilon)) continue;
      const display = String(item?.display_name || q);
      const name = String(item?.name || display.split(',')[0] || q).trim();
      if (!name) continue;
      const addr = item?.address || {};
      const street = [addr.house_number, addr.road].filter(Boolean).join(' ');
      const city = addr.city || addr.town || addr.village || '';
      const address =
        [street, city].filter(Boolean).join(', ') ||
        display.split(',').slice(1, 3).join(',').trim();
      out.push(navMakeResult(name, address, ilat, ilon, plat, plon));
    }
    return out;
  };

  const navSearchOverpass = async (amenities: string[], plat: number, plon: number, radiusM: number) => {
    const query =
      `[out:json][timeout:12];(nwr["amenity"~"^(${amenities.join('|')})$"]["name"]` +
      `(around:${radiusM},${plat},${plon}););out center 40;`;
    const data = await navFetchJson('https://overpass-api.de/api/interpreter', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: `data=${encodeURIComponent(query)}`,
    });
    const out: any[] = [];
    for (const el of data?.elements || []) {
      const tags = el?.tags || {};
      const name = String(tags.name || '').trim();
      if (!name) continue;
      const ilat = el?.lat ?? el?.center?.lat;
      const ilon = el?.lon ?? el?.center?.lon;
      if (ilat == null || ilon == null) continue;
      const street = [tags['addr:housenumber'], tags['addr:street']].filter(Boolean).join(' ');
      const address = [street, tags['addr:city']].filter(Boolean).join(', ');
      out.push(navMakeResult(name, address, Number(ilat), Number(ilon), plat, plon));
    }
    return out;
  };

  const navSearchPlaces = async (q: string, plat: number, plon: number) => {
    const amenities = NAV_CATEGORY_AMENITIES[q.trim().toLowerCase()] || [];
    let results: any[] = [];
    if (amenities.length > 0) {
      const settled = await Promise.allSettled([
        navSearchPhoton(q, plat, plon, 6000),
        navSearchOverpass(amenities, plat, plon, 5000),
      ]);
      for (const s of settled) {
        if (s.status === 'fulfilled') navMergeResults(results, s.value);
        else console.log('nav search source failed', s.reason);
      }
      if (results.filter((r) => r.distance_m <= 30000).length < 3) {
        try {
          navMergeResults(results, await navSearchOverpass(amenities, plat, plon, 15000));
        } catch (e) {
          console.log('nav overpass widen failed', e);
        }
      }
      // Category means "near me": drop far-away junk (Photon bias is weak).
      results = results.filter((r) => r.distance_m <= 30000);
    } else {
      try {
        navMergeResults(results, await navSearchPhoton(q, plat, plon, 6000));
      } catch (e) {
        console.log('nav photon failed', e);
      }
    }
    results.sort((a, b) => a.distance_m - b.distance_m);
    if (results.length === 0 || results[0].distance_m > 25000) {
      try {
        navMergeResults(results, await navSearchNominatim(q, plat, plon));
      } catch (e) {
        console.log('nav nominatim failed', e);
      }
      if (amenities.length > 0) {
        results = results.filter((r) => r.distance_m <= 30000);
      }
      results.sort((a, b) => a.distance_m - b.distance_m);
    }
    return results.slice(0, 6);
  };

"""

OLD_BODY = """      const geo = await api.get('/nav/geocode', { params: { q, lat: center.latitude, lon: center.longitude } });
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

NEW_BODY = """      const options = await navSearchPlaces(q, center.latitude, center.longitude);
      if (options.length === 0) {
        setNavSuggestions([]);
        setNavRoute(null);
        pushClearRoute();
        setNavError('Address not found');
        return;
      }
      if (options.length > 1) {
        setNavSuggestions(options);
        setNavRoute(null);
        pushClearRoute();
        return;
      }
      setNavSuggestions([]);
      await routeToDest(options[0]);"""

HELPER_ANCHOR = "  const routeToDest = async (dest: any) => {"


def patch_frontend(warnings):
    if not FRONT.exists():
        warnings.append(f"{FRONT} not found")
        return ""
    src = FRONT.read_text()
    orig = src

    # 1. Phone-side search helpers before routeToDest
    if "navSearchPlaces" in src and "photon.komoot.io" in src:
        print("SKIP: phone-side nav search helpers already present")
    elif src.count(HELPER_ANCHOR) == 1:
        src = src.replace(HELPER_ANCHOR, HELPERS + HELPER_ANCHOR, 1)
        print("OK: phone-side nav search helpers inserted")
    else:
        warnings.append(f"routeToDest anchor matched {src.count(HELPER_ANCHOR)}x")

    # 2. handleNavGo uses phone search instead of backend /nav/geocode
    if NEW_BODY in src:
        print("SKIP: handleNavGo already uses phone search")
    elif src.count(OLD_BODY) == 1:
        src = src.replace(OLD_BODY, NEW_BODY, 1)
        print("OK: handleNavGo now searches from the phone")
    else:
        warnings.append(f"handleNavGo geocode body anchor matched {src.count(OLD_BODY)}x")

    if src != orig:
        FRONT.write_text(src)
    return src


def main():
    if not APPJSON.exists() or "com.emergent.streetempiretest.xfvyzd" not in APPJSON.read_text():
        print("NAV_GPS_V5_WRONG_PROJECT")
        sys.exit(1)
    warnings = []
    front = patch_frontend(warnings)
    checks = {
        "phone search helpers": "navSearchPlaces" in front and "navSearchPhoton" in front,
        "photon direct": "photon.komoot.io" in front,
        "nominatim direct": "nominatim.openstreetmap.org" in front,
        "overpass category direct": "overpass-api.de" in front and "NAV_CATEGORY_AMENITIES" in front,
        "handleNavGo phone search": NEW_BODY in front,
        "no backend geocode call": "/nav/geocode" not in front,
        "route still backend OSRM": "/nav/route" in front and "routeToDest" in front,
        "suggestion list kept": "navSuggestList" in front and "handleNavPick" in front,
        "nearest sort + top6": "distance_m - b.distance_m" in front and "slice(0, 6)" in front,
    }
    for name, ok in checks.items():
        print(("OK: " if ok else "FAIL: ") + name)
    for w in warnings:
        print("WARNING: " + w)
    if all(checks.values()) and not warnings:
        print(MARKER)
    else:
        print("NAV_GPS_V5_INCOMPLETE")
        sys.exit(1)


if __name__ == "__main__":
    main()
