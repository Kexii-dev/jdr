// Ce qui s'est passé entre deux vues de la rencontre, pour l'animer : le
// serveur n'envoie que des états, on en déduit trajets, coups, soins et chutes.
import type { EncounterView } from "../types";

/** Vitesse de marche des figurines, en cases par seconde. */
export const SPEED = 3;
/** Délai entre le début d'une attaque et le coup qui porte, en secondes. */
const IMPACT = 0.45;

export type Cue =
  | { kind: "move"; path: [number, number][] }
  | { kind: "strike"; at: [number, number]; delay: number }
  | { kind: "hit"; amount: number; delay: number }
  | { kind: "heal"; amount: number; delay: number }
  | { kind: "fall"; delay: number };

/** Plus court chemin sur la grille (8 directions, murs exclus), cases de départ et d'arrivée comprises. */
export function path(enc: EncounterView, from: [number, number], to: [number, number]): [number, number][] {
  const key = (x: number, y: number) => y * enc.width + x;
  const walls = new Set(enc.walls.map(([x, y]) => key(x, y)));
  const prev = new Map<number, number>([[key(...from), -1]]);
  const queue: [number, number][] = [from];
  const goal = key(...to);
  while (queue.length) {
    const [x, y] = queue.shift()!;
    if (key(x, y) === goal) break;
    for (let dx = -1; dx <= 1; dx++)
      for (let dy = -1; dy <= 1; dy++) {
        const nx = x + dx;
        const ny = y + dy;
        if ((!dx && !dy) || nx < 0 || ny < 0 || nx >= enc.width || ny >= enc.height) continue;
        const k = key(nx, ny);
        // Pas de coin coupé à travers un mur.
        if (prev.has(k) || walls.has(k) || walls.has(key(x, ny)) || walls.has(key(nx, y))) continue;
        prev.set(k, key(x, y));
        queue.push([nx, ny]);
      }
  }
  if (!prev.has(goal)) return [from, to];
  const out: [number, number][] = [];
  for (let k = goal; k !== -1; k = prev.get(k)!) out.unshift([k % enc.width, Math.floor(k / enc.width)]);
  return out;
}

/** Indices visuels par pion ; l'auteur d'un coup est le combattant dont c'était le tour. */
export function diff(before: EncounterView | null, after: EncounterView): Map<string, Cue[]> {
  const cues = new Map<string, Cue[]>();
  if (!before) return cues;
  const add = (id: string, c: Cue) => cues.set(id, [...(cues.get(id) ?? []), c]);
  const old = new Map(before.tokens.map((t) => [t.id, t]));
  const walked = new Map<string, number>();

  for (const t of after.tokens) {
    const o = old.get(t.id);
    if (o && (o.x !== t.x || o.y !== t.y)) {
      const p = path(after, [o.x, o.y], [t.x, t.y]);
      add(t.id, { kind: "move", path: p });
      walked.set(t.id, (p.length - 1) / SPEED);
    }
  }

  const actor = before.active;
  const start = (actor && walked.get(actor)) || 0;
  for (const t of after.tokens) {
    const o = old.get(t.id);
    if (!o) continue;
    if (t.hp < o.hp) {
      const by = actor && actor !== t.id ? actor : null;
      if (by) add(by, { kind: "strike", at: [t.x, t.y], delay: start });
      add(t.id, { kind: "hit", amount: o.hp - t.hp, delay: by ? start + IMPACT : 0 });
    } else if (t.hp > o.hp) {
      add(t.id, { kind: "heal", amount: t.hp - o.hp, delay: start + IMPACT });
    }
    if ((t.down || t.dead) && !(o.down || o.dead)) add(t.id, { kind: "fall", delay: start + IMPACT + 0.3 });
  }
  return cues;
}
