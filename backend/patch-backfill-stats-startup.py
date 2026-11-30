#!/usr/bin/env python3
"""Street Legends backend: backfill AppSolutGroup's stats on startup. v3.

Why a startup hook: the Emergent terminal's MongoDB is a LOCAL test
database (host localhost, DB 'test_database', 97 players) - NOT the
production database. The production MongoDB (Atlas) is only reachable
from inside the backend process itself. So the backfill has to run
inside the backend, on startup, using the backend's own db connection.
No key, no secret, no extra curl.

What it does (once, on the next backend restart after Deploy):
- Finds AppSolutGroup (23bd9de5-32a6-4b6f-a4ba-8173e6dbf670).
- Computes the level target from his level (Lv.12 -> HP/EN 281, atk/def 17).
- Raises any stat below target; never lowers. Sets HP/EN to the new max.
- Logs BEFORE/AFTER. Idempotent: once at target, later restarts do
  nothing. Never raises (a failure is logged, backend still starts).

Run from /app:
  cd /app && curl -sL "https://raw.githubusercontent.com/hushmusicent/street-legends/main/backend/patch-backfill-stats-startup.py" -o backend/patch-backfill-stats-startup.py && python3 backend/patch-backfill-stats-startup.py

Then Deploy. The backfill runs when the backend restarts. Check the
backend logs for BACKFILL_STARTUP, or just reopen the app and look at
AppSolutGroup's HP/EN.

Marker: BACKFILL_STARTUP_OK
Idempotent: re-running reports SKIP if already applied.
"""
import sys
from pathlib import Path

PATH = Path("backend/server.py")
MARKER = "BACKFILL_STARTUP_OK"

ANCHOR = '''@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()'''

NEW = '''# BACKFILL_STARTUP: one-time raise of AppSolutGroup's stats to his
# level target. Runs inside the backend (production DB only). Idempotent.
async def _backfill_appsolutgroup_startup():
    try:
        pid = "23bd9de5-32a6-4b6f-a4ba-8173e6dbf670"
        player = await db.players.find_one({"id": pid})
        if not player:
            logger.warning("BACKFILL_STARTUP: AppSolutGroup not found")
            return
        level = int(player.get("level", 1))
        stats = player.get("stats", {}) or {}
        mh = 100
        me = 100
        for _ in range(max(0, level - 1)):
            mh = int(mh * 1.1)
            me = int(me * 1.1)
        atk = int(10 * (1.05 ** max(0, level - 1)))
        dfn = int(10 * (1.05 ** max(0, level - 1)))
        new_stats = {}
        for key, tgt in (("max_health", mh), ("max_energy", me),
                         ("attack", atk), ("defense", dfn)):
            new_stats[key] = max(int(stats.get(key, 0)), int(tgt))
        new_stats["health"] = new_stats["max_health"]
        new_stats["energy"] = new_stats["max_energy"]
        changed = {k: (int(stats.get(k, 0)), v) for k, v in new_stats.items()
                   if int(stats.get(k, 0)) != v}
        if not changed:
            logger.info("BACKFILL_STARTUP: AppSolutGroup already at/above target")
            return
        await db.players.update_one(
            {"id": pid}, {"$set": {f"stats.{k}": v for k, v in new_stats.items()}})
        logger.info(f"BACKFILL_STARTUP: AppSolutGroup Lv.{level} "
                    f"HP {new_stats['health']}/{new_stats['max_health']} "
                    f"EN {new_stats['energy']}/{new_stats['max_energy']} "
                    f"atk {new_stats['attack']} def {new_stats['defense']}")
    except Exception as e:
        logger.warning(f"BACKFILL_STARTUP failed: {e}")


@app.on_event("startup")
async def _backfill_startup_event():
    try:
        asyncio.create_task(_backfill_appsolutgroup_startup())
    except Exception:
        pass


@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()'''


def main():
    if not PATH.exists():
        print(f"ERROR: {PATH} not found. Run from /app.")
        sys.exit(1)
    src = PATH.read_text()
    if MARKER in src or "_backfill_appsolutgroup_startup" in src:
        print("SKIP: startup backfill already present")
        print(MARKER)
        return
    if src.count(ANCHOR) == 1:
        src = src.replace(ANCHOR, NEW, 1)
        print("OK: startup backfill added")
    else:
        print(f"WARNING: shutdown anchor matched {src.count(ANCHOR)}x - backfill NOT added")
        sys.exit(1)
    PATH.write_text(src)
    print(MARKER)


if __name__ == "__main__":
    main()
