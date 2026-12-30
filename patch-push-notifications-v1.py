"""Street Legends phone push notifications v1.
Daily comeback (inactive >24h, max 1/player/24h, cap 1000/run),
event broadcast (admin), rewards ready (territory income collectable).
Run from /app (Street Legends project). Idempotent.
Marker: PUSH_NOTIF_OK / wrong project: PUSH_NOTIF_WRONG_PROJECT
"""
import json
import re
import sys
from pathlib import Path

PACKAGE = "com.emergent.streetempiretest.xfvyzd"
warnings = []

BACKEND_BLOCK = '# PUSH_NOTIF_V1: phone push notifications (daily comeback, events, rewards ready)\nimport asyncio as _push_asyncio\n\nPUSH_EXPO_URL = "https://exp.host/--/api/v2/push/send"\n\nclass PushRegisterBody(BaseModel):\n    player_id: str\n    token: str\n    platform: Optional[str] = None\n\nclass PushBroadcastBody(BaseModel):\n    title: str\n    body: str\n    data: Optional[dict] = None\n\nclass PushNotifyPlayerBody(BaseModel):\n    player_id: str\n    title: str\n    body: str\n    data: Optional[dict] = None\n\ndef _push_admin_ok(request):\n    key = os.environ.get("ADMIN_SECRET_KEY", "") or globals().get("ADMIN_SECRET_KEY", "")\n    given = request.headers.get("x-admin-key", "") if request is not None else ""\n    return bool(key) and given == key\n\ndef _push_parse_dt_v1(value):\n    if value is None:\n        return None\n    if isinstance(value, datetime):\n        return value.replace(tzinfo=None)\n    try:\n        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)\n    except (ValueError, TypeError):\n        return None\n\nasync def _push_send_batch(messages):\n    """Send Expo push messages in batches of 100. Returns (sent, dead_tokens). Never raises."""\n    sent = 0\n    dead = []\n    try:\n        async with httpx.AsyncClient(timeout=20) as client:\n            for i in range(0, len(messages), 100):\n                chunk = messages[i:i + 100]\n                try:\n                    r = await client.post(PUSH_EXPO_URL, json=chunk,\n                                          headers={"Content-Type": "application/json",\n                                                   "Accept": "application/json"})\n                    tickets = (r.json() or {}).get("data", []) if r.status_code == 200 else []\n                except Exception as e:\n                    logger.warning("push send failed: %s", e)\n                    continue\n                for msg, ticket in zip(chunk, tickets):\n                    if ticket.get("status") == "ok":\n                        sent += 1\n                    elif (ticket.get("details") or {}).get("error") == "DeviceNotRegistered":\n                        dead.append(msg.get("to"))\n    except Exception as e:\n        logger.warning("push batch failed: %s", e)\n    if dead:\n        try:\n            await db.push_tokens.delete_many({"token": {"$in": dead}})\n            await db.players.update_many({"push_token": {"$in": dead}},\n                                         {"$unset": {"push_token": ""}})\n        except Exception:\n            pass\n    return sent, dead\n\nasync def send_push(player_ids, title, body, data=None):\n    """Push to players by id. Tokens from push_tokens collection + legacy player.push_token."""\n    if not player_ids:\n        return 0\n    tokens = set()\n    try:\n        rows = await db.push_tokens.find({"player_id": {"$in": list(player_ids)}}).to_list(5000)\n        tokens.update(r["token"] for r in rows if r.get("token"))\n        players = await db.players.find({"id": {"$in": list(player_ids)}},\n                                        {"push_token": 1}).to_list(5000)\n        tokens.update(p["push_token"] for p in players if p.get("push_token"))\n    except Exception as e:\n        logger.warning("push token lookup failed: %s", e)\n        return 0\n    messages = [{"to": t, "title": title, "body": body, "sound": "default",\n                 "data": data or {}} for t in tokens]\n    sent, _dead = await _push_send_batch(messages)\n    return sent\n\n@api_router.post("/push/register")\nasync def push_register(body: PushRegisterBody):\n    token = (body.token or "").strip()\n    if not token or not body.player_id:\n        raise HTTPException(status_code=400, detail="player_id and token required")\n    now = datetime.utcnow()\n    await db.push_tokens.update_one(\n        {"token": token},\n        {"$set": {"player_id": body.player_id, "token": token,\n                  "platform": body.platform, "updated_at": now}},\n        upsert=True)\n    await db.players.update_one({"id": body.player_id},\n                                {"$set": {"push_token": token,\n                                          "push_platform": body.platform}})\n    return {"ok": True}\n\n@api_router.post("/push/broadcast")\nasync def push_broadcast(body: PushBroadcastBody, request: Request):\n    if not _push_admin_ok(request):\n        raise HTTPException(status_code=403, detail="Invalid admin key")\n    rows = await db.push_tokens.find({}, {"player_id": 1}).to_list(10000)\n    player_ids = sorted({r["player_id"] for r in rows if r.get("player_id")})\n    if not player_ids:\n        players = await db.players.find({"push_token": {"$exists": True, "$ne": ""}},\n                                        {"id": 1}).to_list(10000)\n        player_ids = [p["id"] for p in players]\n    sent = await send_push(player_ids, body.title, body.body,\n                           body.data or {"type": "event"})\n    return {"ok": True, "players": len(player_ids), "sent": sent}\n\n@api_router.post("/push/notify-player")\nasync def push_notify_player(body: PushNotifyPlayerBody, request: Request):\n    if not _push_admin_ok(request):\n        raise HTTPException(status_code=403, detail="Invalid admin key")\n    sent = await send_push([body.player_id], body.title, body.body,\n                           body.data or {"type": "reward"})\n    return {"ok": True, "sent": sent}\n\ndef _push_comeback_due(player, now):\n    last_active = _push_parse_dt_v1(player.get("last_active"))\n    if last_active is None or (now - last_active).total_seconds() < 24 * 3600:\n        return False\n    last_push = _push_parse_dt_v1(player.get("last_comeback_push_at"))\n    if last_push is not None and (now - last_push).total_seconds() < 24 * 3600:\n        return False\n    return True\n\nasync def _push_hourly_run():\n    now = datetime.utcnow()\n    sent_total = 0\n    # Daily comeback: inactive >24h, max one per player per 24h, cap 1000/run.\n    try:\n        rows = await db.push_tokens.find({}, {"player_id": 1}).to_list(10000)\n        token_ids = {r["player_id"] for r in rows if r.get("player_id")}\n        players = await db.players.find(\n            {"$or": [{"id": {"$in": list(token_ids)}},\n                     {"push_token": {"$exists": True, "$ne": ""}}]},\n            {"id": 1, "name": 1, "last_active": 1, "last_comeback_push_at": 1}).to_list(10000)\n        due = [p for p in players if _push_comeback_due(p, now)][:1000]\n        claimed = []\n        for p in due:\n            # Atomic claim so multiple workers / old daily loop don\'t double-send.\n            res = await db.players.update_one(\n                {"id": p["id"],\n                 "$or": [{"last_comeback_push_at": {"$exists": False}},\n                         {"last_comeback_push_at": None},\n                         {"last_comeback_push_at": {"$lt": (now - timedelta(hours=24)).isoformat()}}]},\n                {"$set": {"last_comeback_push_at": now.isoformat()}})\n            if res.modified_count:\n                claimed.append(p["id"])\n        if claimed:\n            sent_total += await send_push(\n                claimed, "Street Legends misses you!",\n                "Your streets are waiting. Come back and collect your rewards!",\n                {"type": "comeback", "screen": "/(tabs)"})\n    except Exception as e:\n        logger.warning("push comeback run failed: %s", e)\n    # Rewards ready: territory income collectable (24h since last collect).\n    try:\n        ready_owners = set()\n        terrs = await db.territories.find(\n            {"owner_id": {"$exists": True, "$ne": None}},\n            {"owner_id": 1, "last_income_collected": 1}).to_list(5000)\n        for t in terrs:\n            last = _push_parse_dt_v1(t.get("last_income_collected"))\n            if last is None or (now - last).total_seconds() >= 24 * 3600:\n                ready_owners.add(t["owner_id"])\n        for pid in list(ready_owners)[:1000]:\n            res = await db.players.update_one(\n                {"id": pid,\n                 "$or": [{"last_reward_push_at": {"$exists": False}},\n                         {"last_reward_push_at": None},\n                         {"last_reward_push_at": {"$lt": (now - timedelta(hours=24)).isoformat()}}]},\n                {"$set": {"last_reward_push_at": now.isoformat()}})\n            if res.modified_count:\n                sent_total += await send_push(\n                    [pid], "Rewards ready!",\n                    "Your territory income is ready to collect in Street Legends.",\n                    {"type": "reward", "screen": "/(tabs)"})\n    except Exception as e:\n        logger.warning("push rewards run failed: %s", e)\n    return sent_total\n\nasync def _push_hourly_loop():\n    while True:\n        try:\n            await _push_hourly_run()\n        except Exception as e:\n            logger.warning("push hourly loop failed: %s", e)\n        await _push_asyncio.sleep(3600)\n\n@app.on_event("startup")\nasync def _push_startup():\n    _push_asyncio.create_task(_push_hourly_loop())\n    logger.info("push notifications hourly loop started")\n\n'

