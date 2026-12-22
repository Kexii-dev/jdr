// Vues envoyées par le serveur (voir jdr/rules/dnd5e/views.py).

export interface Appearance {
  style: "lorelei";
  head: number;
  hair: number;
  eyes: number;
  eyebrows: number;
  mouth: number;
  nose: number;
  beard: number;
  glasses: number;
  earrings: number;
  freckles: boolean;
  flowers: boolean;
  skin: string;
  hair_color: string;
  background: string;
}

/** Genre du personnage ; null dans les parties créées avant ce choix. */
export type Gender = "f" | "m";

export interface Token {
  id: string;
  /** Personnage ou monstre du SRD (choisit le sprite). */
  ref: string;
  gender?: Gender | null;
  appearance: Appearance | null;
  /** Classe (5e) ou vocation (d100) d'un héros : choisit sa figurine 3D. */
  figure?: string | null;
  name: string;
  team: "party" | "enemies";
  x: number;
  y: number;
  /** Cases occupées en largeur et en hauteur (grandes machines, véhicules). */
  w?: number;
  h?: number;
  hp: number;
  hp_max: number;
  ac: number;
  /** Résumé affiché sur la TV (dépend du système de règles). */
  summary?: string;
  down: boolean;
  dead: boolean;
  conditions: string[];
}

export interface EncounterView {
  width: number;
  height: number;
  walls: [number, number][];
  /** Objets du décor (tonneaux, portes…), dessinés sur la carte. */
  decor?: { kind: string; x: number; y: number }[];
  tokens: Token[];
  order: string[];
  active: string | null;
  round: number;
  winner: "party" | "enemies" | null;
}

/** Bilan d'un combattant sur la dernière rencontre (voir jdr/rules/battle.py). */
export interface BattleStat {
  id: string;
  name: string;
  team: "party" | "enemies";
  attacks: number;
  hits: number;
  dealt: number;
  taken: number;
  healed: number;
}

/** Dé décisif à faire rouler ; `id` croît au fil de la partie, comme celui des coups. */
export interface Roll {
  id: number;
  sides: 20 | 100;
  value: number;
  text: string;
  /** null : le MJ juge du résultat. */
  ok: boolean | null;
}

/** Issue d'un coup ou d'un soin ; `id` croît au fil de la partie. */
export interface BattleResult {
  id: number;
  kind: "hit" | "miss" | "heal";
  team: "party" | "enemies";
  text: string;
}

export interface StoryEntry {
  kind: "gm" | "whisper" | "player" | "roll" | "info" | "scene";
  text: string;
  who: string | null;
}

export interface GmStatus {
  enabled: boolean;
  busy: boolean;
  scene: string | null;
}

export interface Journal {
  adventure: string | null;
  scene: string | null;
  scenes: { title: string; summary: string }[];
  notes: string[];
  epilogue: string | null;
}

/** Une partie enregistrée, telle que la liste de l'accueil la montre. */
export interface SavedGame {
  code: string;
  name: string;
  status: "lobby" | "playing" | "over" | "unreadable";
  started_at: string;
  played_at: string;
  system: string;
  extensions: string[];
  adventure: string | null;
  scene: string | null;
  players: string[];
  characters: string[];
}

export interface AdventureInfo {
  id: string;
  title: string;
  pitch: string;
  players: string;
  /** Extensions qu'exige l'aventure (steampunk…). */
  extensions?: string[];
}

export interface TvView {
  /** Système de règles de la partie (dnd5e, d100…). */
  system?: string;
  /** Extensions cochées à la création (steampunk…). */
  extensions?: string[];
  game: { id: string; name: string };
  players: { id: string; name: string }[];
  characters: {
    id: string;
    name: string;
    player_id: string | null;
    class: string;
    hp: number;
    hp_max: number;
    gender?: Gender | null;
    appearance: Appearance | null;
  }[];
  encounter: EncounterView | null;
  battle_stats: BattleStat[];
  rolls: Roll[];
  log: string[];
  story: StoryEntry[];
  gm: GmStatus;
  journal: Journal;
}

export interface Field {
  label: string;
  value: string | number;
  /** Explication pour les débutants, affichée en touchant la ligne. */
  help?: string;
}

