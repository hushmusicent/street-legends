#!/usr/bin/env python3
"""Push registration diagnostics + hardening for Street Legends.

Frontend PushNotifications reports every registration step to
POST /api/push/diag (fire-and-forget), retries on foreground + every 60s
until success, and falls back to the production API host when the axios
baseURL is empty/relative in a standalone build. Backend stores diag
rows and serves GET /api/push/diag (admin) with token counts.
Marker: PUSH_DIAG_OK
"""
import json
import sys
from pathlib import Path

PACKAGE = "com.emergent.streetempiretest.xfvyzd"
warnings = []

BACKEND_BLOCK = '''
# PUSH_DIAG_V1: push registration diagnostics
class PushDiagBody(BaseModel):
    player_id: Optional[str] = None
    step: str
    detail: Optional[str] = None

@api_router.post("/push/diag")
async def push_diag(body: PushDiagBody):
    try:
        await db.push_diag.insert_one({
            "player_id": body.player_id,
            "step": str(body.step)[:80],
            "detail": str(body.detail or "")[:500],
            "at": datetime.utcnow().isoformat(),
        })
        # Keep only the newest 50 rows.
        rows = await db.push_diag.find({}, {"_id": 1}).sort("_id", -1).skip(50).to_list(500)
        if rows:
            await db.push_diag.delete_many({"_id": {"$in": [r["_id"] for r in rows]}})
    except Exception as e:
        logger.warning("push diag store failed: %s", e)
    return {"ok": True}

@api_router.get("/push/diag")
async def push_diag_list(request: Request, player_id: Optional[str] = None):
    _ok = False
    try:
        _ok = _push_admin_ok(request)
    except Exception:
        _key = os.environ.get("ADMIN_SECRET_KEY", "")
        _ok = bool(_key) and request.headers.get("x-admin-key", "") == _key
    if not _ok:
        raise HTTPException(status_code=403, detail="Invalid admin key")
    q = {"player_id": player_id} if player_id else {}
    rows = await db.push_diag.find(q, {"_id": 0}).sort("_id", -1).to_list(20)
    counts = {}
    last4 = []
    try:
        tq = {"player_id": player_id} if player_id else {}
        toks = await db.push_tokens.find(tq).to_list(5000)
        for t in toks:
            tt = t.get("token_type") or ("expo" if str(t.get("token", "")).startswith("ExponentPushToken") else "fcm")
            counts[tt] = counts.get(tt, 0) + 1
            if t.get("token"):
                last4.append(str(t["token"])[-4:])
        if player_id:
            p = await db.players.find_one({"id": player_id}, {"push_token": 1, "push_token_type": 1})
            if p and p.get("push_token"):
                counts["legacy_player_token"] = 1
                last4.append(str(p["push_token"])[-4:])
    except Exception as e:
        logger.warning("push diag token count failed: %s", e)
    return {"ok": True, "diag": rows, "token_counts": counts, "token_last4": last4[:20]}

'''

