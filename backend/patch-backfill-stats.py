#!/usr/bin/env python3
"""Street Legends backend: one-time backfill - raise an under-leveled
player's stats to what their level should give.

AppSolutGroup (Lv.12) is at HP 96 / EN 100 / atk 10 / def 8, far below
what Lv.12 should be, because mission level-ups never boosted stats.
The v2 patch fixes FUTURE level-ups; this fixes the CURRENT numbers.

Target for a level L (same formulas as the level-up code):
- max_health / max_energy: start 100, *1.1 per level-up, int() each step,
  (L-1) steps. Lv.12 -> 281.
- attack / defense: int(10 * 1.05^(L-1)) computed once at the end
  (the per-step int() in the level-up code can never grow 10 -> 10,
  so the backfill uses the end value). Lv.12 -> 17.
- health / energy: set to the new max (full restore).
- speed / luck: NOT touched (gear-derived, already above base).

Safety: only RAISES stats, never lowers them. If a stat is already at
or above the computed target, it is left alone. Prints before/after.

Usage (run from /app, backend terminal - needs MONGO_URL + DB_NAME,
which the backend env already has):
  cd /app && curl -sL "https://raw.githubusercontent.com/hushmusicent/street-legends/main/backend/patch-backfill-stats.py" -o backend/patch-backfill-stats.py && python3 backend/patch-backfill-stats.py [player_id]

Default player: AppSolutGroup 23bd9de5-32a6-4b6f-a4ba-8173e6dbf670.
No Deploy needed - this writes the database directly; the new numbers
show on the next app refresh.

Marker: BACKFILL_STATS_OK
Idempotent: re-running reports SKIP (already at/above target).
"""
import asyncio
import os
import sys
from pathlib import Path

PLAYER_ID = sys.argv[1] if len(sys.argv) > 1 else "23bd9de5-32a6-4b6f-a4ba-8173e6dbf670"
MARKER = "BACKFILL_STATS_OK"


def _load_env():
    """MONGO_URL / DB_NAME from env, else from a .env file if present."""
    url = os.environ.get("MONGO_URL", "")
    db = os.environ.get("DB_NAME", "")
    if url and db:
        return url, db
    for p in (Path("backend/.env"), Path(".env"), Path("backend/.env.example")):
        if not p.exists():
            continue
        for line in p.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k == "MONGO_URL" and not url:
                url = v
            if k == "DB_NAME" and not db:
                db = v
    return url, db


def _target_stats(level: int) -> dict:
    """Level-appropriate stats, matching the level-up formulas."""
    mh = 100
    me = 100
    for _ in range(max(0, level - 1)):
        mh = int(mh * 1.1)
        me = int(me * 1.1)
    atk = int(10 * (1.05 ** max(0, level - 1)))
    dfn = int(10 * (1.05 ** max(0, level - 1)))
    return {"max_health": mh, "max_energy": me, "attack": atk, "defense": dfn}


async def main():
    try:
        from motor.motor_asyncio import AsyncIOMotorClient
    except ImportError:
        print("BACKFILL_STATS_FAILED: motor not installed (run from /app backend env)")
        sys.exit(1)

    url, db_name = _load_env()
    if not url or not db_name:
        print("BACKFILL_STATS_FAILED: MONGO_URL / DB_NAME not found in env or .env")
        sys.exit(1)

    client = AsyncIOMotorClient(url)
    db = client[db_name]
    player = await db.players.find_one({"id": PLAYER_ID})
    if not player:
        print(f"BACKFILL_STATS_FAILED: player {PLAYER_ID} not found")
        sys.exit(1)

    level = int(player.get("level", 1))
    stats = player.get("stats", {}) or {}
    target = _target_stats(level)

    new_stats = {}
    for key in ("max_health", "max_energy", "attack", "defense"):
        cur = int(stats.get(key, 0))
        new_stats[key] = max(cur, int(target[key]))
    # Full restore to the new maxes.
    new_stats["health"] = new_stats["max_health"]
    new_stats["energy"] = new_stats["max_energy"]

    changed = {
        k: (int(stats.get(k, 0)), v)
        for k, v in new_stats.items()
        if int(stats.get(k, 0)) != v
    }
    name = player.get("name", PLAYER_ID)
    print(f"Player: {name} (Lv.{level})")
    print(f"Before: HP {stats.get('health')}/{stats.get('max_health')} "
          f"EN {stats.get('energy')}/{stats.get('max_energy')} "
          f"atk {stats.get('attack')} def {stats.get('defense')}")
    if not changed:
        print("SKIP: stats already at/above level target")
        print(MARKER)
        return

    update = {f"stats.{k}": v for k, v in new_stats.items()}
    await db.players.update_one({"id": PLAYER_ID}, {"$set": update})
    print(f"After:  HP {new_stats['health']}/{new_stats['max_health']} "
          f"EN {new_stats['energy']}/{new_stats['max_energy']} "
          f"atk {new_stats['attack']} def {new_stats['defense']}")
    print("OK: backfilled " + ", ".join(f"{k} {a}->{b}" for k, (a, b) in changed.items()))
    print(MARKER)


if __name__ == "__main__":
    asyncio.run(main())
