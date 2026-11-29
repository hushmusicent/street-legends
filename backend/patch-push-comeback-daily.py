"""Street Legends backend: run the 'come back' push every day.
Run from /app: python3 backend/patch-push-comeback-daily.py
Idempotent - safe to re-run.

What it adds:
- A background loop started in startup_event that calls the EXISTING
  _push_comeback_run(days=1) once a day: players inactive for >= 1 day
  with a stored Expo push token get one "Street Legends misses you!"
  nudge. First run 60 seconds after startup (so a Deploy can be
  verified the same day), then every 24 hours.
- No admin key needed: the loop calls the function directly inside the
  trusted backend process instead of going through the HTTP endpoint,
  so ADMIN_SECRET_KEY never leaves Emergent and is never pasted in chat.
- Anti-spam is unchanged: _push_comeback_run skips anyone already
  nudged within the same 1-day window (last_comeback_push_at), so a
  player gets at most one nudge a day, and a backend restart can never
  re-nudge the same players. Cap 1000 players per run.

User decision behind this: 2026-11-28 "Everyday instead of 3 days"
(the comeback threshold was 3 days; it is now 1 day, run daily).

Preconditions (checked first, fails LOUDLY if missing):
- The push-notifications patch must already be in backend/server.py
  (_push_comeback_run + the /admin/push-comeback endpoint). If it is
  not, this patch prints PUSH_COMEBACK_DAILY_FAILED and exits 1
  instead of printing OK - run patch-push-notifications.py first.
- startup_event must exist so the loop can be started on boot.

Needs a Deploy in Emergent after running: the loop only starts when
the backend restarts. It reaches only players with a stored Expo push
token (Expo Go players who allowed notifications). Play Store players
get nothing until the separate FCM google-services.json step is done.
"""
import sys
from pathlib import Path

PATH = Path("backend/server.py")

# ---- The daily loop (inserted after _push_comeback_run) ----
LOOP_ANCHOR = '''    return {"ok": True, "sent": sent, "skipped": skipped}


@api_router.post("/admin/push-comeback")'''

LOOP_ANCHOR_FALLBACK = '''@api_router.post("/admin/push-comeback")'''

LOOP_CODE = '''    return {"ok": True, "sent": sent, "skipped": skipped}


async def _push_comeback_daily_loop():
    """Daily comeback nudge: every 24h, nudge players inactive >= 1 day.
    First run 60s after startup so a Deploy can be verified the same day.
    Internal call - no admin key needed (runs inside the trusted process).
    Anti-spam lives in _push_comeback_run (last_comeback_push_at). Never raises."""
    await asyncio.sleep(60)
    while True:
        try:
            result = await _push_comeback_run(days=1)
            logger.info(f"PUSH_COMEBACK_DAILY run: {result}")
        except Exception as e:
            logger.warning(f"PUSH_COMEBACK_DAILY run failed: {e}")
        await asyncio.sleep(24 * 60 * 60)


@api_router.post("/admin/push-comeback")'''

LOOP_CODE_FALLBACK = '''async def _push_comeback_daily_loop():
    """Daily comeback nudge: every 24h, nudge players inactive >= 1 day.
    First run 60s after startup so a Deploy can be verified the same day.
    Internal call - no admin key needed (runs inside the trusted process).
    Anti-spam lives in _push_comeback_run (last_comeback_push_at). Never raises."""
    await asyncio.sleep(60)
    while True:
        try:
            result = await _push_comeback_run(days=1)
            logger.info(f"PUSH_COMEBACK_DAILY run: {result}")
        except Exception as e:
            logger.warning(f"PUSH_COMEBACK_DAILY run failed: {e}")
        await asyncio.sleep(24 * 60 * 60)


@api_router.post("/admin/push-comeback")'''

# ---- Start the loop in startup_event ----
STARTUP_ANCHOR = '''    except Exception as e:
        logger.warning(f"Storage initialization failed on startup: {e}")'''

STARTUP_NEW = '''    except Exception as e:
        logger.warning(f"Storage initialization failed on startup: {e}")
    # PUSH_COMEBACK_DAILY: daily 'come back' nudge (inactive >= 1 day).
    # Internal call, no admin key needed. First run 60s after startup.
    asyncio.create_task(_push_comeback_daily_loop())'''


def main():
    if not PATH.exists():
        print("PUSH_COMEBACK_DAILY_FAILED: backend/server.py not found. Run from /app.")
        sys.exit(1)
    src = PATH.read_text()
    failed = []

    # Precondition: the push-notifications patch must already be here.
    if "_push_comeback_run" not in src or "PUSH_COMEBACK_DAYS_DEFAULT" not in src:
        print("PUSH_COMEBACK_DAILY_FAILED: push-notifications patch not found in "
              "backend/server.py (no _push_comeback_run). Run "
              "backend/patch-push-notifications.py first, then re-run this patch.")
        sys.exit(1)

    # Step 1 (best effort): make sure asyncio is imported. The push hooks
    # already need it, so this is belt-and-braces; never fatal on its own.
    if "import asyncio" not in src:
        if src.count("import os\n") == 1:
            src = src.replace("import os\n", "import os\nimport asyncio\n", 1)
            print("OK: added import asyncio")
        elif src.count("import logging\n") == 1:
            src = src.replace("import logging\n", "import logging\nimport asyncio\n", 1)
            print("OK: added import asyncio")
        else:
            print("WARNING: could not add 'import asyncio' (no unique anchor) - "
                  "continuing, the push hooks already use asyncio")

    # Step 2 (required): insert the daily loop after _push_comeback_run.
    if "_push_comeback_daily_loop" in src:
        print("SKIP: daily comeback loop (already present)")
    elif src.count(LOOP_ANCHOR) == 1:
        src = src.replace(LOOP_ANCHOR, LOOP_CODE, 1)
        print("OK: daily comeback loop added")
    elif src.count(LOOP_ANCHOR_FALLBACK) == 1:
        src = src.replace(LOOP_ANCHOR_FALLBACK, LOOP_CODE_FALLBACK, 1)
        print("OK: daily comeback loop added (fallback anchor)")
    else:
        failed.append("daily loop anchor not found")

    # Step 3 (required): start the loop in startup_event.
    if "asyncio.create_task(_push_comeback_daily_loop())" in src:
        print("SKIP: startup hook (already present)")
    elif src.count(STARTUP_ANCHOR) == 1:
        src = src.replace(STARTUP_ANCHOR, STARTUP_NEW, 1)
        print("OK: startup hook added")
    else:
        failed.append("startup_event anchor not found")

    if failed:
        print("PUSH_COMEBACK_DAILY_FAILED: " + "; ".join(failed) +
              ". Nothing was written - check that backend/server.py matches "
              "the push-notifications patch, then re-run.")
        sys.exit(1)
    PATH.write_text(src)
    print("PUSH_COMEBACK_DAILY_OK")


if __name__ == "__main__":
    main()
