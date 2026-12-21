// Modèles 3D KayKit (Kay Lousberg, CC0) : Dungeon Remastered et Halloween Bits,
// copiés dans public/assets/models/kaykit. Une case du plateau mesure 2 unités
// KayKit, d'où l'échelle de base 0,5.
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

const BASE = "/assets/models/kaykit/";

export interface Piece {
  file: string;
  /** Échelle (x, y, z) appliquée après l'échelle de base. */
  scale?: [number, number, number];
  /** Décalage dans la case, en unités de case. */
  offset?: [number, number, number];
}

export const FLOORS = ["floor_tile_small.glb", "floor_tile_small_broken_A.glb", "floor_tile_small_broken_B.glb"];
export const WALL = "wall_half.glb";
export const TORCH = "torch_mounted.glb";
/** Hauteur des murs en cases : assez bas pour voir les figurines derrière. */
export const WALL_HEIGHT = 1.2;

/** Décor de la carte vers un modèle ; les autres restent en figurines de carton. */
export const DECOR_MODELS: Record<string, Piece> = {
  barrel: { file: "barrel_large.glb" },
  crate: { file: "box_large.glb" },
  table: { file: "table_medium.glb", scale: [0.9, 0.9, 0.9] },
  stool: { file: "stool.glb", scale: [1.2, 1.2, 1.2] },
  chest: { file: "chest.glb", offset: [0, 0, -0.15] },
  tombstone: { file: "gravestone.gltf" },
  grave: { file: "grave_A.gltf", scale: [0.9, 0.6, 1.8] },
  statue: { file: "pillar_decorated.glb", scale: [0.8, 0.5, 0.8] },
  fence: { file: "fence.gltf", scale: [0.5, 0.8, 1] },
  rocks: { file: "rubble_half.glb", scale: [0.5, 0.4, 0.6], offset: [-0.5, 0, 0] },
  banner: { file: "banner_red.glb", scale: [0.9, 0.5, 0.9] },
};

const loader = new GLTFLoader();
const cache = new Map<string, Promise<THREE.Object3D>>();

/** Charge un modèle une seule fois. */
export function load(file: string): Promise<THREE.Object3D> {
  let p = cache.get(file);
  if (!p) {
    p = loader.loadAsync(BASE + file).then((g) => {
      g.scene.updateMatrixWorld(true);
      return g.scene;
    });
    cache.set(file, p);
  }
  return p;
}

/**
 * Pose un modèle à plusieurs endroits avec des maillages instanciés : un appel
 * de dessin par sous-maillage, quel que soit le nombre de copies.
 */
export function instanced(model: THREE.Object3D, placements: THREE.Matrix4[]): THREE.Object3D[] {
  if (!placements.length) return [];
  const out: THREE.Object3D[] = [];
  const m = new THREE.Matrix4();
  model.traverse((o) => {
    if (!(o instanceof THREE.Mesh)) return;
    const mesh = new THREE.InstancedMesh(o.geometry, o.material, placements.length);
    placements.forEach((p, i) => mesh.setMatrixAt(i, m.multiplyMatrices(p, o.matrixWorld)));
    mesh.castShadow = mesh.receiveShadow = true;
    out.push(mesh);
  });
  return out;
}

/** Figurines des héros : classe 5e ou vocation d100 vers un aventurier KayKit. */
const HEROES: Record<string, string> = {
  fighter: "Knight",
  paladin: "Knight",
  barbarian: "Barbarian",
  rogue: "Rogue",
  monk: "Rogue",
  ranger: "Rogue_Hooded",
  wizard: "Mage",
  sorcerer: "Mage",
  warlock: "Mage",
  cleric: "Mage",
  druid: "Mage",
  bard: "Mage",
  sellsword: "Knight",
  inquisitor: "Rogue_Hooded",
  bonesetter: "Mage",
  cutpurse: "Rogue",
  gravedigger: "Barbarian",
};

/** Monstres qui ont une figurine ; les autres restent en carton. */
const MONSTERS: [RegExp, string][] = [
  [/lich|necromancer/, "Skeleton_Mage"],
  [/skeleton/, "Skeleton_Warrior"],
  [/risen|zombie/, "Skeleton_Minion"],
  [/bandit|thug|cutthroat|spy|assassin/, "Rogue_Hooded"],
  [/cultist|zealot|priest|mage/, "Mage"],
];

/** Fichier de la figurine d'un pion, ou null s'il n'en a pas. */
export function figureFile(token: { team: string; ref: string; figure?: string | null }): string | null {
  const name =
    token.team === "party"
      ? HEROES[token.figure ?? ""] ?? "Knight"
      : MONSTERS.find(([re]) => re.test(token.ref))?.[1];
  return name ? `characters/${name}.glb` : null;
}

const figures = new Map<string, Promise<{ scene: THREE.Object3D; clips: THREE.AnimationClip[]; height: number }>>();

/** Charge une figurine animée une fois ; chaque pion en reçoit une copie. */
export function loadFigure(file: string) {
  let p = figures.get(file);
  if (!p) {
    p = loader.loadAsync(BASE + file).then((g) => {
      g.scene.traverse((o) => {
        if (o instanceof THREE.Mesh) o.castShadow = true;
      });
      const height = new THREE.Box3().setFromObject(g.scene).getSize(new THREE.Vector3()).y;
      return { scene: g.scene, clips: g.animations, height };
    });
    figures.set(file, p);
  }
  return p;
}
