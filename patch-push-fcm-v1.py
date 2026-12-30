"""Street Legends push delivery via direct FCM HTTP v1.

Bypasses Expo push service / EAS credentials: phone registers its raw
device (FCM) token, backend sends straight to fcm.googleapis.com using a
service-account key supplied ONLY via backend env FCM_SERVICE_ACCOUNT_JSON
(paste the whole JSON file contents as the env value in Emergent project
settings; never in chat, never in repo). Expo tokens still work as fallback
via exp.host. Requires patch-push-notifications-v1.py run first.
Run from /app (Street Legends project). Idempotent.
Marker: PUSH_FCM_OK / wrong project: PUSH_FCM_WRONG_PROJECT
"""
import json
import re
import sys
from pathlib import Path

PACKAGE = "com.emergent.streetempiretest.xfvyzd"
warnings = []

FCM_BLOCK = '''
# PUSH_FCM_V1: direct FCM HTTP v1 delivery (bypasses Expo push service).
# Service account JSON comes ONLY from env FCM_SERVICE_ACCOUNT_JSON.
import base64 as _fcm_base64
import json as _fcm_json
import time as _fcm_time

_push_last_result = {"fcm_sent": 0, "fcm_failed": 0, "expo_sent": 0,
                     "expo_failed": 0, "fcm_configured": False}
_fcm_token_cache = {"access_token": None, "expires_at": 0}


def _fcm_config():
    raw = os.environ.get("FCM_SERVICE_ACCOUNT_JSON", "") or ""
    raw = raw.strip()
    if not raw:
        return None
    try:
        if raw.startswith("/") and os.path.exists(raw):
            with open(raw) as fh:
                cfg = _fcm_json.load(fh)
        else:
            cfg = _fcm_json.loads(raw)
    except Exception as e:
        logger.warning("FCM_SERVICE_ACCOUNT_JSON is not valid JSON: %s", e)
        return None
    if not cfg.get("project_id") or not cfg.get("client_email") or not cfg.get("private_key"):
        logger.warning("FCM_SERVICE_ACCOUNT_JSON missing project_id/client_email/private_key")
        return None
    return cfg


def _fcm_b64url(data):
    return _fcm_base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _fcm_jwt(cfg, now=None):
    # RS256 JWT for OAuth2 service-account flow, signed with cryptography.
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    now = int(now or _fcm_time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    claims = {
        "iss": cfg["client_email"],
        "scope": "https://www.googleapis.com/auth/firebase.messaging",
        "aud": "https://oauth2.googleapis.com/token",
        "iat": now,
        "exp": now + 3600,
    }
    signing_input = (
        _fcm_b64url(_fcm_json.dumps(header, separators=(",", ":")).encode())
        + "."
        + _fcm_b64url(_fcm_json.dumps(claims, separators=(",", ":")).encode())
    )
    key = serialization.load_pem_private_key(
        cfg["private_key"].encode(), password=None)
    signature = key.sign(signing_input.encode(), padding.PKCS1v15(),
                         hashes.SHA256())
    return signing_input + "." + _fcm_b64url(signature)


async def _fcm_access_token(cfg):
    now = _fcm_time.time()
    if _fcm_token_cache["access_token"] and _fcm_token_cache["expires_at"] > now + 60:
        return _fcm_token_cache["access_token"]
    assertion = _fcm_jwt(cfg, now)
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(
            "https://oauth2.googleapis.com/token",
            data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                  "assertion": assertion})
    if r.status_code != 200:
        logger.warning("FCM OAuth token request failed: %s %s",
                       r.status_code, r.text[:300])
        return None
    payload = r.json() or {}
    token = payload.get("access_token")
    if token:
        _fcm_token_cache["access_token"] = token
        _fcm_token_cache["expires_at"] = now + int(payload.get("expires_in", 3600))
    return token


def _fcm_message(token, title, body, data=None):
    return {"message": {
        "token": token,
        "notification": {"title": title, "body": body},
        "data": {str(k): str(v) for k, v in (data or {}).items()},
        "android": {"priority": "HIGH",
                    "notification": {"channel_id": "default",
                                     "sound": "default"}},
    }}


def _fcm_error_code(payload):
    err = (payload or {}).get("error") or {}
    for detail in err.get("details") or []:
        if detail.get("errorCode"):
            return detail["errorCode"]
    return err.get("status") or ""


async def _fcm_send(tokens, title, body, data=None):
    # Returns (sent, failed, dead_tokens). Never raises.
    cfg = _fcm_config()
    if cfg is None:
        logger.warning(
            "FCM not configured: set FCM_SERVICE_ACCOUNT_JSON in backend env; "
            "%d fcm token(s) skipped", len(tokens))
        return 0, len(tokens), []
    try:
        access = await _fcm_access_token(cfg)
    except Exception as e:
        logger.warning("FCM OAuth failed: %s", e)
        access = None
    if not access:
        return 0, len(tokens), []
    url = ("https://fcm.googleapis.com/v1/projects/%s/messages:send"
           % cfg["project_id"])
    headers = {"Authorization": "Bearer " + access,
               "Content-Type": "application/json"}
    sent = 0
    failed = 0
    dead = []
    semaphore = _push_asyncio.Semaphore(20)

    async def _one(client, token):
        async with semaphore:
            try:
                r = await client.post(
                    url, json=_fcm_message(token, title, body, data),
                    headers=headers)
            except Exception as e:
                logger.warning("FCM send failed: %s", e)
                return "failed", None
            if r.status_code == 200:
                return "sent", None
            try:
                code = _fcm_error_code(r.json())
            except Exception:
                code = ""
            logger.warning("FCM send rejected: %s %s", r.status_code, code)
            if code in ("UNREGISTERED", "INVALID_ARGUMENT") or r.status_code == 404:
                return "failed", token
            return "failed", None

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            results = await _push_asyncio.gather(
                *[_one(client, t) for t in tokens])
    except Exception as e:
        logger.warning("FCM batch failed: %s", e)
        return 0, len(tokens), []
    for status, dead_token in results:
        if status == "sent":
            sent += 1
        else:
            failed += 1
            if dead_token:
                dead.append(dead_token)
    return sent, failed, dead


def _push_token_type(token, stored=None):
    if stored in ("fcm", "expo"):
        return stored
    if token.startswith("ExponentPushToken") or token.startswith("ExpoPushToken"):
        return "expo"
    return "fcm"


async def send_push(player_ids, title, body, data=None):
    # Push to players by id. FCM device tokens go direct to FCM HTTP v1;
    # Expo tokens go via exp.host. Returns total sent; per-channel counts
    # land in _push_last_result for broadcast/notify responses.
    result = {"fcm_sent": 0, "fcm_failed": 0, "expo_sent": 0,
              "expo_failed": 0, "fcm_configured": _fcm_config() is not None}
    _push_last_result.clear()
    _push_last_result.update(result)
    if not player_ids:
        return 0
    token_types = {}
    try:
        rows = await db.push_tokens.find(
            {"player_id": {"$in": list(player_ids)}}).to_list(5000)
        for r in rows:
            if r.get("token"):
                token_types[r["token"]] = _push_token_type(
                    r["token"], r.get("token_type"))
        players = await db.players.find(
            {"id": {"$in": list(player_ids)}},
            {"push_token": 1, "push_token_type": 1}).to_list(5000)
        for p in players:
            if p.get("push_token") and p["push_token"] not in token_types:
                token_types[p["push_token"]] = _push_token_type(
                    p["push_token"], p.get("push_token_type"))
    except Exception as e:
        logger.warning("push token lookup failed: %s", e)
        return 0
    fcm_tokens = [t for t, kind in token_types.items() if kind == "fcm"]
    expo_tokens = [t for t, kind in token_types.items() if kind == "expo"]
    dead = []
    if fcm_tokens:
        sent, failed, fcm_dead = await _fcm_send(fcm_tokens, title, body, data)
        result["fcm_sent"] = sent
        result["fcm_failed"] = failed
        dead.extend(fcm_dead)
    if expo_tokens:
        messages = [{"to": t, "title": title, "body": body,
                     "sound": "default", "channelId": "default",
                     "data": data or {}} for t in expo_tokens]
        sent, expo_dead = await _push_send_batch(messages)
        result["expo_sent"] = sent
        result["expo_failed"] = len(expo_tokens) - sent
        dead.extend(expo_dead)
    if dead:
        try:
            await db.push_tokens.delete_many({"token": {"$in": dead}})
            await db.players.update_many(
                {"push_token": {"$in": dead}},
                {"$unset": {"push_token": "", "push_token_type": ""}})
        except Exception:
            pass
    _push_last_result.clear()
    _push_last_result.update(result)
    return result["fcm_sent"] + result["expo_sent"]

'''

