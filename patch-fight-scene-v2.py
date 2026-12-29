#!/usr/bin/env python3
"""Street Legends FF-style fight scene: install FightScene + sprites, wire battle screen.
Frontend only. Battle math/rewards/backend untouched. Needs Expo Go test, then fresh Android build.
"""
import base64, io, os, re, sys, tarfile, urllib.request

RAW = "https://raw.githubusercontent.com/hushmusicent/street-legends/main"
PKG = "com.emergent.streetempiretest.xfvyzd"

def fail_wrong():
    print("FIGHT_SCENE_WRONG_PROJECT")
    sys.exit(1)

# identity check
try:
    app_json = open("frontend/app.json").read()
except Exception:
    fail_wrong()
if PKG not in app_json:
    fail_wrong()
print("OK identity: Street Legends", PKG)

def download(path):
    with urllib.request.urlopen(f"{RAW}/{path}", timeout=120) as r:
        return r.read()

# 1) component + manifest
os.makedirs("frontend/components", exist_ok=True)
os.makedirs("frontend/assets/fight", exist_ok=True)
for src, dst in [
    ("frontend/components/FightScene.tsx", "frontend/components/FightScene.tsx"),
    ("frontend/assets/fight/fightSprites.ts", "frontend/assets/fight/fightSprites.ts"),
]:
    data = download(src)
    open(dst, "wb").write(data)
    print("OK wrote", dst, len(data), "bytes")

# 2) sprite assets (base64 tar.gz in repo, push-files cannot carry binaries)
b64 = b"".join(download(f"frontend/assets/fight-assets-{i:02d}.b64.txt") for i in range(7))
raw = base64.b64decode(b64)
count = 0
with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tf:
    for member in tf.getmembers():
        name = os.path.basename(member.name)
        if not name.endswith(".webp"):
            continue
        f = tf.extractfile(member)
        if f is None:
            continue
        open(os.path.join("frontend/assets/fight", name), "wb").write(f.read())
        count += 1
print("OK fight sprite assets:", count)
if count < 295:
    print("WARNING expected 295 sprite files, got", count)

# 3) wire battle screen
battle_path = "frontend/app/battle/[id].tsx"
try:
    s = open(battle_path).read()
except Exception:
    print("WARNING battle screen not found at", battle_path, "- component/assets installed, wiring skipped")
    print("FIGHT_SCENE_OK")
    sys.exit(0)

orig = s
warnings = []

if "FightScene" not in s:
    anchor = "import { getEnemyBattleImage } from '../../assets/enemyImages';"
    if anchor in s:
        s = s.replace(anchor, anchor + "\nimport FightScene, { FightAnim } from '../../components/FightScene';", 1)
        print("OK import FightScene")
    else:
        # fall back: after last import line
        imports = list(re.finditer(r"^import .*;$", s, re.M))
        if imports:
            pos = imports[-1].end()
            s = s[:pos] + "\nimport FightScene, { FightAnim } from '../../components/FightScene';" + s[pos:]
            print("OK import FightScene (fallback anchor)")
        else:
            warnings.append("import anchor missing")

if "const player = useGameStore" not in s:
    anchor = "const { playerId, setPlayer, setCurrentBattle } = useGameStore();"
    if anchor in s:
        s = s.replace(anchor, anchor + "\n  const player = useGameStore((s) => s.player);", 1)
        print("OK player from store")
    else:
        warnings.append("player store anchor missing")

if "fightAnim" not in s:
    anchor = "const [showSkills, setShowSkills] = useState(false);"
    if anchor in s:
        s = s.replace(anchor, anchor + """
  const [fightAnim, setFightAnim] = useState<FightAnim | null>(null);
  const [resultReady, setResultReady] = useState(false);
  useEffect(() => {
    if (battle && battle.status !== 'active') {
      const t = setTimeout(() => setResultReady(true), 1700);
      return () => clearTimeout(t);
    }
    setResultReady(false);
  }, [battle?.status]);""", 1)
        print("OK anim state")
    else:
        warnings.append("showSkills state anchor missing")

