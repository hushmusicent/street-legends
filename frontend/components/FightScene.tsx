// Street Legends FF-style fight scene (approved design 2026-12-28).
// Presentation only: battle math/rewards stay in battle/[id].tsx + backend.
import React, { useEffect, useRef, useState } from 'react';
import { View, Text, StyleSheet, Image, TouchableOpacity, ScrollView, Dimensions } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { FIGHT_BG, PLAYER_SPRITES, PLAYER_WEAPON_SPRITES, ENEMY_SPRITES } from '../assets/fight/fightSprites';
import { getEnemyBattleImage } from '../assets/enemyImages';
import { createAudioPlayer } from 'expo-audio';
import { useGameStore } from '../stores/gameStore';
import { FIGHT_SFX } from '../assets/fight/fightSfx';

const { width: W } = Dimensions.get('window');

// slug -> [display level, icon key in enemyImages.ts, projectile kind, color]
const ENEMY_META: Record<string, [number, string, string, string]> = {
  thug: [2, 'thug', 'melee', '#ffffff'], gangster: [4, 'gangster', 'melee', '#ffffff'],
  criminal: [6, 'criminal', 'melee', '#ffffff'], villain: [8, 'villain', 'melee', '#ffffff'],
  bandit: [10, 'bandit', 'bullet', '#ffe678'], kingpin: [10, 'super thug', 'bullet', '#ffe678'],
  assassin: [12, 'assassin', 'bullet', '#ffe678'], thief: [14, 'thief', 'bullet', '#ffe678'],
  hoodlum: [16, 'hoodlum', 'bullet', '#ffe678'], pirate: [18, 'pirate', 'bullet', '#ffe678'],
  bully: [20, 'bully', 'bullet', '#ffe678'], vinnie: [20, 'super bully', 'bullet', '#ffe678'],
  offender: [22, 'offender', 'bullet', '#ffe678'], hood: [24, 'hood', 'melee', '#ffffff'],
  mobster: [26, 'mobster', 'bullet', '#ffe678'], gangsta: [28, 'gangsta', 'bullet', '#ffe678'],
  hooligan: [30, 'hooligan', 'bullet', '#ffe678'], corleone: [30, 'super hood', 'bullet', '#ffe678'],
  goon: [32, 'goon', 'bullet', '#ffe678'], ruffian: [34, 'ruffian', 'bullet', '#ffe678'],
  gangbanger: [36, 'gang banger', 'bullet', '#ffe678'], toughguy: [38, 'tough guy', 'bullet', '#ffe678'],
  gorilla: [40, 'gorilla', 'bullet', '#ffe678'], elchapo: [40, 'super goon', 'bullet', '#ffe678'],
  punk: [42, 'punk', 'bullet', '#ffe678'], roughneck: [44, 'rough neck', 'bullet', '#ffe678'],
  rowdyperson: [46, 'rowdy person', 'bullet', '#ffe678'], yardie: [48, 'yardie', 'bullet', '#ffe678'],
  perpetrator: [50, 'perpetrator', 'bullet', '#ffe678'], tonymontana: [50, 'super punk', 'bullet', '#ffe678'],
  vigilante: [52, 'vigilante', 'bullet', '#ffe678'], scoundrel: [54, 'scoundrel', 'bullet', '#ffe678'],
  robber: [56, 'robber', 'bullet', '#ffe678'], toughie: [58, 'toughie', 'bullet', '#ffe678'],
  felon: [60, 'felon', 'bullet', '#ffe678'], pabloescobar: [60, 'super felon', 'bullet', '#ffe678'],
  outlaw: [62, 'outlaw', 'bullet', '#ffe678'], crook: [64, 'crook', 'bullet', '#ffe678'],
  cutthroat: [66, 'cutthroat', 'grenade', '#ffaa46'], brigade: [68, 'brigade', 'bullet', '#ffe678'],
  mafioso: [70, 'mafioso', 'grenade', '#ffaa46'], thejoker: [70, 'super outlaw', 'bullet', '#ffe678'],
  perp: [72, 'perp', 'bullet', '#ffe678'], mugger: [74, 'mugger', 'bullet', '#ffe678'],
  lawbreaker: [76, 'lawbreaker', 'bullet', '#ffe678'], racketeer: [78, 'racketeer', 'rocket', '#ff8c28'],
  desperado: [80, 'desperado', 'rocket', '#ff8c28'], bane: [80, 'super mugger', 'plasma', '#ff8c28'],
  highwayman: [82, 'highway man', 'electric', '#5ab4ff'], gunman: [84, 'gunman', 'laser', '#ff3232'],
  vandal: [86, 'vandal', 'cryo', '#a0e6ff'], pickpocket: [88, 'pick pocket', 'electric', '#be6eff'],
  swindler: [90, 'swindler', 'laser', '#c878ff'], thanos: [90, 'super vandal', 'laser', '#ff2828'],
  malefactor: [92, 'malefactor', 'blast', '#5aaaff'], bravo: [94, 'bravo', 'laser', '#50dcff'],
  delinquent: [96, 'delinquent', 'blast', '#ff9632'], maniac: [98, 'maniac', 'slash', '#be6eff'],
  psycho: [100, 'psycho', 'blast', '#ffc83c'], thegodfather: [100, 'super psycho', 'plasma', '#ff3c3c'],
};

