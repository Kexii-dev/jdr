// Correspondances entre les données de la carte et la planche « Tiny Dungeon »
// de Kenney (CC0) : une planche de 12 × 11 tuiles de 16 px. Partagé par la
// grille 2D et le plateau 3D.
import type { Token } from "../types";

export const TILE = 16;
export const COLS = 12;
export const ROWS = 11;

/** Monstres du SRD vers les sprites de la planche (repli : brigand encapuchonné). */
export const MONSTERS: [RegExp, number][] = [
  [/clockwork|automaton|walker|carriage/, 97],
  [/goblin|bandit|thug|pirate/, 112],
  [/orc|hobgoblin|cultist|zealot|bugbear/, 111],
  [/ooze|slime|jelly|pudding/, 108],
  [/ogre|troll|giant|cyclops|lurker/, 109],
  [/crab|scorpion/, 110],
  [/bat/, 120],
  [/ghost|specter|wraith|shadow/, 121],
  [/spider/, 122],
  [/rat/, 123],
  [/wolf|dog|jackal|hyena|boar/, 124],
  [/skeleton|zombie|ghoul|risen/, 100],
];

/** Décor (même planche). Portes et bannières s'accrochent au mur ; le reste pose sur le sol. */
export const DECOR: Record<string, number> = {
  barrel: 82,
  crate: 63,
  shelf: 75,
  table: 72,
  stool: 73,
  anvil: 74,
  chest: 89,
  sack: 66,
  tombstone: 64,
  grave: 65,
  well: 31,
  fountain: 32,
  statue: 41,
  fence: 77,
  cart: 54,
  rocks: 42,
  door: 46,
  banner: 29,
};
export const ON_WALL = new Set(["door", "banner"]);

export const sprite = (t: Pick<Token, "ref">) => MONSTERS.find(([re]) => re.test(t.ref))?.[1] ?? 111;

/** Murs à dessiner : le décor bloquant arrive dans les murs, mais se dessine sur du sol. */
export function wallSet(
  walls: [number, number][],
  decor: { kind: string; x: number; y: number }[] = [],
): Set<string> {
  const kinds = new Map(decor.map((d) => [`${d.x},${d.y}`, d.kind]));
  return new Set(
    walls.map(([x, y]) => `${x},${y}`).filter((k) => !kinds.has(k) || ON_WALL.has(kinds.get(k)!)),
  );
}