if "setFightAnim({" not in s:
    anchor = "const result = await battleAction(id, action, skillId);"
    if anchor in s:
        s = s.replace(anchor, anchor + """
      // FF fight scene: animate from the real combat log result
      const _prevLen = battle?.combat_log?.length || 0;
      const _newLogs: string[] = (result.combat_log || []).slice(_prevLen);
      let _pDmg: number | null = null, _pMiss = false, _eDmg: number | null = null, _eMiss = false;
      for (const _log of _newLogs) {
        let _m: RegExpMatchArray | null;
        if (/^(Your|You).*MISSED/.test(_log)) _pMiss = true;
        else if ((_m = _log.match(/You (?:attack|use .+?) for (\\d+) damage/)) || (_m = _log.match(/You deal (\\d+) damage/))) _pDmg = parseInt(_m[1], 10);
        else if (_log.includes("'s attack MISSED")) _eMiss = true;
        else if ((_m = _log.match(/attacks for (\\d+) damage/)) || (_m = _log.match(/CRITICAL HIT for (\\d+) damage/))) _eDmg = parseInt(_m[1], 10);
      }
      setFightAnim({ key: Date.now(), action, playerDamage: _pDmg, playerMiss: _pMiss, enemyDamage: _eDmg, enemyMiss: _eMiss });""", 1)
        print("OK anim parse from combat log")
    else:
        warnings.append("battleAction anchor missing")

if "<FightScene" not in s:
    # extract existing result overlay JSX to reuse (rewards + CONTINUE unchanged)
    overlay = ""
    om = re.search(r"\{/\* Battle Result Overlay \*/\}\s*\{!isActive && \((.*?)\)\}\s*\n\s*\{/\* Action Buttons", s, re.S)
    if om:
        overlay = om.group(1).strip()
        print("OK captured result overlay")
    else:
        warnings.append("result overlay not captured")
    # replace whole render return
    rm = re.search(r"  return \(\n    <SafeAreaView.*?\n    </SafeAreaView>\n  \);\n\}", s, re.S)
    if rm:
        new_render = """  return (
    <SafeAreaView style={styles.container}>
      <FightScene
        battle={battle}
        playerName={player?.name || 'Player'}
        playerLevel={player?.level || 1}
        profilePic={player?.profile_picture || player?.profile_pic || null}
        equippedWeapon={player?.equipment?.weapon || null}
        enMax={player?.stats?.max_energy || 100}
        skills={skills}
        showSkills={showSkills}
        setShowSkills={setShowSkills}
        onAction={executeAction}
        actionLoading={actionLoading}
        anim={fightAnim}
      />
      {!isActive && resultReady && (
        OVERLAY_JSX
      )}
    </SafeAreaView>
  );
}"""
        if not overlay:
            overlay = """<View style={[styles.resultOverlay, isVictory ? styles.victoryOverlay : styles.defeatOverlay]}>
          <Text style={styles.resultText}>{isVictory ? 'VICTORY!' : isDefeat ? 'DEFEAT!' : 'FLED!'}</Text>
          <GameButton title="CONTINUE" onPress={handleExit} variant="primary" icon="arrow-forward" style={styles.continueButton} />
        </View>"""
        new_render = new_render.replace("OVERLAY_JSX", overlay)
        s = s[:rm.start()] + new_render + s[rm.end():]
        print("OK battle render replaced with FightScene")
    else:
        warnings.append("battle render anchor missing - FightScene NOT wired")

if "<FightScene" in s and "equippedWeapon" not in s:
    s = s.replace("profilePic={player?.profile_picture || null}",
                  "profilePic={player?.profile_picture || player?.profile_pic || null}\n        equippedWeapon={player?.equipment?.weapon || null}", 1)
    print("OK upgraded FightScene props (weapon + profile_pic)")

if s != orig:
    open(battle_path, "w").write(s)
    print("OK wrote", battle_path)
else:
    print("SKIP battle screen already wired")

for w in warnings:
    print("WARNING", w)
print("FIGHT_SCENE_OK")
