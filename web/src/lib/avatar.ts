// Portraits des personnages, dessinés dans le navigateur avec DiceBear.
// Style « Lorelei » de Lisa Wischofsky : dessins CC0, bibliothèque MIT.
import { createAvatar } from "@dicebear/core";
import * as lorelei from "@dicebear/lorelei";
import { schema } from "@dicebear/lorelei";
import type { Appearance, Gender } from "./types";

const MOUTHS = (schema.properties?.mouth as { items: { enum: string[] } }).items.enum;

export const LIMITS = {
  head: 4,
  hair: 48,
  eyes: 24,
  eyebrows: 13,
  mouth: MOUTHS.length,
  nose: 6,
  beard: 2,
  glasses: 5,
  earrings: 3,
} as const;

export const SKINS = ["f2d3b1", "ecad80", "d08b5b", "ae5d29", "8d5524", "614335", "c9e4ca", "a7c5eb"];
export const HAIR_COLORS = ["2c1b18", "4a312c", "a55728", "b58143", "d6b370", "e8e1e1", "c93305", "4b6a88"];
export const BACKGROUNDS = ["3f7fbf", "5b8c5a", "b5432f", "8a5fbf", "d9a441", "4a4136", "2f6f73", "9b5d73"];

/** Coiffures tirées au hasard selon le genre ; l'éditeur, lui, les propose toutes. */
const HAIR: Record<Gender, number[]> = {
  f: [10, 13, 14, 15, 16, 17, 18, 19, 21, 23, 24, 26, 29, 30, 31, 32, 33, 35, 36, 38, 40, 41, 42, 45, 46, 48],
  m: [1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 20, 22, 25, 27, 28, 39, 43, 44, 47],
};

const pad = (n: number) => `variant${String(n).padStart(2, "0")}`;

/** Petit hachage stable : chaque personnage a un visage par défaut bien à lui. */
function hash(seed: string): () => number {
  let h = 2166136261;
  for (const ch of seed) h = Math.imul(h ^ ch.charCodeAt(0), 16777619);
  return () => {
    h = Math.imul(h ^ (h >>> 15), 2246822507);
    h = Math.imul(h ^ (h >>> 13), 3266489909);
    return ((h ^= h >>> 16) >>> 0) / 4294967296;
  };
}

export function randomLook(
  seed: string = Math.random().toString(36),
  gender?: Gender | null,
): Appearance {
  const r = hash(seed);
  const pick = (n: number) => 1 + Math.floor(r() * n);
  const from = <T,>(list: T[]) => list[Math.floor(r() * list.length)];
  const look: Appearance = {
    style: "lorelei",
    head: pick(LIMITS.head),
    hair: pick(LIMITS.hair),
    eyes: pick(LIMITS.eyes),
    eyebrows: pick(LIMITS.eyebrows),
    mouth: pick(LIMITS.mouth),
    nose: pick(LIMITS.nose),
    beard: r() < 0.25 ? pick(LIMITS.beard) : 0,
    glasses: r() < 0.12 ? pick(LIMITS.glasses) : 0,
    earrings: r() < 0.2 ? pick(LIMITS.earrings) : 0,
    freckles: r() < 0.2,
    flowers: false,
    skin: from(SKINS.slice(0, 6)),
    hair_color: from(HAIR_COLORS),
    background: from(BACKGROUNDS),
  };
  return gender ? fitLook(look, gender, r) : look;
}

/** Accorde un portrait au genre : coiffure, barbe et boucles d'oreilles ; le reste ne bouge pas. */
export function fitLook(look: Appearance, gender: Gender, r: () => number = Math.random): Appearance {
  const hair = HAIR[gender];
  const pick = (n: number) => 1 + Math.floor(r() * n);
  return {
    ...look,
    hair: hair[Math.floor(r() * hair.length)],
    beard: gender === "m" && r() < 0.5 ? pick(LIMITS.beard) : 0,
    earrings: r() < (gender === "f" ? 0.5 : 0.1) ? pick(LIMITS.earrings) : 0,
  };
}

const cache = new Map<string, string>();

/** Image (data URI SVG) du portrait ; sans choix du joueur, un visage tiré du nom. */
export function portrait(
  look: Appearance | null | undefined,
  seed: string,
  gender?: Gender | null,
): string {
  const a = look ?? randomLook(seed, gender);
  const key = JSON.stringify(a);
  const hit = cache.get(key);
  if (hit) return hit;
  // Les variantes sont calculées : on vérifie leurs bornes côté serveur.
  const options = {
    head: [pad(a.head)],
    hair: [pad(a.hair)],
    eyes: [pad(a.eyes)],
    eyebrows: [pad(a.eyebrows)],
    mouth: [MOUTHS[a.mouth - 1] ?? MOUTHS[0]],
    nose: [pad(a.nose)],
    beard: [pad(Math.max(1, a.beard))],
    beardProbability: a.beard ? 100 : 0,
    glasses: [pad(Math.max(1, a.glasses))],
    glassesProbability: a.glasses ? 100 : 0,
    earrings: [pad(Math.max(1, a.earrings))],
    earringsProbability: a.earrings ? 100 : 0,
    frecklesProbability: a.freckles ? 100 : 0,
    hairAccessoriesProbability: a.flowers ? 100 : 0,
    hairAccessoriesColor: ["e86e8a"],
    skinColor: [a.skin],
    hairColor: [a.hair_color],
    backgroundColor: [a.background],
  } as unknown as Partial<lorelei.Options>;
  const uri = createAvatar(lorelei, { seed, ...options }).toDataUri();
  cache.set(key, uri);
  return uri;
}