// game display name (old or renamed boss names) -> sprite slug
const NAME_TO_SLUG: Record<string, string> = {
  kingmalone: 'kingpin', thekingpin: 'kingpin', kingpin: 'kingpin', superthug: 'kingpin',
  vinnietheviper: 'vinnie', vinnie: 'vinnie', superbully: 'vinnie',
  dong: 'corleone', doncorleone: 'corleone', superhood: 'corleone',
  eltoro: 'elchapo', elchapo: 'elchapo', supergoon: 'elchapo',
  tonyvega: 'tonymontana', tonymontana: 'tonymontana', superpunk: 'tonymontana',
  bigwarden: 'pabloescobar', pabloescobar: 'pabloescobar', superfelon: 'pabloescobar',
  silaskane: 'thejoker', thejoker: 'thejoker', joker: 'thejoker', superoutlaw: 'thejoker',
  brick: 'bane', bane: 'bane', supermugger: 'bane',
  titan: 'thanos', thanos: 'thanos', supervandal: 'thanos',
  thepatriarch: 'thegodfather', patriarch: 'thegodfather', thegodfather: 'thegodfather',
  godfather: 'thegodfather', superpsycho: 'thegodfather',
};


const BOSS_SLUGS = new Set(['kingpin','vinnie','corleone','elchapo','tonymontana','pabloescobar','thejoker','bane','thanos','thegodfather']);

// equipped weapon id -> [player sheet type, projectile kind, color] (all 104 catalog weapons)
const WEAPON_META: Record<string, [string, string, string]> = {
  broken_bottle: ['melee','melee','#ffffff'], lead_pipe: ['melee','melee','#ffffff'], pocket_knife: ['melee','melee','#ffffff'], crowbar: ['melee','melee','#ffffff'],
  tire_iron: ['melee','melee','#ffffff'], machete: ['melee','melee','#ffffff'], police_baton: ['melee','melee','#ffffff'], steel_chain: ['melee','melee','#ffffff'],
  combat_knife: ['melee','melee','#ffffff'], saturday_special: ['pistol','bullet','#ffe678'], sawed_off_shotgun: ['shotgun','bullet','#ffe678'], colt_1911: ['pistol','bullet','#ffe678'],
  butterfly_knife: ['melee','melee','#ffffff'], tec_9: ['smg','bullet','#ffe678'], magnum_357: ['pistol','bullet','#ffe678'], pump_shotgun: ['shotgun','bullet','#ffe678'],
  mac_10: ['smg','bullet','#ffe678'], beretta_92: ['pistol','bullet','#ffe678'], katana: ['melee','melee','#ffffff'], mp5_navy: ['smg','bullet','#ffe678'],
  ak47: ['rifle','bullet','#ffe678'], m4a1: ['rifle','bullet','#ffe678'], sig_sauer: ['pistol','bullet','#ffe678'], combat_axe: ['melee','melee','#ffffff'],
  p90: ['smg','bullet','#ffe678'], auto_shotgun: ['shotgun','bullet','#ffe678'], g36c: ['rifle','bullet','#ffe678'], vector_smg: ['smg','bullet','#ffe678'],
  aug_a3: ['rifle','bullet','#ffe678'], scar_h: ['rifle','bullet','#ffe678'], aa12: ['shotgun','bullet','#ffe678'], famas: ['rifle','bullet','#ffe678'],
  fn_scar: ['rifle','bullet','#ffe678'], double_barrel: ['shotgun','bullet','#ffe678'], ump45: ['smg','bullet','#ffe678'], dragunov: ['sniper','bullet','#ffe678'],
  galil: ['rifle','bullet','#ffe678'], m249: ['heavy','bullet','#ffe678'], mp7: ['smg','bullet','#ffe678'], hk416: ['rifle','bullet','#ffe678'],
  m14_ebr: ['sniper','bullet','#ffe678'], tavor: ['rifle','bullet','#ffe678'], mk18: ['rifle','bullet','#ffe678'], r700: ['sniper','bullet','#ffe678'],
  pkm: ['heavy','bullet','#ffe678'], awp: ['sniper','bullet','#ffe678'], acr: ['rifle','bullet','#ffe678'], m60: ['heavy','bullet','#ffe678'],
  rpk: ['heavy','bullet','#ffe678'], mk14: ['sniper','bullet','#ffe678'], mg42: ['heavy','bullet','#ffe678'], barrett_m82: ['sniper','bullet','#ffe678'],
  fn_minimi: ['heavy','bullet','#ffe678'], groza: ['rifle','bullet','#ffe678'], vssk: ['sniper','bullet','#ffe678'], negev: ['heavy','bullet','#ffe678'],
  m110: ['sniper','bullet','#ffe678'], as_val: ['rifle','bullet','#ffe678'], qbu_88: ['sniper','bullet','#ffe678'], mg3: ['heavy','bullet','#ffe678'],
  xm8: ['rifle','bullet','#ffe678'], an94: ['rifle','bullet','#ffe678'], chainsaw: ['melee','melee','#ffffff'], minigun: ['heavy','bullet','#ffe678'],
  railgun_proto: ['energy','electric','#5ab4ff'], oicw: ['launcher','grenade','#ffaa46'], cheytac: ['sniper','bullet','#ffe678'], corner_shot: ['pistol','bullet','#ffe678'],
  metal_storm: ['heavy','bullet','#ffe678'], xm25: ['launcher','grenade','#ffaa46'], psg1: ['sniper','bullet','#ffe678'], dsr50: ['sniper','bullet','#ffe678'],
  ksg: ['shotgun','bullet','#ffe678'], kriss_super_v: ['smg','bullet','#ffe678'], m32_mgl: ['launcher','grenade','#ffaa46'], ots_03: ['sniper','bullet','#ffe678'],
  rpg7: ['launcher','rocket','#ff8c28'], at4: ['launcher','rocket','#ff8c28'], carl_gustav: ['launcher','rocket','#ff8c28'], javelin: ['launcher','rocket','#ff8c28'],
  plasma_cutter: ['energy','plasma','#ff8c28'], gauss_rifle: ['rifle','bullet','#ffe678'], laser_designator: ['energy','laser','#ff3232'], pulse_rifle: ['energy','laser','#ff3232'],
  sonic_cannon: ['energy','blast','#50dcff'], cryo_gun: ['energy','cryo','#a0e6ff'], microwave_emitter: ['energy','laser','#ff9632'], emp_cannon: ['energy','electric','#be6eff'],
  fusion_lance: ['energy','laser','#5ab4ff'], antimatter_pistol: ['energy','laser','#c878ff'], death_ray: ['energy','laser','#ff2828'], gravity_hammer: ['melee','blast','#5aaaff'],
  void_blade: ['melee','slash','#be6eff'], quantum_rifle: ['energy','laser','#50dcff'], singularity_gun: ['energy','blast','#be6eff'], nova_cannon: ['energy','blast','#ff9632'],
  reality_shredder: ['energy','blast','#be6eff'], omega_blade: ['melee','slash','#be6eff'], godslayer: ['melee','slash','#ffdc5a'], infinity_gauntlet: ['melee','blast','#ffc83c'],
  rusty_pipe: ['melee','melee','#ffffff'], brass_knuckles: ['melee','melee','#ffffff'], switchblade: ['melee','melee','#ffffff'], baseball_bat: ['melee','melee','#ffffff'],
};