COMPONENT = """import React, { useEffect, useRef } from 'react';
import { AppState, Platform } from 'react-native';
import { router } from 'expo-router';
import { useGameStore } from '../stores/gameStore';
import api from '../services/api';

// Push notifications + registration diagnostics (PUSH_DIAG_V1).
// Raw device (FCM) token primary; backend sends direct to FCM HTTP v1.
// Every step reports to POST /push/diag so a silent failure is visible
// server-side. Retries on foreground and every 60s until registered.
let Notifications: any = null;
let Constants: any = null;
try { Notifications = require('expo-notifications'); } catch (e) { Notifications = null; }
try { Constants = require('expo-constants').default; } catch (e) { Constants = null; }

const PROD_API = 'https://gta-quest-map.emergent.host/api';

function apiBase(): string {
  try {
    const b = String((api as any)?.defaults?.baseURL || '');
    if (/^https?:\\/\\//.test(b)) return b.replace(/\\/+$/, '');
  } catch (e) {}
  return PROD_API;
}

function apiHost(): string {
  try { return new URL(apiBase()).host; } catch (e) { return 'unknown'; }
}

async function postJson(path: string, payload: any): Promise<{ status: number; body: string }> {
  const res = await fetch(apiBase() + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  let body = '';
  try { body = (await res.text()).slice(0, 200); } catch (e) {}
  return { status: res.status, body };
}

function diag(playerId: string | null, step: string, detail?: string) {
  // Fire-and-forget; never blocks or crashes registration.
  try {
    postJson('/push/diag', { player_id: playerId, step, detail: detail || '' }).catch(() => {});
  } catch (e) {}
}

if (Notifications) {
  try {
    Notifications.setNotificationHandler({
      handleNotification: async () => ({
        shouldShowAlert: true,
        shouldShowBanner: true,
        shouldShowList: true,
        shouldPlaySound: true,
        shouldSetBadge: false,
      }),
    });
  } catch (e) {}
}

export default function PushNotifications() {
  const playerId = useGameStore((s: any) => s.playerId);
  const registeredRef = useRef<string | null>(null);
  const attemptsRef = useRef(0);
  const inFlightRef = useRef(false);
  const listenersRef = useRef(false);

  useEffect(() => {
    diag(playerId || null, 'mounted', 'platform=' + Platform.OS + ' api_host=' + apiHost() + ' notifications_module=' + (Notifications ? 'yes' : 'no'));
    if (!Notifications) return;
    if (!listenersRef.current) {
      listenersRef.current = true;
      try {
        Notifications.addNotificationResponseReceivedListener((response: any) => {
          try {
            const screen = response?.notification?.request?.content?.data?.screen;
            router.push(typeof screen === 'string' && screen ? screen : '/(tabs)');
          } catch (e) {}
        });
      } catch (e) {}
    }
    if (!playerId) {
      diag(null, 'no_player_id', 'waiting for login');
      return;
    }
    if (registeredRef.current === playerId) return;

    let cancelled = false;

    const attempt = async () => {
      if (cancelled || inFlightRef.current) return;
      if (registeredRef.current === playerId) return;
      if (attemptsRef.current >= 30) return;
      inFlightRef.current = true;
      attemptsRef.current += 1;
      const n = attemptsRef.current;
      try {
        if (Platform.OS === 'android') {
          try {
            await Notifications.setNotificationChannelAsync('default', {
              name: 'Street Legends',
              importance: Notifications.AndroidImportance?.MAX ?? 5,
              vibrationPattern: [0, 250, 250, 250],
            });
          } catch (e: any) {
            diag(playerId, 'channel_err', String(e?.message || e));
          }
        }
        const existing = await Notifications.getPermissionsAsync();
        let status = existing?.status;
        if (status !== 'granted') {
          const req = await Notifications.requestPermissionsAsync();
          status = req?.status;
        }
        diag(playerId, 'permission_status', 'attempt=' + n + ' status=' + String(status));
        if (status !== 'granted' || cancelled) return;

        let token: string | null = null;
        let tokenType = 'fcm';
        try {
          const deviceRes = await Notifications.getDevicePushTokenAsync();
          const raw = deviceRes?.data;
          token = typeof raw === 'string' ? raw : (raw ? String(raw) : null);
          diag(playerId, token ? 'device_token_ok' : 'device_token_empty',
               'type=' + String(deviceRes?.type) + ' len=' + String(token ? token.length : 0));
        } catch (e: any) {
          diag(playerId, 'device_token_err', String(e?.message || e));
          token = null;
        }
        if (!token) {
          tokenType = 'expo';
          try {
            const projectId = Constants?.expoConfig?.extra?.eas?.projectId;
            const tokenRes = projectId
              ? await Notifications.getExpoPushTokenAsync({ projectId })
              : await Notifications.getExpoPushTokenAsync();
            token = tokenRes?.data || null;
            diag(playerId, token ? 'expo_token_ok' : 'expo_token_empty',
                 'projectId=' + (projectId ? 'yes' : 'no') + ' len=' + String(token ? token.length : 0));
          } catch (e: any) {
            diag(playerId, 'expo_token_err', String(e?.message || e));
            token = null;
          }
        }
        if (!token || cancelled) return;
        try {
          const r = await postJson('/push/register', {
            player_id: playerId,
            token,
            platform: Platform.OS,
            token_type: tokenType,
          });
          diag(playerId, r.status >= 200 && r.status < 300 ? 'register_ok' : 'register_bad_status',
               'status=' + r.status + ' token_type=' + tokenType + ' body=' + r.body);
          if (r.status >= 200 && r.status < 300) {
            registeredRef.current = playerId;
          }
        } catch (e: any) {
          diag(playerId, 'register_err', String(e?.message || e) + ' api_host=' + apiHost());
        }
      } catch (e: any) {
        diag(playerId, 'attempt_err', String(e?.message || e));
      } finally {
        inFlightRef.current = false;
      }
    };

    attempt();
    const timer = setInterval(attempt, 60000);
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active') attempt();
    });
    return () => {
      cancelled = true;
      clearInterval(timer);
      try { sub.remove(); } catch (e) {}
    };
  }, [playerId]);

  return null;
}
"""


