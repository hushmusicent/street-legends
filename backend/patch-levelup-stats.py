#!/usr/bin/env python3
"""Street Legends backend: make power grow with level on EVERY level-up.

Problem (verified live 2026-11-30):
- Energy NEVER grows: max_energy is 100 for every player, Lv.12 or Lv.17.
  No level-up path raises it.
- HP/attack/defense only grow on battle-win level-ups (+10% max HP,
  +5% attack, +5% defense). Mission-complete level-ups raise only the
  level number and xp_to_next - no stat boost at all. So a player who
  levels mostly on missions stays near base stats (AppSolutGroup Lv.12:
  max HP 96, attack 10, defense 8 - below/near the 100/10/10 base).

Fix (backend only, forward-only - existing stats grow from the NEXT
level-up onward):
- Battle-win level-up: also +10% max_energy.
- Mission-complete level-up: same boosts as battle - +10% max_health,
  +10% max_energy, +5% attack, +5% defense.

Run from /app:
  cd /app && curl -sL "https://raw.githubusercontent.com/hushmusicent/street-legends/main/backend/patch-levelup-stats.py" -o backend/patch-levelup-stats.py && python3 backend/patch-levelup-stats.py

Then Deploy (backend only).

Marker: LEVELUP_STATS_OK
Idempotent: re-running reports SKIP if already applied.
"""
import re
import sys
from pathlib import Path

PATH = Path("backend/server.py")
MARKER = "LEVELUP_STATS_OK"

# Battle path: the max_health line (inside the battle win handler, uses
# player_stats). Insert the max_energy line directly after it.
BATTLE_RE = re.compile(
    r'(?P<indent>[ \t]*)update_data\["stats\.max_health"\]\s*=\s*int\(player_stats\["max_health"\]\s*\*\s*1\.1\)\n'
)
BATTLE_DONE = 'int(player_stats["max_energy"] * 1.1)'

# Mission path: the mission-complete level-up block. Anchored on the
# trailing "# Remove from player's active missions" so it can NEVER match
# the battle block (which has stats lines right after xp_to_next instead).
MISSION_RE = re.compile(
    r'(?P<head>[ \t]*if level_up:\n'
    r'[ \t]*new_level = player\["level"\] \+ 1\n'
    r'[ \t]*update_data\["level"\] = new_level\n'
    r'[ \t]*update_data\["xp_to_next"\] = calculate_xp_to_level\(new_level\)\n)'
    r'(?P<tail>[ \t]*\n[ \t]*# Remove from player\'s active missions\n)'
)
MISSION_DONE = 'int(player["stats"]["max_health"] * 1.1)'


def main():
    if not PATH.exists():
        print(f"ERROR: {PATH} not found. Run from /app.")
        sys.exit(1)
    src = PATH.read_text()
    orig = src

    # --- Step 1: battle-win level-up - add max_energy +10% ---
    if BATTLE_DONE in src:
        print("SKIP: battle level-up already grants max_energy")
    else:
        m = BATTLE_RE.search(src)
        if not m:
            print("WARNING: battle max_health line not found - battle step skipped")
        else:
            indent = m.group("indent")
            insert = (
                indent
                + 'update_data["stats.max_energy"] = int(player_stats["max_energy"] * 1.1)\n'
            )
            src = src[: m.end()] + insert + src[m.end() :]
            print("OK: battle level-up now grants +10% max_energy")

    # --- Step 2: mission-complete level-up - add all four boosts ---
    if MISSION_DONE in src:
        print("SKIP: mission level-up already grants stat boosts")
    else:
        m = MISSION_RE.search(src)
        if not m:
            print("WARNING: mission level-up block not found - mission step skipped")
        else:
            head = m.group("head")
            inner = re.search(r"\n([ \t]*)new_level", head).group(1)
            boosts = (
                inner + 'update_data["stats.max_health"] = int(player["stats"]["max_health"] * 1.1)\n'
                + inner + 'update_data["stats.max_energy"] = int(player["stats"]["max_energy"] * 1.1)\n'
                + inner + 'update_data["stats.attack"] = int(player["stats"]["attack"] * 1.05)\n'
                + inner + 'update_data["stats.defense"] = int(player["stats"]["defense"] * 1.05)\n'
            )
            src = src[: m.start()] + head + boosts + m.group("tail") + src[m.end() :]
            print("OK: mission level-up now grants +10% HP/EN, +5% attack/defense")

    if src != orig:
        PATH.write_text(src)
    print(MARKER)


if __name__ == "__main__":
    main()