export function weaponMeta(weaponId?: string | null): [string, string, string] {
  const id = (weaponId || '').toLowerCase().trim();
  if (!id) return ['pistol', 'bullet', '#ffe678'];
  if (WEAPON_META[id]) return WEAPON_META[id];
  // keyword fallback for shop/other weapons not in the catalog map
  if (/plasma/.test(id)) return ['energy', 'plasma', '#ff8c28'];
  if (/laser|death_ray|pulse|quantum|antimatter|fusion/.test(id)) return ['energy', 'laser', '#ff3232'];
  if (/gauss|railgun|emp|electric|tesla/.test(id)) return ['energy', 'electric', '#5ab4ff'];
  if (/cryo|freeze|ice/.test(id)) return ['energy', 'cryo', '#a0e6ff'];
  if (/nova|singularity|sonic|void|shredder/.test(id)) return ['energy', 'blast', '#ff9632'];
  if (/gauntlet|hammer/.test(id)) return ['melee', 'blast', '#ffc83c'];
  if (/blade|katana|sword|knife|machete|axe|bat|pipe|crowbar|chain|knuckle|bottle|chainsaw|baton/.test(id)) return ['melee', 'melee', '#ffffff'];
  if (/rpg|rocket|javelin|at4|gustav|launcher/.test(id)) return ['launcher', 'rocket', '#ff8c28'];
  if (/grenade|mgl|xm25|oicw/.test(id)) return ['launcher', 'grenade', '#ffaa46'];
  if (/shotgun|aa12|ksg/.test(id)) return ['shotgun', 'bullet', '#ffe678'];
  if (/sniper|dragunov|awp|barrett|cheytac|psg|dsr|svu|remington/.test(id)) return ['sniper', 'bullet', '#ffe678'];
  if (/minigun|m249|m60|mg42|mg3|pkm|rpk|negev|minimi|machine/.test(id)) return ['heavy', 'bullet', '#ffe678'];
  if (/smg|mp5|mp7|mac|tec|p90|vector|ump|kriss/.test(id)) return ['smg', 'bullet', '#ffe678'];
  if (/pistol|revolver|magnum|colt|beretta|glock|desert|special/.test(id)) return ['pistol', 'bullet', '#ffe678'];
  return ['rifle', 'bullet', '#ffe678'];
}

export function enemySlug(name: string): string {
  const norm = (name || '').toLowerCase().replace(/[^a-z]/g, '');
  if (NAME_TO_SLUG[norm]) return NAME_TO_SLUG[norm];
  if (ENEMY_SPRITES[norm]) return norm;
  return 'thug';
}

export interface FightAnim {
  key: number;
  action: string;
  playerDamage: number | null;
  playerMiss: boolean;
  enemyDamage: number | null;
  enemyMiss: boolean;
}

interface Props {
  battle: any;
  playerName: string;
  playerLevel: number;
  profilePic?: string | null;
  equippedWeapon?: string | null;
  enMax: number;
  skills: any[];
  showSkills: boolean;
  setShowSkills: (v: boolean) => void;
  onAction: (action: string, skillId?: string) => void;
  actionLoading: boolean;
  anim: FightAnim | null;
}

type Phase = 'idle' | 'pAtk' | 'eReact' | 'eAtk' | 'pReact';

