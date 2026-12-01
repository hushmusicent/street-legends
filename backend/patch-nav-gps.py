#!/usr/bin/env python3
"""Street Legends backend: GPS driving directions (Nominatim + OSRM).

Adds two read-only GET endpoints (no auth):
- GET /api/nav/geocode?q=<address> - Nominatim address -> {ok, lat, lon, name}
  (404 when nothing found). Sends a User-Agent header (Nominatim policy).
- GET /api/nav/route?from_lat=..&from_lon=..&to_lat=..&to_lon=.. - OSRM car
  profile -> {ok, distance_m, duration_s, coordinates: [[lat,lng],...],
  steps: [{instruction, distance_m, name}]}. Coordinates are flipped from
  OSRM GeoJSON [lon,lat] to [lat,lng]. Instructions are plain sentences
  built from the OSRM maneuver + road name. 404/502 with detail when OSRM
  fails or no route. Never raises.

Run from /app:
  cd /app && curl -sL "https://raw.githubusercontent.com/hushmusicent/street-legends/main/backend/patch-nav-gps.py" -o backend/patch-nav-gps.py && python3 backend/patch-nav-gps.py

Then Deploy (backend only).

Marker: NAV_GPS_OK
Idempotent: re-running reports SKIP if already applied.
"""
import sys
from pathlib import Path

PATH = Path("backend/server.py")
MARKER = "NAV_GPS_OK"

ANCHOR = "app.include_router(api_router)"

NAV_CODE = '''# NAV_GPS_OK: driving directions via Nominatim (geocode) + OSRM (route).
# Read-only, no auth. Proxies keep the User-Agent + CORS server-side.
NAV_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NAV_OSRM_URL = "https://router.project-osrm.org/route/v1/driving"
NAV_USER_AGENT = "StreetLegends/1.0 (https://www.hushmusicent.com)"


def _nav_step_instruction(step: dict) -> str:
    """Plain-sentence instruction from one OSRM route step."""
    man = step.get("maneuver") or {}
    mtype = man.get("type", "")
    mod = man.get("modifier", "")
    name = (step.get("name") or "").strip()
    if mtype == "depart":
        return f"Start on {name}" if name else "Start"
    if mtype == "arrive":
        return "Arrive at your destination"
    if mtype == "turn":
        action = f"Turn {mod}" if mod else "Turn"
    elif mtype in ("continue", "new name"):
        action = "Continue straight"
    elif mtype == "merge":
        action = "Merge"
    elif mtype == "on ramp":
        action = f"Take the ramp {mod}" if mod else "Take the ramp"
    elif mtype == "off ramp":
        action = f"Take the exit {mod}" if mod else "Take the exit"
    elif mtype == "fork":
        action = f"Keep {mod} at the fork" if mod else "Keep at the fork"
    elif mtype in ("roundabout", "rotary"):
        action = "At the roundabout, take the exit"
    elif mtype == "roundabout turn":
        action = f"At the roundabout, turn {mod}" if mod else "At the roundabout, turn"
    elif mtype in ("exit roundabout", "exit rotary"):
        action = "Exit the roundabout"
    else:
        action = (mtype or "Continue").replace("_", " ").title()
    if name:
        if mtype in ("continue", "new name"):
            return f"{action} on {name}"
        return f"{action} onto {name}"
    return action


@api_router.get("/nav/geocode")
async def nav_geocode(q: str = Query(..., min_length=1, max_length=200)):
    """Geocode an address via Nominatim. Returns {ok, lat, lon, name}."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(
                NAV_NOMINATIM_URL,
                params={"q": q, "format": "json", "limit": 1},
                headers={"User-Agent": NAV_USER_AGENT},
            )
            r.raise_for_status()
            results = r.json()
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
    }


@api_router.get("/nav/route")
async def nav_route(
    from_lat: float = Query(...),
    from_lon: float = Query(...),
    to_lat: float = Query(...),
    to_lon: float = Query(...),
):
    """Driving route via OSRM car profile. Returns coords [lat,lng] + steps."""
    url = f"{NAV_OSRM_URL}/{from_lon},{from_lat};{to_lon},{to_lat}"
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.get(
                url,
                params={"overview": "full", "geometries": "geojson", "steps": "true"},
                headers={"User-Agent": NAV_USER_AGENT},
            )
            r.raise_for_status()
            data = r.json()
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=502, detail=f"Routing error: {e.response.status_code}")
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Routing unavailable: {e}")
    routes = data.get("routes") or []
    if data.get("code") != "Ok" or not routes:
        raise HTTPException(status_code=404, detail="No driving route found")
    route = routes[0]
    coords = [[c[1], c[0]] for c in route.get("geometry", {}).get("coordinates", [])]
    steps = []
    for leg in route.get("legs", []):
        for s in leg.get("steps", []):
            steps.append({
                "instruction": _nav_step_instruction(s),
                "distance_m": round(float(s.get("distance", 0)), 1),
                "name": s.get("name", ""),
            })
    return {
        "ok": True,
        "distance_m": round(float(route.get("distance", 0)), 1),
        "duration_s": round(float(route.get("duration", 0)), 1),
        "coordinates": coords,
        "steps": steps,
    }


# Include the router in the main app
app.include_router(api_router)'''


def main():
    if not PATH.exists():
        print(f"ERROR: {PATH} not found. Run from /app.")
        sys.exit(1)
    src = PATH.read_text()
    if MARKER in src or "/nav/geocode" in src:
        print("SKIP: nav GPS endpoints already present")
        print(MARKER)
        return
    if src.count(ANCHOR) == 1:
        src = src.replace(ANCHOR, NAV_CODE, 1)
        print("OK: nav GPS endpoints added before include_router")
    else:
        print(f"WARNING: include_router anchor matched {src.count(ANCHOR)}x - nav endpoints NOT added")
        sys.exit(1)
    PATH.write_text(src)
    print(MARKER)


if __name__ == "__main__":
    main()
