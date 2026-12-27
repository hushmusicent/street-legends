#!/usr/bin/env python3
"""Street Legends: shrink GPS search bar, fit it small under the cash total.

Hush 2026-12-27: "Take the search bar off and fit it under the cash total
make it small". The bar spanned the full top of the map over the HUD.

Changes ONLY nav styles in frontend/components/GameMap.tsx:
  navSearchBar  full-width top:12 bar -> small pill under the cash total:
                top 86, right 56 (clears the gear button column at the
                right edge), width 190, height 34
  navInput      fontSize 15/height 44 -> fontSize 13/height 34
  navGoButton   smaller padding/height; navGoText fontSize 13
  navClearButton 32 -> 28 (still tappable)
  navErrorBar / navStepsPanel  moved below the small bar (top 126),
                right-aligned with it (right 56, width 260)
Route logic, handlers, placeholder untouched. Idempotent.
Marker: GAMEMAP_NAV_SMALL_OK
"""
import re
import sys
from pathlib import Path

ROOT = Path.cwd()
APP_JSON = ROOT / "frontend" / "app.json"
TARGET = ROOT / "frontend" / "components" / "GameMap.tsx"
PACKAGE = "com.emergent.streetempiretest.xfvyzd"
MARKER = "GAMEMAP_NAV_SMALL_OK"

NEW_STYLES = {
    "navSearchBar": """  navSearchBar: {
    position: 'absolute',
    top: 86,
    right: 56,
    width: 190,
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: '#fff',
    borderRadius: 17,
    paddingLeft: 10,
    paddingRight: 4,
    height: 34,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.2,
    shadowRadius: 4,
    elevation: 4,
    zIndex: 10,
  },""",
    "navInput": """  navInput: {
    flex: 1,
    fontSize: 13,
    color: '#202124',
    height: 34,
  },""",
    "navGoButton": """  navGoButton: {
    backgroundColor: '#1a73e8',
    borderRadius: 13,
    paddingHorizontal: 10,
    height: 26,
    justifyContent: 'center',
    alignItems: 'center',
  },""",
    "navGoText": """  navGoText: {
    color: '#fff',
    fontSize: 13,
    fontWeight: 'bold',
  },""",
    "navClearButton": """  navClearButton: {
    width: 28,
    height: 28,
    justifyContent: 'center',
    alignItems: 'center',
  },""",
    "navErrorBar": """  navErrorBar: {
    position: 'absolute',
    top: 126,
    right: 56,
    width: 260,
    backgroundColor: '#FCE8E6',
    borderRadius: 12,
    padding: 10,
    zIndex: 10,
  },""",
    "navStepsPanel": """  navStepsPanel: {
    position: 'absolute',
    top: 126,
    right: 56,
    width: 260,
    maxHeight: 240,
    backgroundColor: '#fff',
    borderRadius: 12,
    padding: 10,
    shadowColor: '#000',
    shadowOffset: { width: 0, height: 2 },
    shadowOpacity: 0.2,
    shadowRadius: 4,
    elevation: 4,
    zIndex: 10,
  },""",
}


def style_block_re(name):
    # Style definition at line start, through its closing "}," at same indent.
    return re.compile(
        r"^(?P<indent>[ ]*)" + re.escape(name) + r": \{.*?\n(?P=indent)\},",
        re.MULTILINE | re.DOTALL,
    )


def main():
    if not APP_JSON.exists() or PACKAGE not in APP_JSON.read_text():
        print("GAMEMAP_NAV_SMALL_WRONG_PROJECT")
        sys.exit(1)
    if not TARGET.exists():
        print("WARNING: frontend/components/GameMap.tsx not found")
        print("GAMEMAP_NAV_SMALL_INCOMPLETE")
        sys.exit(1)

    src = TARGET.read_text()
    orig = src
    warnings = []
    placeholder_before = src.count('placeholder="Enter an address..."')
    handler_before = src.count("handleNavGo")

    for name, new_block in NEW_STYLES.items():
        pattern = style_block_re(name)
        matches = pattern.findall(src)
        count = len(pattern.findall(src))
        found = pattern.search(src)
        if not found:
            warnings.append(f"{name} style block not found (0 matches)")
            print(f"WARNING: {name} style block not found")
            continue
        if found.group(0) == new_block:
            print(f"SKIP: {name} already small ({count} match)")
            continue
        src = pattern.sub(lambda m: new_block, src, count=1)
        print(f"OK: {name} resized ({count} match)")

    if src != orig:
        TARGET.write_text(src)
        print("OK: GameMap.tsx written")

    # Verify final state in the file as written.
    final = TARGET.read_text()
    checks = []

    def block(name):
        m = style_block_re(name).search(final)
        return m.group(0) if m else ""

    bar = block("navSearchBar")
    checks.append(("navSearchBar top 86", "top: 86" in bar))
    checks.append(("navSearchBar width 190", "width: 190" in bar))
    checks.append(("navSearchBar height 34", "height: 34" in bar))
    checks.append(
        ("navSearchBar not full-width", "left: 12" not in bar and "right: 12" not in bar)
    )
    checks.append(("navInput fontSize 13", "fontSize: 13" in block("navInput")))
    checks.append(("navGoText fontSize 13", "fontSize: 13" in block("navGoText")))
    checks.append(("navErrorBar top 126", "top: 126" in block("navErrorBar")))
    checks.append(("navStepsPanel top 126", "top: 126" in block("navStepsPanel")))
    checks.append(
        (
            "placeholder unchanged",
            final.count('placeholder="Enter an address..."') == placeholder_before
            and placeholder_before >= 1,
        )
    )
    checks.append(
        ("handleNavGo unchanged", final.count("handleNavGo") == handler_before)
    )

    for label, ok in checks:
        print(("OK: " if ok else "FAIL: ") + label)
    for w in warnings:
        print("WARNING: " + w)

    if all(ok for _, ok in checks) and not warnings:
        print(MARKER)
    else:
        print("GAMEMAP_NAV_SMALL_INCOMPLETE")
        sys.exit(1)


if __name__ == "__main__":
    main()