COMPONENT = "import React, { useEffect, useRef } from 'react';\nimport { Platform } from 'react-native';\nimport { router } from 'expo-router';\nimport { useGameStore } from '../stores/gameStore';\nimport api from '../services/api';\n\n// Push notifications (Expo). Guarded: missing native module, denied\n// permission, or Expo Go (remote push unsupported on Android SDK 53+)\n// all fail silently - the game keeps working.\nlet Notifications: any = null;\nlet Constants: any = null;\ntry { Notifications = require('expo-notifications'); } catch (e) { Notifications = null; }\ntry { Constants = require('expo-constants').default; } catch (e) { Constants = null; }\n\nif (Notifications) {\n  try {\n    Notifications.setNotificationHandler({\n      handleNotification: async () => ({\n        shouldShowAlert: true,\n        shouldShowBanner: true,\n        shouldShowList: true,\n        shouldPlaySound: true,\n        shouldSetBadge: false,\n      }),\n    });\n  } catch (e) {}\n}\n\nexport default function PushNotifications() {\n  const playerId = useGameStore((s: any) => s.playerId);\n  const registeredRef = useRef<string | null>(null);\n  const listenersRef = useRef(false);\n\n  useEffect(() => {\n    if (!Notifications) return;\n    if (!listenersRef.current) {\n      listenersRef.current = true;\n      try {\n        Notifications.addNotificationResponseReceivedListener((response: any) => {\n          try {\n            const screen = response?.notification?.request?.content?.data?.screen;\n            router.push(typeof screen === 'string' && screen ? screen : '/(tabs)');\n          } catch (e) {}\n        });\n      } catch (e) {}\n    }\n    if (!playerId || registeredRef.current === playerId) return;\n    let cancelled = false;\n    (async () => {\n      try {\n        if (Platform.OS === 'android') {\n          try {\n            await Notifications.setNotificationChannelAsync('default', {\n              name: 'Street Legends',\n              importance: Notifications.AndroidImportance?.MAX ?? 5,\n              vibrationPattern: [0, 250, 250, 250],\n            });\n          } catch (e) {}\n        }\n        const existing = await Notifications.getPermissionsAsync();\n        let status = existing?.status;\n        if (status !== 'granted') {\n          const req = await Notifications.requestPermissionsAsync();\n          status = req?.status;\n        }\n        if (status !== 'granted' || cancelled) return;\n        const projectId = Constants?.expoConfig?.extra?.eas?.projectId;\n        const tokenRes = projectId\n          ? await Notifications.getExpoPushTokenAsync({ projectId })\n          : await Notifications.getExpoPushTokenAsync();\n        const token = tokenRes?.data;\n        if (token && !cancelled) {\n          await api.post('/push/register', {\n            player_id: playerId,\n            token,\n            platform: Platform.OS,\n          });\n          registeredRef.current = playerId;\n        }\n      } catch (e) {\n        // Expo Go / no projectId / no FCM: log only, never crash.\n        console.log('push registration skipped:', String(e));\n      }\n    })();\n    return () => { cancelled = true; };\n  }, [playerId]);\n\n  return null;\n}\n"