export interface Section {
  title: string;
  fields: Field[];
}

export interface Action {
  id: string;
  label: string;
  param?: "target" | "cell";
  options?: { value: string; label: string }[];
  cells?: [number, number][];
  /** Pour « Soigner » : ce qui soigne, sa zone d'effet et les alliés à portée. */
  sources?: HealSource[];
}

export interface HealSource {
  value: string;
  label: string;
  zone: [number, number][];
  targets: string[];
}

export interface ItemAction {
  op: "use" | "equip" | "unequip" | "give" | "heal" | "gadget" | "repair";
  label: string;
  /** Personnages possibles ; absent quand l'action n'a pas de cible. */
  targets?: { value: string; label: string }[];
}

export interface InventoryItem {
  id: string;
  label: string;
  quantity: number;
  equipped: boolean;
  note: string;
  actions: ItemAction[];
}

export interface ShopLine {
  id: string;
  label: string;
  price: string;
  affordable?: boolean;
  /** Caractéristiques ; vide pour un objet sans effet chiffré (corde, torche…). */
  facts: { label: string; value: string }[];
}

export interface ShopView {
  name: string;
  buy: ShopLine[];
  sell: ShopLine[];
}

export interface ProgressOption {
  kind: string;
  key: string;
  label: string;
  detail: string;
  cost: number;
}

export interface ProgressView {
  xp: number;
  options: ProgressOption[];
  /** Coût du moins cher des achats possibles, même hors de portée. */
  next: number | null;
}

export interface CharacterView {
  id: string;
  name: string;
  gender?: Gender | null;
  appearance: Appearance | null;
  sections: Section[];
  inventory?: InventoryItem[];
  /** Capacités et talents de soin, utilisables hors combat depuis la fiche. */
  abilities?: InventoryItem[];
  /** Bourse lisible (« 15 po », « 20 sous »). */
  purse?: string;
  /** Boutique ouverte par le MJ, hors combat. */
  shop?: ShopView | null;
  /** Dépense de l'expérience (d100), hors combat. */
  progress?: ProgressView | null;
  combat: {
    hp: number;
    hp_max: number;
    conditions: string[];
    unit?: string;
    /** Cases à portée d'attaque, pendant son tour. */
    attack_zone?: [number, number][];
  } | null;
  your_turn: boolean;
  actions: Action[];
  /** Actions hors combat proposées au joueur (relancer un test…). */
  offers?: Action[];
}

export interface PlayerView {
  system?: string;
  extensions?: string[];
  player: { id: string; name: string };
  characters: CharacterView[];
  battle_stats: BattleStat[];
  claimable: { id: string; name: string; class: string; gender?: Gender | null }[];
  battle_results: BattleResult[];
  rolls: Roll[];
  encounter: EncounterView | null;
  story: StoryEntry[];
  gm: GmStatus;
  journal: Journal;
  can_speak: boolean;
  /** Peut-on créer un personnage maintenant (hors combat) ? */
  can_create?: boolean;
  /** Peut-on rendre le sien (au salon, avant l'aventure) ? */
  can_release?: boolean;
}

// --- Création libre d'un personnage (voir jdr/rules/creation.py) ---

export interface CreationOption {
  id: string;
  labels: Record<Gender, string>;
  detail: string;
  help: string;
  /** Compétences données d'office. */
  grants: string[];
  picks: { title: string; count: number; options: string[] } | null;
  bonuses: Record<string, number>[];
  suggested: { choices: Record<string, string>; stats: Record<string, number> };
}

export interface CreationForm {
  steps: { key: string; title: string; hint: string; options: CreationOption[] }[];
  stats: {
    hint: string;
    rows: { id: string; label: string; help: string }[];
    step: number;
    /** Points que coûte chaque valeur permise. */
    costs: Record<number, number>;
    budget: number;
    notes: Record<number, string>;
  };
  skills: Record<string, { label: string; help: string }>;
}

export interface HeroDraft {
  name: string;
  gender: Gender;
  appearance: Appearance;
  choices: Record<string, string>;
  stats: Record<string, number>;
  bonus: Record<string, number>;
  skills: Record<string, string[]>;
}