def main():
    appjson_path = Path("frontend/app.json")
    if not appjson_path.exists() or PACKAGE not in appjson_path.read_text(errors="ignore"):
        print("PUSH_DIAG_WRONG_PROJECT")
        sys.exit(1)

    # --- app.json: googleServicesFile + plugin + permission ---
    try:
        cfg = json.loads(appjson_path.read_text())
        expo = cfg.setdefault("expo", {})
        android = expo.setdefault("android", {})
        changed = False
        if android.get("googleServicesFile") != "./google-services.json":
            android["googleServicesFile"] = "./google-services.json"
            changed = True
            print("OK app.json googleServicesFile set")
        else:
            print("SKIP app.json googleServicesFile already set")
        perms = android.setdefault("permissions", [])
        if "android.permission.POST_NOTIFICATIONS" not in perms:
            perms.append("android.permission.POST_NOTIFICATIONS")
            changed = True
            print("OK app.json POST_NOTIFICATIONS added")
        else:
            print("SKIP app.json POST_NOTIFICATIONS present")
        plugins = expo.setdefault("plugins", [])
        names = [p if isinstance(p, str) else (p[0] if isinstance(p, list) and p else "") for p in plugins]
        if "expo-notifications" not in names:
            plugins.append("expo-notifications")
            changed = True
            print("OK app.json expo-notifications plugin added")
        else:
            print("SKIP app.json expo-notifications plugin present")
        if changed:
            appjson_path.write_text(json.dumps(cfg, indent=2) + "\n")
    except Exception as e:
        warnings.append(f"app.json repair failed: {e}")

    gs = Path("frontend/google-services.json")
    if gs.exists():
        try:
            data = json.loads(gs.read_text())
            pkgs = [c.get("client_info", {}).get("android_client_info", {}).get("package_name")
                    for c in data.get("client", [])]
            if PACKAGE in pkgs:
                print("OK frontend/google-services.json present, package matches")
            else:
                warnings.append(f"frontend/google-services.json present but package mismatch: {pkgs}")
        except Exception as e:
            warnings.append(f"frontend/google-services.json present but unparseable: {e}")
    else:
        warnings.append("frontend/google-services.json MISSING - run patch-google-services-v1.py before building, device token will fail without it")

    # --- Backend diag endpoints ---
    server = Path("backend/server.py")
    if server.exists():
        src = server.read_text(errors="ignore")
        if "PUSH_DIAG_V1" in src:
            print("SKIP backend diag block already present")
        else:
            anchor = "app.include_router(api_router)"
            if src.count(anchor) >= 1:
                src = src.replace(anchor, BACKEND_BLOCK.strip() + "\n\n" + anchor, 1)
                print("OK backend diag endpoints inserted")
            else:
                src = src.rstrip() + "\n" + BACKEND_BLOCK
                warnings.append("include_router anchor missing - diag block appended at end of server.py")
                print("OK backend diag endpoints appended (fallback)")
            server.write_text(src)
    else:
        warnings.append("backend/server.py not found")

    # --- Frontend component rewrite ---
    comp_path = Path("frontend/components/PushNotifications.tsx")
    comp_path.parent.mkdir(parents=True, exist_ok=True)
    if comp_path.exists() and "PUSH_DIAG_V1" in comp_path.read_text(errors="ignore"):
        print("SKIP PushNotifications component already diag-current")
    else:
        comp_path.write_text(COMPONENT)
        print("OK PushNotifications.tsx rewritten (diag + retry + api fallback)")

    # --- _layout mount check (report only; mount existed in live grep) ---
    layout = Path("frontend/app/_layout.tsx")
    if layout.exists():
        lt = layout.read_text(errors="ignore")
        if "PushNotifications" in lt:
            print("OK _layout.tsx references PushNotifications")
        else:
            warnings.append("_layout.tsx does not reference PushNotifications - component will not mount")
    else:
        warnings.append("frontend/app/_layout.tsx not found")

    for w in warnings:
        print("WARNING:", w)
    print("PUSH_DIAG_OK")


if __name__ == "__main__":
    main()
