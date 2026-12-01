#!/usr/bin/env python3
"""Street Legends frontend: GPS driving directions in GameMap.

Adds an address search bar on top of the map (both web iframe and native
WebView branches). Type an address -> Go -> backend /nav/geocode, then
/nav/route (driving, from the map center) -> blue route line + red
destination pin drawn in the Leaflet map, plus a steps panel with
turn-by-turn instructions, total distance (miles) and time (minutes).
X clears the route.

Changes (GameMap.tsx only):
1. Imports: TextInput + ScrollView from react-native; api from services/api.
2. WebView HTML: window.showRoute(coords, destLat, destLng, destName)
   (blue L.polyline weight 5 + red pin + fitBounds) and window.clearRoute(),
   plus message-listener branches for showRoute / clearRoute.
3. Component: nav state (address / searching / route / error), Go + Clear
   handlers, sendRouteToMap / pushClearRoute (native injectJavaScript,
   web iframe postMessage), shared navUI (search bar + error bar + steps
   panel) rendered in BOTH the web and native returns.
4. Styles: navSearchBar / navInput / navGoButton / navStepsPanel / etc.

Run from /app:
  cd /app && curl -sL "https://raw.githubusercontent.com/hushmusicent/street-legends/main/frontend/patch-gamemap-nav.py" -o frontend/patch-gamemap-nav.py && python3 frontend/patch-gamemap-nav.py

Then reload Expo Go and test. A new Play Store AAB is needed to ship it.

Marker: GAMEMAP_NAV_OK
Idempotent: re-running reports SKIP for steps already applied.
"""
import re
import sys
from pathlib import Path

PATH = Path("frontend/components/GameMap.tsx")
MARKER = "GAMEMAP_NAV_OK"