def main():
    appjson = Path("frontend/app.json")
    server = Path("backend/server.py")
    if not appjson.exists() or PACKAGE not in appjson.read_text(errors="ignore"):
        print("PUSH_NOTIF_WRONG_PROJECT")
        sys.exit(1)

    # --- Backend ---
    if server.exists():
        src = server.read_text(errors="ignore")
        orig = src
        if "PUSH_NOTIF_V1" in src:
            print("SKIP backend push block already present")
        else:
            if not re.search(r"from fastapi import[^\n]*\bRequest\b", src):
                src, n = re.subn(r"from fastapi import ([^\n]+)",
                                 lambda m: "from fastapi import " + m.group(1).rstrip() + ", Request",
                                 src, count=1)
                if n:
                    print("OK added Request import")
                else:
                    src = "from fastapi import Request\n" + src
                    warnings.append("fastapi import anchor missed, prepended Request import")
            anchor = "app.include_router(api_router)"
            if anchor in src:
                src = src.replace(anchor, BACKEND_BLOCK + "\n" + anchor, 1)
                print("OK backend push block inserted before router include")
            else:
                src = src + "\n" + BACKEND_BLOCK
                warnings.append("include_router anchor missed, appended backend block")
        if src != orig:
            server.write_text(src)
    else:
        warnings.append("backend/server.py not found")

    # --- Frontend component ---
    comp_path = Path("frontend/components/PushNotifications.tsx")
    comp_path.parent.mkdir(parents=True, exist_ok=True)
    if comp_path.exists() and "/push/register" in comp_path.read_text(errors="ignore"):
        print("SKIP PushNotifications component already current")
    else:
        comp_path.write_text(COMPONENT)
        print("OK PushNotifications.tsx written")

    # --- Mount in root layout ---
    layout = Path("frontend/app/_layout.tsx")
    if layout.exists():
        lsrc = layout.read_text(errors="ignore")
        if "<PushNotifications" in lsrc:
            print("SKIP PushNotifications already mounted")
        else:
            if "PushNotifications" not in lsrc:
                lsrc, n = re.subn(r"(import [^\n]+\n)", r"\1import PushNotifications from '../components/PushNotifications';\n", lsrc, count=1)
                if not n:
                    warnings.append("layout import anchor missed")
            for anchor in ("<GameToastProvider />", "<AdMobBanner />", "</View>"):
                if anchor in lsrc:
                    lsrc = lsrc.replace(anchor, "<PushNotifications />\n        " + anchor, 1)
                    print("OK PushNotifications mounted in _layout")
                    break
            else:
                warnings.append("layout mount anchor missed")
            layout.write_text(lsrc)
    else:
        warnings.append("frontend/app/_layout.tsx not found")

    # --- app.json: notifications plugin + POST_NOTIFICATIONS permission ---
    try:
        data = json.loads(appjson.read_text())
        expo = data.setdefault("expo", {})
        plugins = expo.setdefault("plugins", [])
        names = [p if isinstance(p, str) else (p[0] if p else "") for p in plugins]
        if "expo-notifications" not in names:
            plugins.append(["expo-notifications", {"icon": "./assets/images/icon.png", "color": "#e74c3c"}])
            print("OK expo-notifications plugin added")
        else:
            print("SKIP expo-notifications plugin present")
        android = expo.setdefault("android", {})
        perms = android.setdefault("permissions", [])
        if "android.permission.POST_NOTIFICATIONS" not in perms:
            perms.append("android.permission.POST_NOTIFICATIONS")
            print("OK POST_NOTIFICATIONS permission added")
        if Path("frontend/google-services.json").exists():
            android["googleServicesFile"] = "./google-services.json"
            print("OK googleServicesFile wired")
        else:
            print("NOTE google-services.json not in frontend/ yet - add before Android build")
        appjson.write_text(json.dumps(data, indent=2) + "\n")
    except Exception as e:
        warnings.append(f"app.json update failed: {e}")

    for w in warnings:
        print("WARNING:", w)
    print("PUSH_NOTIF_OK")

if __name__ == "__main__":
    main()