COMPONENT = '''import React, { useEffect, useRef } from 'react';
import { Platform } from 'react-native';
import { router } from 'expo-router';
import { useGameStore } from '../stores/gameStore';
import api from '../services/api';

// Push notifications: raw device (FCM) token is primary - backend sends
// direct to FCM HTTP v1, no Expo push service / EAS credentials needed.
// Expo token registered only as fallback if device token fails. Guarded:
// missing native module, denied permission, or Expo Go (remote push
// unsupported on Android SDK 53+) all fail silently.
let Notifications: any = null;
let Constants: any = null;
try { Notifications = require('expo-notifications'); } catch (e) { Notifications = null; }
try { Constants = require('expo-constants').default; } catch (e) { Constants = null; }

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
  const listenersRef = useRef(false);

  useEffect(() => {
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
    if (!playerId || registeredRef.current === playerId) return;
    let cancelled = false;
    (async () => {
      try {
        if (Platform.OS === 'android') {
          try {
            await Notifications.setNotificationChannelAsync('default', {
              name: 'Street Legends',
              importance: Notifications.AndroidImportance?.MAX ?? 5,
              vibrationPattern: [0, 250, 250, 250],
            });
          } catch (e) {}
        }
        const existing = await Notifications.getPermissionsAsync();
        let status = existing?.status;
        if (status !== 'granted') {
          const req = await Notifications.requestPermissionsAsync();
          status = req?.status;
        }
        if (status !== 'granted' || cancelled) return;
        let token: string | null = null;
        let tokenType = 'fcm';
        try {
          const deviceRes = await Notifications.getDevicePushTokenAsync();
          token = deviceRes?.data || null;
        } catch (e) {
          token = null;
        }
        if (!token) {
          tokenType = 'expo';
          const projectId = Constants?.expoConfig?.extra?.eas?.projectId;
          const tokenRes = projectId
            ? await Notifications.getExpoPushTokenAsync({ projectId })
            : await Notifications.getExpoPushTokenAsync();
          token = tokenRes?.data || null;
        }
        if (token && !cancelled) {
          await api.post('/push/register', {
            player_id: playerId,
            token,
            platform: Platform.OS,
            token_type: tokenType,
          });
          registeredRef.current = playerId;
        }
      } catch (e) {
        console.log('push registration skipped:', String(e));
      }
    })();
    return () => { cancelled = true; };
  }, [playerId]);

  return null;
}
'''