def main():
    if not PATH.exists():
        print(f"ERROR: {PATH} not found. Run from /app.")
        sys.exit(1)
    src = PATH.read_text()
    orig = src
    warnings = []

    # --- Step 1: imports ---
    imp_old = "import { View, Text, StyleSheet, Platform, TouchableOpacity } from 'react-native';"
    imp_new = "import { View, Text, TextInput, ScrollView, StyleSheet, Platform, TouchableOpacity } from 'react-native';"
    if "TextInput" in src and "ScrollView" in src:
        print("SKIP: TextInput/ScrollView imports already present")
    elif src.count(imp_old) == 1:
        src = src.replace(imp_old, imp_new, 1)
        print("OK: TextInput + ScrollView imports added")
    else:
        warnings.append(f"react-native import anchor matched {src.count(imp_old)}x")

    api_old = "import { THUG_MAP_IMAGE, ENEMY_MAP_IMAGES } from '../assets/enemyImages';"
    api_new = api_old + "\nimport api from '../services/api';"
    if "from '../services/api'" in src:
        print("SKIP: api import already present")
    elif src.count(api_old) == 1:
        src = src.replace(api_old, api_new, 1)
        print("OK: api import added")
    else:
        warnings.append(f"enemyImages import anchor matched {src.count(api_old)}x")

    # --- Step 2: window.showRoute / window.clearRoute in the map HTML ---
    if "window.showRoute" in src:
        print("SKIP: window.showRoute already present")
    else:
        anchor = """    // API: Center on player
    window.centerOnPlayer = function() {
      isFollowing = true;
      map.setView([currentLat, currentLng], 17, { animate: true });
    };"""
        insert = anchor + """

    // API: Show a driving route (coords = [[lat,lng],...])
    var routeLine = null;
    var destMarker = null;
    window.showRoute = function(coords, destLat, destLng, destName) {
      try {
        window.clearRoute();
        if (!coords || coords.length === 0) return;
        var latlngs = coords.map(function(c) { return [c[0], c[1]]; });
        routeLine = L.polyline(latlngs, { color: '#1a73e8', weight: 5 }).addTo(map);
        var redIcon = L.divIcon({ className: 'nav-dest-icon', html: '<div style="background:#ea4335;width:22px;height:22px;border-radius:50% 50% 50% 0;transform:rotate(-45deg);border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.4);"></div>', iconSize: [22, 22], iconAnchor: [11, 22] });
        destMarker = L.marker([destLat, destLng], { icon: redIcon }).addTo(map);
        if (destName) destMarker.bindPopup(destName).openPopup();
        map.fitBounds(routeLine.getBounds(), { padding: [40, 40] });
      } catch(e) { console.error('showRoute error:', e); }
    };
    window.clearRoute = function() {
      try {
        if (routeLine) { map.removeLayer(routeLine); routeLine = null; }
        if (destMarker) { map.removeLayer(destMarker); destMarker = null; }
      } catch(e) {}
    };"""
        if src.count(anchor) == 1:
            src = src.replace(anchor, insert, 1)
            print("OK: window.showRoute / window.clearRoute added to map HTML")
        else:
            warnings.append(f"centerOnPlayer anchor matched {src.count(anchor)}x")

    # --- Step 3: message-listener branches ---
    if "data.type === 'showRoute'" in src:
        print("SKIP: showRoute/clearRoute message branches already present")
    else:
        anchor = "        else if (data.type === 'updateTerritories') window.updateTerritories(data.territories);"
        insert = anchor + "\n        else if (data.type === 'showRoute') window.showRoute(data.coords, data.destLat, data.destLng, data.destName);\n        else if (data.type === 'clearRoute') window.clearRoute();"
        if src.count(anchor) == 1:
            src = src.replace(anchor, insert, 1)
            print("OK: showRoute/clearRoute message branches added")
        else:
            warnings.append(f"message-listener anchor matched {src.count(anchor)}x")

    # --- Step 4: nav state ---
    if "navAddress" in src:
        print("SKIP: nav state already present")
    else:
        anchor = "  const [mapReady, setMapReady] = useState(false);"
        insert = anchor + """
  // GAMEMAP_NAV_OK: driving directions state
  const [navAddress, setNavAddress] = useState('');
  const [navSearching, setNavSearching] = useState(false);
  const [navRoute, setNavRoute] = useState<any>(null);
  const [navError, setNavError] = useState('');"""
        if src.count(anchor) == 1:
            src = src.replace(anchor, insert, 1)
            print("OK: nav state added")
        else:
            warnings.append(f"mapReady state anchor matched {src.count(anchor)}x")

    # --- Step 5: nav helpers + handlers (before handleCenterPress) ---
    if "handleNavGo" in src:
        print("SKIP: nav handlers already present")
    else:
        anchor = "  const handleCenterPress = useCallback(() => {"
        insert = """  // NAV_GPS: distance / duration formatting
  const formatNavMiles = (m: number) => (m / 1609.34).toFixed(1);
  const formatNavMins = (s: number) => {
    const mins = Math.round(s / 60);
    return mins < 1 ? '<1 min' : mins + ' min';
  };
  const formatNavStepDist = (m: number) => {
    if (m >= 1609.34) return (m / 1609.34).toFixed(1) + ' mi';
    if (m >= 30) return Math.round(m * 3.28084) + ' ft';
    return Math.round(m) + ' m';
  };

  // NAV_GPS: draw the route in the map (native inject / web postMessage)
  const sendRouteToMap = (r: any) => {
    if (Platform.OS !== 'web' && webViewRef.current) {
      webViewRef.current.injectJavaScript(
        `window.showRoute(${JSON.stringify(r.coords)}, ${r.destLat}, ${r.destLon}, ${JSON.stringify(r.destName)}); true;`
      );
    } else if (Platform.OS === 'web' && iframeRef.current?.contentWindow) {
      iframeRef.current.contentWindow.postMessage(
        JSON.stringify({ type: 'showRoute', coords: r.coords, destLat: r.destLat, destLng: r.destLon, destName: r.destName }), '*'
      );
    }
  };
  const pushClearRoute = () => {
    if (Platform.OS !== 'web' && webViewRef.current) {
      webViewRef.current.injectJavaScript(`window.clearRoute(); true;`);
    } else if (Platform.OS === 'web' && iframeRef.current?.contentWindow) {
      iframeRef.current.contentWindow.postMessage(JSON.stringify({ type: 'clearRoute' }), '*');
    }
  };

  // NAV_GPS: geocode the address, then route from the map center (driving)
  const handleNavGo = async () => {
    const q = navAddress.trim();
    if (!q || navSearching) return;
    setNavSearching(true);
    setNavError('');
    try {
      const geo = await api.get('/nav/geocode', { params: { q } });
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
      sendRouteToMap(newRoute);
    } catch (e: any) {
      const status = e?.response?.status;
      const detail = String(e?.response?.data?.detail || '');
      setNavRoute(null);
      pushClearRoute();
      if (status === 404) {
        setNavError(detail.toLowerCase().indexOf('address') >= 0 ? 'Address not found' : 'No driving route found');
      } else {
        setNavError('Directions unavailable - try again');
      }
    } finally {
      setNavSearching(false);
    }
  };
  const handleNavClear = () => {
    setNavRoute(null);
    setNavAddress('');
    setNavError('');
    pushClearRoute();
  };

  const handleCenterPress = useCallback(() => {"""
        if src.count(anchor) == 1:
            src = src.replace(anchor, insert, 1)
            print("OK: nav handlers added")
        else:
            warnings.append(f"handleCenterPress anchor matched {src.count(anchor)}x")

    # --- Step 6: shared navUI (search bar + error + steps panel) ---
    if "navUI" in src:
        print("SKIP: navUI already present")
    else:
        anchor = "  // --- Web: iframe ---"
        insert = """  // NAV_GPS: shared search bar + steps panel (rendered in both branches)
  const navUI = (
    <>
      <View style={styles.navSearchBar}>
        <TextInput
          style={styles.navInput}
          placeholder="Enter an address..."
          placeholderTextColor="#9AA0A6"
          value={navAddress}
          onChangeText={setNavAddress}
          onSubmitEditing={handleNavGo}
          returnKeyType="go"
          autoCapitalize="none"
          autoCorrect={false}
        />
        <TouchableOpacity style={styles.navGoButton} onPress={handleNavGo} activeOpacity={0.7} disabled={navSearching}>
          <Text style={styles.navGoText}>{navSearching ? '...' : 'Go'}</Text>
        </TouchableOpacity>
        {(navAddress.length > 0 || navRoute) && (
          <TouchableOpacity style={styles.navClearButton} onPress={handleNavClear} activeOpacity={0.7}>
            <Ionicons name="close" size={20} color="#5F6368" />
          </TouchableOpacity>
        )}
      </View>
      {navError && !navRoute ? (
        <View style={styles.navErrorBar}>
          <Text style={styles.navErrorText}>{navError}</Text>
        </View>
      ) : null}
      {navRoute ? (
        <View style={styles.navStepsPanel}>
          <View style={styles.navStepsHeader}>
            <Text style={styles.navStepsTitle} numberOfLines={1}>{navRoute.destName}</Text>
            <Text style={styles.navStepsMeta}>{formatNavMiles(navRoute.distance_m)} mi • {formatNavMins(navRoute.duration_s)}</Text>
            <TouchableOpacity onPress={handleNavClear} activeOpacity={0.7}>
              <Ionicons name="close" size={20} color="#5F6368" />
            </TouchableOpacity>
          </View>
          <ScrollView style={styles.navStepsList}>
            {navRoute.steps.map((s: any, i: number) => (
              <View key={i} style={styles.navStepRow}>
                <Text style={styles.navStepNum}>{i + 1}.</Text>
                <Text style={styles.navStepText}>{s.instruction}</Text>
                <Text style={styles.navStepDist}>{formatNavStepDist(s.distance_m)}</Text>
              </View>
            ))}
          </ScrollView>
        </View>
      ) : null}
    </>
  );

  // --- Web: iframe ---"""
        if src.count(anchor) == 1:
            src = src.replace(anchor, insert, 1)
            print("OK: navUI added")
        else:
            warnings.append(f"web-iframe anchor matched {src.count(anchor)}x")

    # --- Step 7: render navUI in the WEB branch (before its centerButton) ---
    web_btn = re.compile(
        r'(?P<indent>^        )<TouchableOpacity style=\{styles\.centerButton\}',
        re.MULTILINE,
    )
    m = web_btn.search(src)
    if "{navUI}" in src and src.count("{navUI}") >= 2:
        print("SKIP: navUI rendered in both branches already")
    elif m:
        src = src[: m.start()] + m.group("indent") + "{navUI}\n" + src[m.start():]
        print("OK: navUI rendered in web branch")
    else:
        warnings.append("web centerButton (8-space indent) not found")

    # --- Step 8: render navUI in the NATIVE branch (before its centerButton) ---
    nat_btn = re.compile(
        r'(?P<indent>^      )<TouchableOpacity style=\{styles\.centerButton\}',
        re.MULTILINE,
    )
    m = nat_btn.search(src)
    if "{navUI}" in src and src.count("{navUI}") >= 2:
        print("SKIP: navUI rendered in both branches already")
    elif m:
        src = src[: m.start()] + m.group("indent") + "{navUI}\n" + src[m.start():]
        print("OK: navUI rendered in native branch")
    else:
        warnings.append("native centerButton (6-space indent) not found")

    # --- Step 9: nav styles (check the DEFINITION, not the JSX usage) ---
    if "navSearchBar: {" in src:
        print("SKIP: nav styles already present")
    else:
        anchor = """  countText: {
    color: '#5F6368',
    fontSize: 11,
  },
});"""
        insert = """  countText: {
    color: '#5F6368',
    fontSize: 11,
  },
  // NAV_GPS styles
  navSearchBar: {
    position: 'absolute',
    top: 12,
    left: 12,
    right: 12,
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#fff',
    borderRadius: 24,
    paddingLeft: 14,
    paddingRight: 6,
    height: 44,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.2,
    shadowRadius: 4,
    elevation: 4,
    zIndex: 10,
  },
  navInput: {
    flex: 1,
    fontSize: 15,
    color: '#202124',
    height: 44,
  },
  navGoButton: {
    backgroundColor: '#1a73e8',
    borderRadius: 18,
    paddingHorizontal: 16,
    height: 32,
    justifyContent: 'center',
    alignItems: 'center',
  },
  navGoText: {
    color: '#fff',
    fontSize: 14,
    fontWeight: 'bold',
  },
  navClearButton: {
    width: 32,
    height: 32,
    justifyContent: 'center',
    alignItems: 'center',
  },
  navErrorBar: {
    position: 'absolute',
    top: 62,
    left: 12,
    right: 12,
    backgroundColor: '#FCE8E6',
    borderRadius: 12,
    padding: 10,
    zIndex: 10,
  },
  navErrorText: {
    color: '#A50E0E',
    fontSize: 13,
  },
  navStepsPanel: {
    position: 'absolute',
    top: 62,
    left: 12,
    right: 12,
    maxHeight: 260,
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: 10,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.2,
    shadowRadius: 4,
    elevation: 4,
    zIndex: 10,
  },
  navStepsHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    marginBottom: 6,
  },
  navStepsTitle: {
    flex: 1,
    fontSize: 14,
    fontWeight: 'bold',
    color: '#202124',
  },
  navStepsMeta: {
    fontSize: 12,
    color: '#5F6368',
    marginRight: 8,
  },
  navStepsList: {
    maxHeight: 200,
  },
  navStepRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 5,
    borderTopWidth: 1,
    borderTopColor: '#F1F3F4',
  },
  navStepNum: {
    fontSize: 12,
    color: '#5F6368',
    width: 20,
  },
  navStepText: {
    flex: 1,
    fontSize: 13,
    color: '#202124',
  },
  navStepDist: {
    fontSize: 12,
    color: '#5F6368',
    marginLeft: 8,
  },
});"""
        if src.count(anchor) == 1:
            src = src.replace(anchor, insert, 1)
            print("OK: nav styles added")
        else:
            warnings.append(f"styles end anchor matched {src.count(anchor)}x")

    if src != orig:
        PATH.write_text(src)
    for w in warnings:
        print("WARNING: " + w)
    print(MARKER)


if __name__ == "__main__":
    main()
