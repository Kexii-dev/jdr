// Idées de noms pour le bouton « 🎲 » de la personnalisation, par système et par genre.
import type { Gender } from "./types";

const NAMES: Record<string, Record<Gender, string[]>> = {
  dnd5e: {
    f: ["Aelis", "Brunehilde", "Cassia", "Eryn", "Faelwen", "Isaure", "Kaelith", "Liora", "Maëlle Vive-Lame", "Nerys", "Oriane", "Sigrid Forgeclaire", "Thaïs", "Ysolde"],
    m: ["Alaric", "Borin Barbe-de-Fer", "Caelan", "Doran", "Eldric", "Faramond", "Gauvain", "Hadrien", "Ivar", "Kael", "Lothar", "Orin Pied-Léger", "Théodric", "Wulfric"],
  },
  d100: {
    f: ["Aubrée", "Berthe la Rousse", "Clothilde", "Ermeline", "Gisla", "Hersende", "Jehanne Malemort", "Mahaut", "Odile Sans-Terre", "Perrine", "Richilde", "Ysabeau"],
    m: ["Aubin", "Bertrand le Borgne", "Conrad", "Enguerrand", "Gaspard Noirepierre", "Guntram", "Hugues", "Josse", "Mathurin", "Osric", "Renaud Tranche-Suie", "Thibaut"],
  },
};

/** Un nom au hasard, différent de `current`. */
export function suggestName(system: string | undefined, gender: Gender, current = ""): string {
  const list = (NAMES[system ?? ""] ?? NAMES.dnd5e)[gender].filter((n) => n !== current);
  return list[Math.floor(Math.random() * list.length)];
}