// FIGHT_PROJECTILE_ORIGIN_V1: muzzle anchors measured from actual sprite art.
// [sprite aspect w/h, muzzle fx, muzzle fy] in shoot pose (swing pose for energy melee).
const ENEMY_MUZZLE: Record<string, [number, number, number]> = {
  assassin: [0.939, 0.825, 0.161], bandit: [1.139, 0.898, 0.197], bane: [0.769, 0.996, 0.192], bravo: [0.744, 0.996, 0.192],
  brigade: [0.706, 0.996, 0.264], bully: [1.119, 0.747, 0.233], corleone: [1.044, 0.997, 0.289], criminal: [0.786, 0.693, 0.044],
  crook: [0.761, 0.996, 0.514], cutthroat: [0.717, 0.996, 0.258], delinquent: [0.714, 0.996, 0.300], desperado: [0.847, 0.997, 0.136],
  elchapo: [0.694, 0.996, 0.181], felon: [0.775, 0.996, 0.253], gangbanger: [0.922, 0.997, 0.194], gangsta: [0.700, 0.810, 0.175],
  gangster: [0.875, 0.565, 0.056], goon: [0.861, 0.910, 0.233], gorilla: [0.797, 0.997, 0.278], gunman: [0.694, 0.996, 0.206],
  highwayman: [0.803, 0.997, 0.269], hood: [0.731, 0.833, 0.175], hoodlum: [1.008, 0.898, 0.286], hooligan: [0.747, 0.993, 0.200],
  kingpin: [0.789, 0.996, 0.225], lawbreaker: [0.714, 0.996, 0.194], mafioso: [0.728, 0.996, 0.244], malefactor: [0.589, 0.995, 0.206],
  maniac: [0.619, 0.996, 0.036], mobster: [0.825, 0.980, 0.214], mugger: [0.617, 0.995, 0.203], offender: [0.911, 0.869, 0.289],
  outlaw: [0.803, 0.997, 0.242], pabloescobar: [0.644, 0.996, 0.239], perp: [0.789, 0.996, 0.231], perpetrator: [0.794, 0.997, 0.161],
  pickpocket: [0.769, 0.996, 0.322], pirate: [1.025, 0.919, 0.197], psycho: [0.944, 0.997, 0.269], punk: [0.597, 0.995, 0.261],
  racketeer: [0.653, 0.996, 0.117], robber: [0.781, 0.996, 0.275], roughneck: [0.725, 0.996, 0.172], rowdyperson: [0.775, 0.996, 0.222],
  ruffian: [0.839, 0.864, 0.178], scoundrel: [0.894, 0.997, 0.208], swindler: [0.778, 0.996, 0.253], thanos: [0.636, 0.996, 0.289],
  thegodfather: [1.067, 0.997, 0.494], thejoker: [0.722, 0.996, 0.183], thief: [0.956, 0.997, 0.286], thug: [0.792, 0.761, 0.536],
  tonymontana: [0.739, 0.996, 0.372], toughguy: [0.742, 0.996, 0.350], toughie: [0.678, 0.996, 0.211], vandal: [0.727, 0.996, 0.195],
  vigilante: [0.728, 0.996, 0.175], villain: [0.722, 0.977, 0.400], vinnie: [0.942, 0.923, 0.183], yardie: [0.733, 0.996, 0.236],
};
ENEMY_MUZZLE.malefactor = [1.117, 0.998, 0.417]; // swing2 weapon edge
ENEMY_MUZZLE.maniac = [0.886, 0.800, 0.780]; // swing2 weapon edge
ENEMY_MUZZLE.psycho = [1.036, 0.997, 0.244]; // swing2 weapon edge
const PLAYER_MUZZLE: Record<string, [number, number, number]> = {
  energy: [0.944, 0.010, 0.233],
  heavy: [1.058, 0.000, 0.359],
  launcher: [0.814, 0.000, 0.175],
  melee: [0.725, 0.000, 0.056],
  pistol: [0.892, 0.000, 0.156],
  rifle: [0.828, 0.000, 0.233],
  shotgun: [0.864, 0.000, 0.192],
  smg: [0.728, 0.000, 0.200],
  sniper: [1.108, 0.000, 0.200],
  meleeSwing: [0.933, 0.000, 0.714],
};

// enemy slug -> weapon sound (by his level weapon)
const ENEMY_SFX: Record<string, string> = {
  thug: 'melee_metal', gangster: 'melee_metal', criminal: 'melee_slice', villain: 'melee_chain',
  bandit: 'pistol', kingpin: 'shotgun', assassin: 'pistol', thief: 'smg', hoodlum: 'shotgun',
  pirate: 'pistol', bully: 'smg', vinnie: 'rifle', offender: 'rifle', hood: 'melee_slice',
  mobster: 'shotgun', gangsta: 'smg', hooligan: 'rifle', corleone: 'shotgun', goon: 'rifle',
  ruffian: 'shotgun', gangbanger: 'sniper', toughguy: 'heavy', gorilla: 'rifle', elchapo: 'sniper',
  punk: 'rifle', roughneck: 'sniper', rowdyperson: 'sniper', yardie: 'heavy', perpetrator: 'sniper',
  tonymontana: 'heavy', vigilante: 'sniper', scoundrel: 'rifle', robber: 'heavy', toughie: 'rifle',
  felon: 'heavy', pabloescobar: 'rifle', outlaw: 'rifle', crook: 'heavy', cutthroat: 'grenade',
  brigade: 'pistol', mafioso: 'grenade', thejoker: 'sniper', perp: 'sniper', mugger: 'smg',
  lawbreaker: 'sniper', racketeer: 'launcher', desperado: 'launcher', bane: 'plasma',
  highwayman: 'electric', gunman: 'laser', vandal: 'cryo', pickpocket: 'electric',
  swindler: 'laser', thanos: 'laser', malefactor: 'blast', bravo: 'laser', delinquent: 'blast',
  maniac: 'slash', psycho: 'gauntlet', thegodfather: 'plasma',
};

function playerSfx(weaponId: string | null | undefined, type: string, kind: string): string {
  const id = (weaponId || '').toLowerCase();
  if (kind === 'blast' && /gauntlet/.test(id)) return 'gauntlet';
  if (kind !== 'bullet' && kind !== 'melee') return kind; // plasma/laser/electric/cryo/blast/slash/rocket->launcher below
  if (type === 'melee') {
    if (/chain/.test(id)) return 'melee_chain';
    if (/knife|machete|katana|axe|blade|sword|chainsaw|switchblade/.test(id)) return 'melee_slice';
    if (/bat|bottle|knuckle|fist/.test(id)) return 'melee_thud';
    return 'melee_metal'; // pipe/crowbar/tire iron/baton
  }
  return type; // pistol/shotgun/smg/rifle/sniper/heavy/launcher
}

let sfxPlayers: any[] = [];
function playFightSfx(name: string, muted: boolean) {
  if (muted || !FIGHT_SFX[name]) return;
  try {
    const player: any = createAudioPlayer(FIGHT_SFX[name]);
    player.volume = 0.85;
    sfxPlayers.push(player);
    player.play();
    setTimeout(() => {
      try { player.release(); } catch (e) {}
      sfxPlayers = sfxPlayers.filter((x) => x !== player);
    }, 2500);
  } catch (e) {}
}

