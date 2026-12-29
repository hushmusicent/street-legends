#!/usr/bin/env python3
# Street Legends: fight projectile origins at weapon muzzles + weapon-matched SFX.
# Frontend only. Run in Emergent terminal at /app, then full reload Expo Go.
import base64, io, os, re, sys, tarfile, urllib.request

MARKER = "FIGHT_PROJECTILE_OK"
RAW = "https://raw.githubusercontent.com/hushmusicent/street-legends/main"

def main():
    # identity check first: write nothing in the wrong project
    try:
        app_json = open("frontend/app.json").read()
    except Exception:
        app_json = ""
    if "com.emergent.streetempiretest.xfvyzd" not in app_json:
        print("FIGHT_PROJECTILE_WRONG_PROJECT")
        return 1

    warnings = []

    # 1) SFX assets bundle -> frontend/assets/fight/sfx/*.mp3
    try:
        b64 = urllib.request.urlopen(RAW + "/fight-sfx-assets.b64.txt", timeout=60).read().decode()
        data = base64.b64decode("".join(b64.split()))
        os.makedirs("frontend/assets/fight/sfx", exist_ok=True)
        count = 0
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            for m in tar.getmembers():
                name = os.path.basename(m.name)
                if not name.endswith(".mp3"):
                    continue
                f = tar.extractfile(m)
                if f is None:
                    continue
                with open(os.path.join("frontend/assets/fight/sfx", name), "wb") as out:
                    out.write(f.read())
                count += 1
        print(f"sfx assets installed: {count}")
        if count < 20:
            warnings.append(f"WARNING: only {count} sfx files decoded")
    except Exception as e:
        warnings.append(f"WARNING: sfx bundle download/decode failed: {e}")

    # 2) fightSfx.ts manifest + updated FightScene.tsx from GitHub main
    for rel, must in [
        ("frontend/assets/fight/fightSfx.ts", "FIGHT_SFX"),
        ("frontend/components/FightScene.tsx", "FIGHT_PROJECTILE_ORIGIN_V1"),
    ]:
        try:
            content = urllib.request.urlopen(RAW + "/" + rel, timeout=60).read().decode()
            if must not in content:
                warnings.append(f"WARNING: downloaded {rel} missing {must}, keeping existing file")
                continue
            os.makedirs(os.path.dirname(rel), exist_ok=True)
            with open(rel, "w") as out:
                out.write(content)
            print(f"updated {rel}")
        except Exception as e:
            warnings.append(f"WARNING: could not download {rel}: {e} (existing file kept)")

    # 3) remove generic battle attack sounds (lead pipe must not sound like a gun);
    #    FightScene now plays weapon-matched SFX. Victory/defeat sounds stay.
    battle = "frontend/app/battle/[id].tsx"
    try:
        src = open(battle).read()
        new, n = re.subn(r"^[ \t]*SFX\.(attack|criticalHit|miss)\(\);[^\n]*\n", "", src, flags=re.M)
        # keep the error-path miss sound (it has a trailing comment we removed too);
        # that is fine: errors show an Alert. Victory/defeat untouched.
        if n:
            with open(battle, "w") as out:
                out.write(new)
            print(f"removed {n} generic battle sound calls")
        elif "SFX.victory" in src:
            print("generic battle sounds already removed (SKIP)")
        else:
            warnings.append("WARNING: no generic SFX calls found in battle screen")
    except Exception as e:
        warnings.append(f"WARNING: battle screen sound cleanup skipped: {e}")

    for w in warnings:
        print(w)
    print(MARKER)
    return 0

if __name__ == "__main__":
    sys.exit(main())
