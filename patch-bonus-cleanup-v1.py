#!/usr/bin/env python3
"""Street Legends Bonus cleanup v1 (frontend only, no Deploy).

Native Kotlin Bonus billing is proven working (Play sent 4/4, test
purchase granted). Two production flaws fixed here:
1. GodPotions' react-native-iap purchaseUpdatedListener also hears Bonus
   purchases and shows a false "Activation Failed / Unknown product"
   alert. Guard: ignore any purchase whose productId is not a God
   Potion SKU (no alert, no grant-godmode POST, no finishTransaction;
   the Bonus native flow owns it). Same scoping on the error listener
   when the error carries a productId.
2. Remove the orange diagnostic line ("Play sent X/4 products ...")
   and its diag state from BonusBundles. Not Ready guard and all
   buy/grant logic unchanged.
"""
import os
import re
import sys

PACKAGE = "com.emergent.streetempiretest.xfvyzd"
GOD_PATH = os.path.join("frontend", "components", "GodPotions.tsx")
BONUS_PATH = os.path.join("frontend", "components", "BonusBundles.tsx")

GOD_GUARD = (
    "      // Bonus purchases run through the native Kotlin module; this\n"
    "      // listener also hears them, so ignore anything that is not a\n"
    "      // God Potion. No alert, no grant POST, no finishTransaction:\n"
    "      // the Bonus native flow owns those purchases.\n"
    "      if (!SKUS.includes(purchase?.productId)) return;\n"
)
GOD_ERROR_GUARD = (
    "      // Ignore Bonus purchase errors the same way (when the error\n"
    "      // carries a productId); the native Bonus flow reports its own.\n"
    "      if (error?.productId && !SKUS.includes(error.productId)) return;\n"
)


def read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    app_json = os.path.join("frontend", "app.json")
    try:
        identity = read(app_json)
    except OSError:
        identity = ""
    if PACKAGE not in identity:
        print("BONUS_CLEANUP_V1_WRONG_PROJECT")
        return 1

    problems = []

    # ---- 1. GodPotions listener guards ----
    try:
        god = read(GOD_PATH)
    except OSError as e:
        print(f"WARNING: cannot read {GOD_PATH}: {e}")
        god = None
    if god is not None:
        anchor = "purchaseSub = purchaseUpdatedListener(async (purchase: any) => {\n"
        n = god.count(anchor)
        print(f"GodPotions purchaseUpdatedListener anchor count: {n}")
        if "if (!SKUS.includes(purchase?.productId)) return;" in god:
            print("SKIP: GodPotions purchase guard already present")
        elif n == 1:
            god = god.replace(anchor, anchor + GOD_GUARD, 1)
            print("OK: GodPotions purchase guard inserted")
        else:
            print("WARNING: GodPotions purchaseUpdatedListener anchor missing/ambiguous")
            problems.append("god purchase anchor")

        eanchor = "errorSub = purchaseErrorListener((error: any) => {\n"
        en = god.count(eanchor)
        print(f"GodPotions purchaseErrorListener anchor count: {en}")
        if "if (error?.productId && !SKUS.includes(error.productId)) return;" in god:
            print("SKIP: GodPotions error guard already present")
        elif en == 1:
            god = god.replace(eanchor, eanchor + GOD_ERROR_GUARD, 1)
            print("OK: GodPotions error guard inserted")
        else:
            print("WARNING: GodPotions purchaseErrorListener anchor missing/ambiguous")
            problems.append("god error anchor")

        write(GOD_PATH, god)

    # ---- 2. BonusBundles diagnostic removal ----
    try:
        bonus = read(BONUS_PATH)
    except OSError as e:
        print(f"WARNING: cannot read {BONUS_PATH}: {e}")
        bonus = None
    if bonus is not None:
        diag_block = re.compile(
            r"[ \t]*<Text style=\{\{ color: '#f39c12'[^}]*\}\}>\n"
            r"[ \t]*Play sent \{products\.length\}/4 products[^\n]*\n"
            r"[ \t]*</Text>\n"
        )
        n = len(diag_block.findall(bonus))
        print(f"BonusBundles diagnostic line count: {n}")
        if n >= 1:
            bonus = diag_block.sub("", bonus)
            print("OK: diagnostic line removed")
        elif "Play sent" not in bonus:
            print("SKIP: diagnostic line already gone")
        else:
            print("WARNING: diagnostic text present but block shape differs")
            problems.append("diagnostic block")

        # Remove now-unused diag state and its setters; buy/grant logic
        # and the console.warn on query failure stay untouched.
        bonus, c1 = re.subn(
            r"[ \t]*const \[diag, setDiag\] = useState<string>\(''\);\n", "", bonus
        )
        bonus, c2 = re.subn(
            r"[ \t]*if \(mounted\) setDiag\('native module missing from this build'\);\n",
            "",
            bonus,
        )
        bonus, c3 = re.subn(
            r"[ \t]*const unfetched = \(result\?\.unfetched \|\| \[\]\)\n"
            r"(?:[^\n]*\n)*?"
            r"[ \t]*\);\n",
            "",
            bonus,
            count=1,
        ) if "setDiag(" in bonus else (bonus, 0)
        bonus, c4 = re.subn(
            r"[ \t]*if \(mounted\) setDiag\(`native query error[^\n]*\);\n", "", bonus
        )
        print(f"diag cleanup removals: state={c1} missing={c2} block={c3} error={c4}")
        if "setDiag" in bonus or "[diag," in bonus:
            print("WARNING: diag references remain in BonusBundles")
            problems.append("diag leftovers")

        write(BONUS_PATH, bonus)

    # ---- Verify both fixes in final contents ----
    checks = []
    if god is not None:
        final_god = read(GOD_PATH)
        # Guard must sit inside the purchaseUpdatedListener, before the
        # grant-godmode POST it protects.
        li = final_god.find("purchaseSub = purchaseUpdatedListener")
        gi = final_god.find("if (!SKUS.includes(purchase?.productId)) return;")
        pi = final_god.find("/iap/grant-godmode")
        checks.append(("god guard scoped in listener", 0 <= li < gi < pi))
        checks.append((
            "god SKUs unchanged",
            "const SKUS = ['god_potion_health_1h', 'god_potion_energy_1h'];" in final_god,
        ))
    else:
        checks.append(("god file readable", False))
    if bonus is not None:
        final_bonus = read(BONUS_PATH)
        checks.append(("diagnostic text absent", "Play sent" not in final_bonus))
        checks.append(("diag state absent", "setDiag" not in final_bonus))
        for sku in (
            "bonus_cash_100k_v2",
            "bonus_cash_250k_v2",
            "bonus_pack_500k_v2",
            "bonus_pack_1m_v2",
        ):
            checks.append((f"v2 sku {sku} present", final_bonus.count(sku) >= 2))
        checks.append((
            "native module import present",
            "modules/bonus-billing" in final_bonus,
        ))
        checks.append(("Not Ready guard kept", "Not Ready Yet" in final_bonus))
    else:
        checks.append(("bonus file readable", False))

    for name, ok in checks:
        print(f"{'OK' if ok else 'FAIL'}: check {name}")
        if not ok:
            problems.append(name)

    if problems:
        print("BONUS_CLEANUP_V1_INCOMPLETE: " + ", ".join(problems))
        return 1
    print("BONUS_CLEANUP_V1_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
