// Construit la partie fixe du plateau (sol, murs, décor) à partir de la vue
// de la rencontre. Une case (x, y) occupe le carré [x, x+1] × [y, y+1] du plan
// XZ ; le haut de la carte est vers -Z.
import * as THREE from "three";
import { DECOR, ON_WALL, wallSet } from "../tiles/catalog";
import type { EncounterView } from "../types";
import { DECOR_MODELS, FLOORS, TORCH, WALL, WALL_HEIGHT, instanced, load } from "./models";
import { tile } from "./textures";

const noise = (x: number, y: number) => ((x * 73856093) ^ (y * 19349663)) >>> 0;
const S = 0.5;
const UP = new THREE.Vector3(0, 1, 0);

/** Matrice de pose : position (cases), rotation autour de Y, échelle. */
function place(x: number, y: number, z: number, turn = 0, scale: [number, number, number] = [1, 1, 1]) {
  return new THREE.Matrix4().compose(
    new THREE.Vector3(x, y, z),
    new THREE.Quaternion().setFromAxisAngle(UP, turn),
    new THREE.Vector3(S * scale[0], S * scale[1], S * scale[2]),
  );
}

/** Sol, murs et décor : quelques maillages instanciés, donc peu d'appels de dessin. */
export async function buildMap(enc: EncounterView): Promise<THREE.Group> {
  const group = new THREE.Group();
  const walls = wallSet(enc.walls, enc.decor);
  const isWall = (x: number, y: number) =>
    x < 0 || y < 0 || x >= enc.width || y >= enc.height ? false : walls.has(`${x},${y}`);
  const decorAt = new Map((enc.decor ?? []).map((d) => [`${d.x},${d.y}`, d]));

  // Sol : dalles KayKit (2 × 2 unités), quelques-unes fêlées.
  const floors = new Map<string, THREE.Matrix4[]>(FLOORS.map((f) => [f, []]));
  for (let y = 0; y < enc.height; y++)
    for (let x = 0; x < enc.width; x++) {
      if (isWall(x, y)) continue;
      const n = noise(x, y) % 10;
      const f = n === 0 ? FLOORS[1] : n === 1 ? FLOORS[2] : FLOORS[0];
      floors.get(f)!.push(place(x + 0.5, 0, y + 0.5, ((n % 4) * Math.PI) / 2));
    }

  // Murs : un pan de mur sur chaque côté d'une case de mur qui donne sur le sol,
  // posé à l'intérieur de la case de mur ; le dessus est fermé par un bloc sombre.
  const wallSides: THREE.Matrix4[] = [];
  const wallTops: [number, number][] = [];
  const hy = WALL_HEIGHT / (4 * S);
  for (const k of walls) {
    const [x, y] = k.split(",").map(Number);
    wallTops.push([x, y]);
    // wall_half va de x=0 à x=2 (une case) et a 1 unité d'épaisseur sur z.
    if (!isWall(x, y + 1) && y + 1 < enc.height) wallSides.push(place(x, 0, y + 0.75, 0, [1, hy, 1]));
    if (!isWall(x, y - 1) && y > 0) wallSides.push(place(x + 1, 0, y + 0.25, Math.PI, [1, hy, 1]));
    if (!isWall(x + 1, y) && x + 1 < enc.width) wallSides.push(place(x + 0.75, 0, y + 1, Math.PI / 2, [1, hy, 1]));
    if (!isWall(x - 1, y) && x > 0) wallSides.push(place(x + 0.25, 0, y, -Math.PI / 2, [1, hy, 1]));
  }

  // Torches murales : sur les faces sud (côté caméra), bien espacées, quatre au plus
  // (chacune porte une lumière, qui coûte cher à dessiner).
  const torches: [number, number][] = [];
  const faces = [...walls]
    .map((k) => k.split(",").map(Number) as [number, number])
    .filter(([x, y]) => y + 1 < enc.height && !isWall(x, y + 1) && !decorAt.has(`${x},${y}`))
    .sort((a, b) => noise(...a) - noise(...b));
  for (const [x, y] of faces) {
    if (torches.length >= 4) break;
    if (torches.every(([tx, ty]) => Math.hypot(tx - x, ty - y) >= 4)) torches.push([x, y]);
  }
  group.userData.torches = torches.map(([x, y]) => [x + 0.5, 1.0, y + 1.3]);

  // Décor en modèles 3D, regroupé par fichier.
  const props = new Map<string, THREE.Matrix4[]>();
  const cards: { kind: string; x: number; y: number }[] = [];
  for (const d of enc.decor ?? []) {
    const piece = DECOR_MODELS[d.kind];
    if (!piece) {
      cards.push(d);
      continue;
    }
    const [ox, oy, oz] = piece.offset ?? [0, 0, 0];
    let m: THREE.Matrix4;
    if (ON_WALL.has(d.kind)) {
      // Accroché à la face sud du mur (côté caméra).
      m = place(d.x + 0.5 + ox, oy, d.y + 0.75 + oz, 0, piece.scale);
    } else {
      // Les objets alignés (clôtures, tombes) suivent leurs voisins.
      const along = decorAt.get(`${d.x},${d.y - 1}`)?.kind === d.kind || decorAt.get(`${d.x},${d.y + 1}`)?.kind === d.kind;
      m = place(d.x + 0.5 + ox, oy, d.y + 0.5 + oz, along ? Math.PI / 2 : 0, piece.scale);
    }
    props.set(piece.file, [...(props.get(piece.file) ?? []), m]);
  }

  props.set(TORCH, torches.map(([x, y]) => place(x + 0.5, 0.75, y + 1.0, 0, [1, 1, 1])));
  const files = [...floors.keys(), WALL, ...props.keys()];
  const models = new Map(await Promise.all(files.map(async (f) => [f, await load(f)] as const)));
  for (const [f, ms] of floors) group.add(...instanced(models.get(f)!, ms));
  group.add(...instanced(models.get(WALL)!, wallSides));
  for (const [f, ms] of props) group.add(...instanced(models.get(f)!, ms));

  if (wallTops.length) {
    const top = new THREE.InstancedMesh(
      new THREE.BoxGeometry(1, 0.06, 1),
      new THREE.MeshStandardMaterial({ color: 0x57504a, roughness: 1 }),
      wallTops.length,
    );
    wallTops.forEach(([x, y], i) =>
      top.setMatrixAt(i, new THREE.Matrix4().makeTranslation(x + 0.5, WALL_HEIGHT, y + 0.5)),
    );
    top.castShadow = true;
    group.add(top);
  }

  // Quadrillage discret : les cases restent lisibles pour la tactique.
  const pts: number[] = [];
  for (let x = 0; x <= enc.width; x++) pts.push(x, 0.06, 0, x, 0.06, enc.height);
  for (let y = 0; y <= enc.height; y++) pts.push(0, 0.06, y, enc.width, 0.06, y);
  const lines = new THREE.BufferGeometry();
  lines.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  group.add(
    new THREE.LineSegments(
      lines,
      new THREE.LineBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.25 }),
    ),
  );

  // Décor sans modèle : « figurines en carton » tirées de la planche Tiny Dungeon.
  for (const d of cards) {
    const index = DECOR[d.kind];
    if (index === undefined) continue;
    const mat = new THREE.MeshStandardMaterial({
      map: tile(index),
      transparent: true,
      alphaTest: 0.5,
      side: THREE.DoubleSide,
    });
    const card = new THREE.Mesh(new THREE.PlaneGeometry(0.9, 0.9), mat);
    if (ON_WALL.has(d.kind)) {
      card.position.set(d.x + 0.5, 0.5, d.y + 1.01);
    } else {
      card.position.set(d.x + 0.5, 0.5, d.y + 0.5);
      card.castShadow = true;
    }
    card.customDepthMaterial = new THREE.MeshDepthMaterial({
      depthPacking: THREE.RGBADepthPacking,
      map: mat.map,
      alphaTest: 0.5,
    });
    group.add(card);
  }
  return group;
}

/** Libère la mémoire propre à un plateau remplacé (les modèles chargés restent en cache). */
export function dispose(group: THREE.Group) {
  group.traverse((o) => {
    if (o instanceof THREE.InstancedMesh) o.dispose();
    else if (o instanceof THREE.LineSegments || (o instanceof THREE.Mesh && !(o instanceof THREE.InstancedMesh))) {
      o.geometry.dispose();
      for (const mat of [o.material].flat()) mat.dispose();
    }
  });
}
