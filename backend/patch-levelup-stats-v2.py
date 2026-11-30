#!/usr/bin/env python3
"""Street Legends backend: make power grow with level on EVERY level-up. v2.

v1 failed in /app: the live code uses player["stats"] (not player_stats)
and has a robbery_mult decay line neither copy had. v2 is built from the
exact live lines (sed 3487-3500 and 6174-6190, 2026-11-30).

Problem (verified live 2026-11-30):
- Energy NEVER grows: max_energy is 100 for every player, Lv.12 or Lv.17.
- HP/attack/defense only grow on battle-win level-ups (+10% max HP,
  +5% attack, +5% defense). Mission-complete level-ups raise only the
  level number and xp_to_next - no stat boost at all.

Fix (backend only, forward-only - existing stats grow from the NEXT
level-up onward):
- Battle-win level-up: also +10% max_energy.
- Mission-complete level-up: same boosts as battle - +10% max_health,
  +10% max_energy, +5% attack, +5% defense.

Live blocks (from /app, 2026-11-30):
- Battle (3487, 12-space indent): if level_up -> ... -> robbery_mult ->
  max_health -> attack -> defense -> combat_log.append("LEVEL UP! ...").
- Mission (6174, 4-space indent): if level_up -> ... -> robbery_mult ->
  (blank) -> "# Remove from player's active missions".

Run from /app:
  cd /app && curl -sL "https://raw.githubusercontent.com/hushmusicent/street-legends/main/backend/patch-levelup-stats-v2.py" -o backend/patch-levelup-stats-v2.py && python3 backend/patch-levelup-stats-v2.py

Then Deploy (backend only).

Marker: LEVELUP_STATS_V2_OK
Idempotent: re-running reports SKIP if already applied.
"""
import re
import sys
from pathlib import Path

PATH = Path("backend/server.py")
MARKER = "LEVELUP_STATS_V2_OK"

# Battle block: 12-space `if level_up:` through the combat_log line.
# Unique because only the battle block ends with combat_log.append.
BATTLE_RE = re.compile(
    r'(?P<block>'
    r'^            if level_up:\n'
    r'(?:.*\n)*?'
    r'[ \t]*combat_log\.append\(f"LEVEL UP! You are now level \{new_level\}!"\)\n)',
    re.MULTILINE,
)

# Mission block: 4-space `if level_up:` through the "# Remove from
# player's active missions" line. Unique because only the mission block
# has that comment, and the 4-space indent separates it from battle.
MISSION_RE = re.compile(
    r'(?P<block>'
    r'^    if level_up:\n'
    r'(?:.*\n)*?'
    r'[ \t]*# Remove from player\'s active missions\n)',
    re.MULTILINE,
)


def _insert_after(line_re, block, insert_text):
    """Insert insert_text right after the first line matching line_re."""
    m = line_re.search(block)
    if not m:
        return None
    return block[: m.end()] + insert_text + block[m.end() :]


def main():
    if not PATH.exists():
        print(f"ERROR: {PATH} not found. Run from /app.")
        sys.exit(1)
    src = PATH.read_text()
    orig = src

    # --- Step 1: battle-win level-up - add max_energy +10% ---
    m = BATTLE_RE.search(src)
    if not m:
        print("WARNING: battle level-up block not found - battle step skipped")
    else:
        block = m.group("block")
        if "stats.max_energy" in block:
            print("SKIP: battle level-up already grants max_energy")
        else:
            mh_re = re.compile(
                r'[ \t]*update_data\["stats\.max_health"\]\s*=\s*int\(player\["stats"\]\["max_health"\]\s*\*\s*1\.1\)\n'
            )
            indent = re.search(r"([ \t]*)update_data", block).group(1)
            insert = (
                indent
                + 'update_data["stats.max_energy"] = int(player["stats"]["max_energy"] * 1.1)\n'
            )
            new_block = _insert_after(mh_re, block, insert)
            if new_block is None:
                print("WARNING: battle max_health line not found - battle step skipped")
            else:
                src = src[: m.start()] + new_block + src[m.end() :]
                print("OK: battle level-up now grants +10% max_energy")

    # --- Step 2: mission-complete level-up - add all four boosts ---
    m = MISSION_RE.search(src)
    if not m:
        print("WARNING: mission level-up block not found - mission step skipped")
    else:
        block = m.group("block")
        if "stats.max_health" in block:
            print("SKIP: mission level-up already grants stat boosts")
        else:
            rm_re = re.compile(
                r'[ \t]*update_data\["robbery_mult"\]\s*=\s*round\(player\.get\("robbery_mult", 1\.0\) \* 0\.98, 6\)\n'
            )
            indent = re.search(r"([ \t]*)update_data", block).group(1)
            boosts = (
                indent + 'update_data["stats.max_health"] = int(player["stats"]["max_health"] * 1.1)\n'
                + indent + 'update_data["stats.max_energy"] = int(player["stats"]["max_energy"] * 1.1)\n'
                + indent + 'update_data["stats.attack"] = int(player["stats"]["attack"] * 1.05)\n'
                + indent + 'update_data["stats.defense"] = int(player["stats"]["defense"] * 1.05)\n'
            )
            new_block = _insert_after(rm_re, block, boosts)
            if new_block is None:
                print("WARNING: mission robbery_mult line not found - mission step skipped")
            else:
                src = src[: m.start()] + new_block + src[m.end() :]
                print("OK: mission level-up now grants +10% HP/EN, +5% attack/defense")

    if src != orig:
        PATH.write_text(src)
    print(MARKER)


if __name__ == "__main__":
    main()