interface Pt { x: number; bottom: number }
// fighter box: width 0.46W, height 250, bottom 22, enemy left -0.02W / player right -0.02W.
// Sprite is contain-fit (centered) inside that box; convert sprite fraction to stage point.
function spritePoint(side: 'enemy' | 'player', anchor: [number, number, number], fx: number, fy: number): Pt {
  const boxW = W * 0.46, boxH = 250;
  const boxLeft = side === 'enemy' ? -W * 0.02 : W * 0.56;
  const rw = Math.min(boxW, boxH * anchor[0]);
  const rh = rw / anchor[0];
  return {
    x: boxLeft + (boxW - rw) / 2 + fx * rw,
    bottom: 22 + (boxH - rh) / 2 + (1 - fy) * rh,
  };
}
function muzzlePoint(side: 'enemy' | 'player', anchor: [number, number, number]): Pt {
  return spritePoint(side, anchor, anchor[1], anchor[2]);
}
function chestPoint(side: 'enemy' | 'player', anchor: [number, number, number]): Pt {
  return spritePoint(side, anchor, side === 'enemy' ? 0.42 : 0.58, 0.34);
}

function Projectile({ kind, color, dir, prog, from, to }: { kind: string; color: string; dir: 1 | -1; prog: number; from: Pt; to: Pt }) {
  // prog 0..6. Origin = weapon muzzle tip, target = opponent chest.
  if (kind === 'melee') return null;
  const t = Math.min(1, prog / 6);
  const head: Pt = { x: from.x + (to.x - from.x) * t, bottom: from.bottom + (to.bottom - from.bottom) * t };
  const dx = head.x - from.x;
  const dyScreen = -(head.bottom - from.bottom);
  const len = Math.max(2, Math.hypot(dx, dyScreen));
  const angle = (Math.atan2(dyScreen, dx) * 180) / Math.PI;
  const flash = prog < 2 && (
    <View pointerEvents="none" style={{ position: 'absolute', left: from.x - 15, bottom: from.bottom - 15, width: 30, height: 30, borderRadius: 15, backgroundColor: '#fff0aa', opacity: 0.95, shadowColor: color, shadowOpacity: 1, shadowRadius: 14, elevation: 6 }} />
  );
  if (kind === 'laser' || kind === 'plasma' || kind === 'cryo') {
    const h = kind === 'plasma' ? 14 : kind === 'cryo' ? 10 : 6;
    return (
      <>
        {flash}
        <View pointerEvents="none" style={{ position: 'absolute', left: from.x, bottom: from.bottom - h / 2, width: len, height: h, borderRadius: h / 2, backgroundColor: color, opacity: 0.9, shadowColor: color, shadowOpacity: 1, shadowRadius: 12, elevation: 6, transformOrigin: '0% 50%', transform: [{ rotate: `${angle}deg` }] }}>
          <View style={{ position: 'absolute', left: 0, right: 0, top: h / 2 - 1.5, height: 3, borderRadius: 2, backgroundColor: '#ffffff' }} />
        </View>
        <View pointerEvents="none" style={{ position: 'absolute', left: head.x - (h + 12) / 2, bottom: head.bottom - (h + 12) / 2, width: h + 12, height: h + 12, borderRadius: (h + 12) / 2, backgroundColor: color, opacity: 0.85 }} />
      </>
    );
  }
  if (kind === 'electric') {
    const segs = [];
    const n = Math.max(2, Math.floor(len / 22));
    for (let i = 0; i < n; i++) {
      const f = i / n;
      const x = from.x + dx * f;
      const b = from.bottom + (head.bottom - from.bottom) * f + ((i + prog) % 3 - 1) * 12;
      segs.push(
        <View key={i} pointerEvents="none" style={{ position: 'absolute', left: x, bottom: b, width: 26, height: 4, borderRadius: 2, backgroundColor: color, transformOrigin: '0% 50%', transform: [{ rotate: `${angle + ((i + prog) % 3 - 1) * 24}deg` }], shadowColor: color, shadowOpacity: 1, shadowRadius: 8, elevation: 6 }} />
      );
    }
    return <>{flash}{segs}</>;
  }
  if (kind === 'blast' || kind === 'slash') {
    const r = 16 + prog * 5;
    return (
      <>
        {flash}
        <View pointerEvents="none" style={{ position: 'absolute', left: head.x - r, bottom: head.bottom - r, width: r * 2, height: r * 2, borderRadius: r, backgroundColor: color, opacity: 0.75, borderWidth: 3, borderColor: '#ffffff', shadowColor: color, shadowOpacity: 1, shadowRadius: 14, elevation: 6 }} />
      </>
    );
  }
  if (kind === 'rocket' || kind === 'grenade') {
    const cy = head.bottom + (kind === 'grenade' ? Math.sin(t * Math.PI) * 34 : 0);
    return (
      <>
        {flash}
        {[0, 1, 2].map((i) => {
          const f = Math.max(0, t - 0.12 * (i + 1));
          const sx = from.x + (to.x - from.x) * f;
          const sb = from.bottom + (to.bottom - from.bottom) * f + (kind === 'grenade' ? Math.sin(f * Math.PI) * 34 : 0);
          return <View key={i} pointerEvents="none" style={{ position: 'absolute', left: sx - 10 - i * 3, bottom: sb - 10 - i * 3, width: 20 + i * 6, height: 20 + i * 6, borderRadius: 16, backgroundColor: 'rgba(190,190,200,0.45)' }} />;
        })}
        <View pointerEvents="none" style={{ position: 'absolute', left: head.x - 22, bottom: cy - 9, width: 44, height: 18, borderRadius: 9, backgroundColor: kind === 'rocket' ? '#46503c' : '#3c4632', borderWidth: 2, borderColor: '#1e1e1e', transformOrigin: '50% 50%', transform: [{ rotate: `${angle}deg` }] }}>
          <View style={{ position: 'absolute', right: dir === 1 ? -8 : undefined, left: dir === -1 ? -8 : undefined, top: 2, width: 12, height: 12, borderRadius: 6, backgroundColor: '#963228' }} />
        </View>
      </>
    );
  }
  // bullet tracer from muzzle to head + muzzle flash at muzzle
  const tailLen = Math.min(48, len);
  return (
    <>
      {flash}
      <View pointerEvents="none" style={{ position: 'absolute', left: head.x - dir * tailLen, bottom: head.bottom - 2, width: tailLen, height: 4, borderRadius: 2, backgroundColor: '#ffe678', transformOrigin: dir === 1 ? '100% 50%' : '0% 50%', transform: [{ rotate: `${angle}deg` }] }} />
      <View pointerEvents="none" style={{ position: 'absolute', left: head.x - 4, bottom: head.bottom - 4, width: 8, height: 8, borderRadius: 4, backgroundColor: '#ffffdc' }} />
    </>
  );
}