def main():
    appjson = Path("frontend/app.json")
    server = Path("backend/server.py")
    if not appjson.exists() or PACKAGE not in appjson.read_text(errors="ignore"):
        print("PUSH_FCM_WRONG_PROJECT")
        sys.exit(1)

    incomplete = False

    # --- Backend: FCM routing on top of push-notifications v1 block ---
    if server.exists():
        src = server.read_text(errors="ignore")
        orig = src
        if "PUSH_FCM_V1" in src:
            print("SKIP backend FCM block already present")
        elif "PUSH_NOTIF_V1" not in src:
            warnings.append(
                "push-notifications v1 block not found - run "
                "patch-push-notifications-v1.py first, then re-run this patch")
            incomplete = True
        else:
            # 1. Register body gains token_type.
            old = ("class PushRegisterBody(BaseModel):\n"
                   "    player_id: str\n"
                   "    token: str\n"
                   "    platform: Optional[str] = None")
            new = old + "\n    token_type: Optional[str] = None"
            if src.count(old) == 1:
                src = src.replace(old, new, 1)
                print("OK PushRegisterBody token_type added")
            else:
                warnings.append(f"PushRegisterBody anchor matched {src.count(old)}x")
                incomplete = True
            # 2. Register handler stores token_type (inferred when absent).
            old = ('                  "platform": body.platform, "updated_at": now}},')
            new = ('                  "platform": body.platform,\n'
                   '                  "token_type": (body.token_type or (\n'
                   '                      "expo" if token.startswith("ExponentPushToken")\n'
                   '                      else "fcm")),\n'
                   '                  "updated_at": now}},')
            if src.count(old) == 1:
                src = src.replace(old, new, 1)
                print("OK push_register stores token_type")
            else:
                warnings.append(f"push_register store anchor matched {src.count(old)}x")
                incomplete = True
            old = ('                                {"$set": {"push_token": token,\n'
                   '                                          "push_platform": body.platform}})')
            new = ('                                {"$set": {"push_token": token,\n'
                   '                                          "push_token_type": (body.token_type or (\n'
                   '                                              "expo" if token.startswith("ExponentPushToken")\n'
                   '                                              else "fcm")),\n'
                   '                                          "push_platform": body.platform}})')
            if src.count(old) == 1:
                src = src.replace(old, new, 1)
                print("OK legacy player token_type stored")
            else:
                warnings.append(f"legacy token store anchor matched {src.count(old)}x")
            # 3. Replace send_push with FCM-routing version (+ helpers).
            pattern = re.compile(
                r"async def send_push\(player_ids.*?"
                r"(?=\n@api_router\.post\(\"/push/register\"\))",
                re.DOTALL)
            matches = pattern.findall(src)
            if len(matches) == 1:
                src = pattern.sub(lambda m: FCM_BLOCK.strip() + "\n", src, count=1)
                print("OK send_push replaced with FCM routing version")
            else:
                warnings.append(f"send_push span matched {len(matches)}x")
                incomplete = True
            # 4. Broadcast/notify responses report per-channel counts.
            old = '    return {"ok": True, "players": len(player_ids), "sent": sent}'
            new = ('    return {"ok": True, "players": len(player_ids), "sent": sent,\n'
                   '            "fcm_sent": _push_last_result.get("fcm_sent", 0),\n'
                   '            "fcm_failed": _push_last_result.get("fcm_failed", 0),\n'
                   '            "expo_sent": _push_last_result.get("expo_sent", 0),\n'
                   '            "expo_failed": _push_last_result.get("expo_failed", 0),\n'
                   '            "fcm_configured": _push_last_result.get("fcm_configured", False)}')
            if src.count(old) == 1:
                src = src.replace(old, new, 1)
                print("OK broadcast response per-channel counts")
            else:
                warnings.append(f"broadcast return anchor matched {src.count(old)}x")
            old = '    return {"ok": True, "sent": sent}'
            new = ('    return {"ok": True, "sent": sent,\n'
                   '            "fcm_sent": _push_last_result.get("fcm_sent", 0),\n'
                   '            "fcm_failed": _push_last_result.get("fcm_failed", 0),\n'
                   '            "expo_sent": _push_last_result.get("expo_sent", 0),\n'
                   '            "expo_failed": _push_last_result.get("expo_failed", 0),\n'
                   '            "fcm_configured": _push_last_result.get("fcm_configured", False)}')
            if src.count(old) == 1:
                src = src.replace(old, new, 1)
                print("OK notify-player response per-channel counts")
            else:
                warnings.append(f"notify return anchor matched {src.count(old)}x")
        if src != orig:
            server.write_text(src)
    else:
        warnings.append("backend/server.py not found")
        incomplete = True

    # --- Frontend component: device token primary ---
    comp_path = Path("frontend/components/PushNotifications.tsx")
    comp_path.parent.mkdir(parents=True, exist_ok=True)
    if comp_path.exists():
        current = comp_path.read_text(errors="ignore")
        if "getDevicePushTokenAsync" in current and "token_type" in current:
            print("SKIP PushNotifications component already FCM-current")
        else:
            comp_path.write_text(COMPONENT)
            print("OK PushNotifications.tsx rewritten (device token primary)")
    else:
        comp_path.write_text(COMPONENT)
        print("OK PushNotifications.tsx written (device token primary)")

    for w in warnings:
        print("WARNING:", w)
    print("PUSH_FCM_INCOMPLETE" if incomplete else "PUSH_FCM_OK")


if __name__ == "__main__":
    main()
