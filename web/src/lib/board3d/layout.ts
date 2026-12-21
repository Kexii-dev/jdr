// Construit la partie fixe du plateau (sol, murs, décor) à partir de la vue
// de la rencontre. Une case (x, y) occupe le carré [x, x+1] × [y, y+1] du plan
// XZ ; le haut de la carte est vers -Z.
import * as THREE from "three";
import { DECOR, ON_WALL, wallSet } from "../tiles/catalog";
import type { EncounterView } from "../types";
import { tile } from "./textures";

export const WALL_HEIGHT = 1.1;
const FLOORS = [48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 42];
const WALL_FACE = 40;
const WALL_TOP = 57;
const noise = (x: number, y: number) => ((x * 73856093) ^ (y * 19349663)) >>> 0;

const material = (index: number) =>
  new THREE.MeshStandardMaterial({ map: tile(index), roughness: 0.95, metalness: 0 });

/** Sol, murs et décor : quelques maillages instanciés, donc peu d'appels de dessin. */
export function buildMap(enc: EncounterView): THREE.Group {
  const group = new THREE.Group();
  const walls = wallSet(enc.walls, enc.decor);
  const m = new THREE.Matrix4();

  // Sol : une instance par case libre, regroupées par variante de tuile.
  const floors = new Map<number, [number, number][]>();
  for (let y = 0; y < enc.height; y++)
    for (let x = 0; x < enc.width; x++) {
      if (walls.has(`${x},${y}`)) continue;
      const t = FLOORS[noise(x, y) % FLOORS.length];
      floors.set(t, [...(floors.get(t) ?? []), [x, y]]);
    }
  const plane = new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);
  for (const [t, cells] of floors) {
    const mesh = new THREE.InstancedMesh(plane, material(t), cells.length);
    cells.forEach(([x, y], i) => mesh.setMatrixAt(i, m.makeTranslation(x + 0.5, 0, y + 0.5)));
    mesh.receiveShadow = true;
    group.add(mesh);
  }

  // Quadrillage discret : les cases restent lisibles pour la tactique.
  const pts: number[] = [];
  for (let x = 0; x <= enc.width; x++) pts.push(x, 0.002, 0, x, 0.002, enc.height);
  for (let y = 0; y <= enc.height; y++) pts.push(0, 0.002, y, enc.width, 0.002, y);
  const lines = new THREE.BufferGeometry();
  lines.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  group.add(
    new THREE.LineSegments(
      lines,
      new THREE.LineBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.18 }),
    ),
  );

  // Murs : des blocs aux faces en briques et au dessus sombre.
  if (walls.size) {
    const box = new THREE.BoxGeometry(1, WALL_HEIGHT, 1);
    const side = material(WALL_FACE);
    const top = material(WALL_TOP);
    // Ordre des faces d'une boîte : +x, -x, +y (dessus), -y, +z, -z.
    const mesh = new THREE.InstancedMesh(box, [side, side, top, top, side, side], walls.size);
    [...walls].forEach((k, i) => {
      const [x, y] = k.split(",").map(Number);
      mesh.setMatrixAt(i, m.makeTranslation(x + 0.5, WALL_HEIGHT / 2, y + 0.5));
    });
    mesh.castShadow = mesh.receiveShadow = true;
    group.add(mesh);
  }

  // Décor : des « figurines en carton » debout, en attendant les modèles 3D.
  for (const d of enc.decor ?? []) {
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
      // Accroché à la face sud du mur (côté caméra).
      card.position.set(d.x + 0.5, 0.5, d.y + 1.01);
    } else {
      card.position.set(d.x + 0.5, 0.45, d.y + 0.5);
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

/** Libère la mémoire graphique d'un plateau remplacé. */
export function dispose(group: THREE.Group) {
  group.traverse((o) => {
    if (o instanceof THREE.Mesh || o instanceof THREE.LineSegments) {
      o.geometry.dispose();
      for (const mat of [o.material].flat()) mat.dispose();
    }
  });
}