export default function FightScene(props: Props) {
  const { battle, anim } = props;
  const slug = enemySlug(battle.enemy_name || '');
  const meta = ENEMY_META[slug] || ENEMY_META.thug;
  const sprites = ENEMY_SPRITES[slug] || ENEMY_SPRITES.thug;
  const iconUri = getEnemyBattleImage(meta[1]);
  const isActive = battle.status === 'active';
  const isVictory = battle.status === 'won';
  const isDefeat = battle.status === 'lost';

  const isMuted = useGameStore((s: any) => s.isMuted);
  const [phase, setPhase] = useState<Phase>('idle');
  const [prog, setProg] = useState(0);
  const timers = useRef<any[]>([]);

  useEffect(() => {
    if (!anim) return;
    timers.current.forEach(clearTimeout);
    timers.current = [];
    const hasEnemyTurn = anim.enemyDamage !== null || anim.enemyMiss;
    const seq: [Phase, number][] = (anim.action === 'defend' || anim.action === 'flee')
      ? []
      : [['pAtk', 520], ['eReact', 480]];
    if (hasEnemyTurn) seq.push(['eAtk', 560], ['pReact', 480]);
    let t = 0;
    seq.forEach(([p, dur]) => {
      timers.current.push(setTimeout(() => {
        setPhase(p); setProg(0);
        // weapon-matched SFX at the animation moment
        const wm = weaponMeta(props.equippedWeapon);
        if (p === 'pAtk') playFightSfx(playerSfx(props.equippedWeapon, wm[0], wm[1] === 'rocket' ? 'launcher' : wm[1]), isMuted);
        else if (p === 'eAtk') playFightSfx(ENEMY_SFX[slug] || 'pistol', isMuted);
        else if (p === 'eReact') playFightSfx(anim.playerMiss ? 'miss' : 'hit', isMuted);
        else if (p === 'pReact') playFightSfx(anim.enemyMiss ? 'miss' : 'hit', isMuted);
      }, t));
      t += dur;
    });
    timers.current.push(setTimeout(() => setPhase('idle'), t));
    return () => { timers.current.forEach(clearTimeout); };
  }, [anim?.key]);

  useEffect(() => {
    if (phase !== 'pAtk' && phase !== 'eAtk') return;
    const iv = setInterval(() => setProg((p) => Math.min(p + 1, 6)), 75);
    return () => clearInterval(iv);
  }, [phase]);

  const dead = isVictory && phase !== 'pAtk';
  const enemyPose = dead
    ? sprites.dead
    : phase === 'eAtk'
      ? sprites.swing1
        ? [sprites.swing1, sprites.swing2, sprites.swing3][Math.min(Math.floor(prog / 2), 2)]
        : sprites.shoot
      : phase === 'eReact'
        ? anim?.playerMiss ? sprites.dodge : anim && anim.playerDamage !== null ? sprites.hit : sprites.shoot
        : sprites.shoot;
  const wMeta = weaponMeta(props.equippedWeapon);
  const pSprites = PLAYER_WEAPON_SPRITES[wMeta[0]] || PLAYER_SPRITES;
  const playerPose =
    phase === 'pReact'
      ? anim?.enemyMiss ? pSprites.dodge : pSprites.hit
      : phase === 'pAtk' && pSprites.swing1
        ? [pSprites.swing1, pSprites.swing2, pSprites.swing3][Math.min(Math.floor(prog / 2), 2)]
        : pSprites.shoot;

  const eHpPct = Math.max(0, Math.min(1, battle.enemy_health / Math.max(1, battle.enemy_max_health)));
  const pHpPct = Math.max(0, Math.min(1, battle.player_health / Math.max(1, battle.player_max_health)));
  const enPct = Math.max(0, Math.min(1, battle.player_energy / Math.max(1, props.enMax)));

  return (
    <View style={styles.root}>
      <Image source={FIGHT_BG} style={styles.bg} resizeMode="cover" />
      {/* enemy plate */}
      <View style={styles.enemyPlate}>
        <View style={styles.plateRow}>
          <Text style={styles.enemyName} numberOfLines={1}>{battle.enemy_name}</Text>
          <Text style={styles.enemyLevel}>Lv {meta[0]}{BOSS_SLUGS.has(slug) ? ' BOSS' : ''}</Text>
        </View>
        <View style={styles.barTrack}>
          <View style={[styles.barFill, { width: `${eHpPct * 100}%`, backgroundColor: '#eb3c3c' }]} />
        </View>
        <Text style={styles.hpText}>{Math.max(0, battle.enemy_health)}/{battle.enemy_max_health}</Text>
      </View>
      <Text style={styles.turnText}>TURN {battle.turn}</Text>

      {/* stage */}
      <View style={styles.stage}>
        <View style={[styles.shadow, { left: W * 0.04 }]} />
        <View style={[styles.shadow, { right: W * 0.04 }]} />
        <Image source={enemyPose} style={[styles.fighter, styles.enemyFighter, dead && styles.deadFighter]} resizeMode="contain" />
        <Image source={playerPose} style={[styles.fighter, styles.playerFighter]} resizeMode="contain" />

        {/* circles above fighters */}
        <View style={[styles.circle, styles.enemyCircle, dead && styles.circleDead]}>
          {iconUri ? <Image source={{ uri: iconUri }} style={styles.circleImg} resizeMode="cover" /> : <Ionicons name="skull" size={34} color="#e74c3c" />}
          {dead && (
            <>
              <View style={[styles.redX, { transform: [{ rotate: '45deg' }] }]} />
              <View style={[styles.redX, { transform: [{ rotate: '-45deg' }] }]} />
            </>
          )}
        </View>
        <View style={[styles.circle, styles.playerCircle]}>
          {props.profilePic ? (
            <Image source={{ uri: props.profilePic }} style={styles.circleImg} resizeMode="cover" />
          ) : (
            <Text style={styles.initial}>{(props.playerName || '?').slice(0, 1).toUpperCase()}</Text>
          )}
        </View>

        {phase === 'pAtk' && <Projectile kind={wMeta[1]} color={wMeta[2]} dir={-1} prog={prog} from={muzzlePoint('player', PLAYER_MUZZLE[wMeta[0] === 'melee' && wMeta[1] !== 'melee' ? 'meleeSwing' : wMeta[0]] || PLAYER_MUZZLE.pistol)} to={chestPoint('enemy', ENEMY_MUZZLE[slug] || ENEMY_MUZZLE.thug)} />}
        {phase === 'eAtk' && <Projectile kind={meta[2]} color={meta[3]} dir={1} prog={prog} from={muzzlePoint('enemy', ENEMY_MUZZLE[slug] || ENEMY_MUZZLE.thug)} to={chestPoint('player', PLAYER_MUZZLE[wMeta[0]] || PLAYER_MUZZLE.pistol)} />}

        {phase === 'eReact' && anim?.playerMiss && <Text style={[styles.floatText, { left: W * 0.1 }]}>MISS!</Text>}
        {phase === 'eReact' && anim && anim.playerDamage !== null && (
          <Text style={[styles.floatText, styles.dmgText, { left: W * 0.12 }]}>-{anim.playerDamage}</Text>
        )}
        {phase === 'pReact' && anim?.enemyMiss && <Text style={[styles.floatText, { right: W * 0.1 }]}>MISS!</Text>}
        {phase === 'pReact' && anim && anim.enemyDamage !== null && (
          <Text style={[styles.floatText, styles.dmgText, { right: W * 0.12 }]}>-{anim.enemyDamage}</Text>
        )}
        {dead && phase === 'idle' && (
          <View style={styles.victoryBox}><Text style={styles.victoryText}>VICTORY!</Text></View>
        )}
        {isDefeat && phase === 'idle' && (
          <View style={styles.victoryBox}><Text style={[styles.victoryText, { color: '#ff6b6b' }]}>DEFEAT!</Text></View>
        )}
      </View>

      {/* command box */}
      <View style={styles.commandBox}>
        {props.showSkills && isActive ? (
          <>
            <View style={styles.skillsHeader}>
              <Text style={styles.skillsTitle}>SELECT SKILL</Text>
              <TouchableOpacity onPress={() => props.setShowSkills(false)}>
                <Ionicons name="close-circle" size={26} color="#aaa" />
              </TouchableOpacity>
            </View>
            <ScrollView style={styles.skillsScroll} showsVerticalScrollIndicator={false}>
              <View style={styles.skillsGrid}>
                {props.skills.map((skill: any) => (
                  <TouchableOpacity
                    key={skill.id}
                    style={[styles.skillButton, skill.cost > battle.player_energy && styles.skillDisabled]}
                    onPress={() => props.onAction('skill', skill.id)}
                    disabled={skill.cost > battle.player_energy || props.actionLoading}
                  >
                    <Ionicons name="flash" size={16} color="#e74c3c" />
                    <Text style={styles.skillName} numberOfLines={1}>{skill.name}</Text>
                    <Text style={styles.skillCost}>{skill.cost} EN</Text>
                  </TouchableOpacity>
                ))}
                {props.skills.length === 0 && <Text style={styles.noSkills}>No skills equipped</Text>}
              </View>
            </ScrollView>
          </>
        ) : (
          <View style={styles.commandGrid}>
            {([
              ['FIGHT', () => props.onAction('attack')],
              ['SPECIAL', () => props.setShowSkills(true)],
              ['DEFEND', () => props.onAction('defend')],
              ['RUN', () => props.onAction('flee')],
            ] as [string, () => void][]).map(([label, fn], i) => (
              <TouchableOpacity key={label} style={styles.commandBtn} onPress={fn} disabled={!isActive || props.actionLoading}>
                <Text style={[styles.commandText, i === 0 && styles.commandTextActive]}>
                  {i === 0 ? '▶ ' : '  '}{label}
                </Text>
              </TouchableOpacity>
            ))}
          </View>
        )}
        <View style={styles.divider} />
        <View style={styles.plateRow}>
          <Text style={styles.playerName} numberOfLines={1}>{props.playerName}</Text>
          <Text style={styles.enemyLevel}>Lv {props.playerLevel}</Text>
        </View>
        <View style={styles.barRow}>
          <Text style={[styles.barLabel, { color: '#ffa0a0' }]}>HP</Text>
          <View style={[styles.barTrack, styles.barFlex]}>
            <View style={[styles.barFill, { width: `${pHpPct * 100}%`, backgroundColor: '#eb3c3c' }]} />
          </View>
          <Text style={styles.barValue}>{Math.max(0, battle.player_health)}/{battle.player_max_health}</Text>
        </View>
        <View style={styles.barRow}>
          <Text style={[styles.barLabel, { color: '#a0c8ff' }]}>EN</Text>
          <View style={[styles.barTrack, styles.barFlex]}>
            <View style={[styles.barFill, { width: `${enPct * 100}%`, backgroundColor: '#3c8cff' }]} />
          </View>
          <Text style={styles.barValue}>{battle.player_energy}/{props.enMax}</Text>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: '#0a0a2a' },
  bg: { position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, width: '100%', height: '100%' },
  enemyPlate: {
    margin: 12, marginBottom: 0, backgroundColor: 'rgba(10,16,64,0.88)', borderWidth: 2,
    borderColor: '#ffffff', borderRadius: 12, paddingHorizontal: 12, paddingVertical: 8, maxWidth: W * 0.82,
  },
  plateRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  enemyName: { color: '#fff', fontSize: 19, fontWeight: 'bold', flexShrink: 1 },
  enemyLevel: { color: '#ffdc5a', fontSize: 14, fontWeight: 'bold', marginLeft: 10 },
  hpText: { color: '#ffb3b3', fontSize: 11, marginTop: 2 },
  turnText: { color: '#ffdc5a', fontSize: 11, fontWeight: 'bold', letterSpacing: 2, textAlign: 'right', marginRight: 14, marginTop: 4 },
  barTrack: { height: 12, borderRadius: 6, backgroundColor: '#282832', borderWidth: 1.5, borderColor: '#fff', overflow: 'hidden', marginTop: 5 },
  barFill: { height: '100%', borderRadius: 6 },
  stage: { flex: 1, position: 'relative' },
  shadow: { position: 'absolute', bottom: 16, width: W * 0.4, height: 26, borderRadius: 13, backgroundColor: 'rgba(0,0,0,0.55)' },
  fighter: { position: 'absolute', bottom: 22, width: W * 0.46, height: 250 },
  enemyFighter: { left: -W * 0.02 },
  playerFighter: { right: -W * 0.02 },
  deadFighter: { height: 110, bottom: 18 },
  circle: {
    position: 'absolute', top: 6, width: 74, height: 74, borderRadius: 37, overflow: 'hidden',
    backgroundColor: '#1e1e2d', borderWidth: 3, justifyContent: 'center', alignItems: 'center',
  },
  enemyCircle: { left: W * 0.13, borderColor: '#ff5050' },
  playerCircle: { right: W * 0.13, borderColor: '#ffc83c' },
  circleDead: { borderColor: '#828282' },
  circleImg: { width: '100%', height: '100%' },
  initial: { color: '#ffc83c', fontSize: 30, fontWeight: 'bold' },
  redX: { position: 'absolute', width: 86, height: 7, borderRadius: 4, backgroundColor: '#ff3c3c' },
  floatText: {
    position: 'absolute', top: 92, color: '#ffffff', fontSize: 30, fontWeight: 'bold',
    textShadowColor: '#000', textShadowOffset: { width: 2, height: 2 }, textShadowRadius: 2,
  },
  dmgText: { color: '#ff5050' },
  victoryBox: {
    position: 'absolute', alignSelf: 'center', top: '38%', backgroundColor: 'rgba(10,16,64,0.92)',
    borderWidth: 3, borderColor: '#ffd250', borderRadius: 14, paddingHorizontal: 34, paddingVertical: 14,
  },
  victoryText: { color: '#ffdc5a', fontSize: 34, fontWeight: 'bold', letterSpacing: 2 },
  commandBox: {
    margin: 12, marginTop: 0, backgroundColor: 'rgba(10,16,64,0.92)', borderWidth: 2,
    borderColor: '#ffffff', borderRadius: 14, padding: 14,
  },
  commandGrid: { flexDirection: 'row', flexWrap: 'wrap' },
  commandBtn: { width: '50%', paddingVertical: 9 },
  commandText: { color: '#c8d7ff', fontSize: 20, fontWeight: 'bold', letterSpacing: 1 },
  commandTextActive: { color: '#ffffff' },
  divider: { height: 1.5, backgroundColor: '#8caaff', marginVertical: 10 },
  playerName: { color: '#fff', fontSize: 18, fontWeight: 'bold', flexShrink: 1 },
  barRow: { flexDirection: 'row', alignItems: 'center', marginTop: 2 },
  barLabel: { width: 30, fontSize: 13, fontWeight: 'bold' },
  barFlex: { flex: 1, marginTop: 0 },
  barValue: { color: '#fff', fontSize: 13, marginLeft: 10, minWidth: 74 },
  skillsHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 },
  skillsTitle: { color: '#fff', fontSize: 15, fontWeight: 'bold', letterSpacing: 1 },
  skillsScroll: { maxHeight: 150 },
  skillsGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  skillButton: {
    backgroundColor: 'rgba(155,89,182,0.2)', borderRadius: 10, paddingVertical: 9, paddingHorizontal: 12,
    alignItems: 'center', width: '47%', flexGrow: 1, borderWidth: 1, borderColor: 'rgba(155,89,182,0.5)',
  },
  skillDisabled: { opacity: 0.35 },
  skillName: { color: '#fff', fontWeight: '600', marginTop: 3, fontSize: 12, textAlign: 'center' },
  skillCost: { color: '#7db8ff', fontSize: 10, marginTop: 2, fontWeight: '600' },
  noSkills: { color: '#aaa', fontSize: 13, padding: 12 },
});
