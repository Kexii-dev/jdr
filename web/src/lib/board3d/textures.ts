// Textures du plateau 3D : tuiles de la planche Tiny Dungeon (CC0) et
// portraits DiceBear, rendus nets (pixel art) et mis en cache.
import * as THREE from "three";
import { portrait } from "../avatar";
import sheetUrl from "../tiles/tiny-dungeon.png";
import { COLS, ROWS, TILE } from "../tiles/catalog";
import type { Appearance, Gender } from "../types";

let sheet: THREE.Texture | null = null;
const tiles = new Map<number, THREE.Texture>();

function base(): THREE.Texture {
  if (!sheet) {
    sheet = new THREE.TextureLoader().load(sheetUrl);
    sheet.magFilter = THREE.NearestFilter;
    sheet.minFilter = THREE.NearestFilter;
    sheet.generateMipmaps = false;
    sheet.colorSpace = THREE.SRGBColorSpace;
  }
  return sheet;
}

/** Une tuile de la planche, comme texture à part entière. */
export function tile(index: number): THREE.Texture {
  let t = tiles.get(index);
  if (!t) {
    t = base().clone();
    // Un quart de pixel de marge : sinon les tuiles voisines bavent sur les bords.
    const inset = 0.25 / TILE;
    t.repeat.set((1 - 2 * inset) / COLS, (1 - 2 * inset) / ROWS);
    // L'origine des UV est en bas à gauche, celle de la planche en haut à gauche.
    t.offset.set(
      (index % COLS + inset) / COLS,
      1 - (Math.floor(index / COLS) + 1 - inset) / ROWS,
    );
    t.needsUpdate = true;
    tiles.set(index, t);
  }
  return t;
}

const faces = new Map<string, THREE.CanvasTexture>();

/** Portrait DiceBear dessiné dans un disque, pour le médaillon des figurines. */
export function face(
  look: Appearance | null,
  seed: string,
  gender?: Gender | null,
): THREE.CanvasTexture {
  const url = portrait(look, seed, gender);
  let t = faces.get(url);
  if (t) return t;
  const size = 256;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = size;
  t = new THREE.CanvasTexture(canvas);
  t.colorSpace = THREE.SRGBColorSpace;
  const img = new Image(size, size);
  img.onload = () => {
    const ctx = canvas.getContext("2d")!;
    ctx.beginPath();
    ctx.arc(size / 2, size / 2, size / 2 - 6, 0, Math.PI * 2);
    ctx.fillStyle = "#3f7fbf";
    ctx.fill();
    ctx.save();
    ctx.clip();
    ctx.drawImage(img, 0, 0, size, size);
    ctx.restore();
    ctx.lineWidth = 10;
    ctx.strokeStyle = "#1b1410";
    ctx.stroke();
    t!.needsUpdate = true;
  };
  img.src = url;
  faces.set(url, t);
  return t;
}

const labels = new Map<string, THREE.CanvasTexture>();

/** Pastille numérotée (« 2 » pour Gobelin 2), comme sur la grille 2D. */
export function badge(text: string): THREE.CanvasTexture {
  let t = labels.get(text);
  if (!t) {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 64;
    const ctx = canvas.getContext("2d")!;
    ctx.beginPath();
    ctx.arc(32, 32, 28, 0, Math.PI * 2);
    ctx.fillStyle = "#1b1410";
    ctx.fill();
    ctx.lineWidth = 4;
    ctx.strokeStyle = "#f2c14e";
    ctx.stroke();
    ctx.fillStyle = "#fff";
    ctx.font = "bold 36px system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(text, 32, 34);
    t = new THREE.CanvasTexture(canvas);
    t.colorSpace = THREE.SRGBColorSpace;
    labels.set(text, t);
  }
  return t;
}

/** Chiffre flottant (« −5 » en rouge, « +3 » en vert) au-dessus d'un pion. */
export function floating(text: string, color: string): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = 128;
  canvas.height = 64;
  const ctx = canvas.getContext("2d")!;
  ctx.font = "bold 48px system-ui, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.lineWidth = 8;
  ctx.strokeStyle = "#1b1410";
  ctx.strokeText(text, 64, 34);
  ctx.fillStyle = color;
  ctx.fillText(text, 64, 34);
  const t = new THREE.CanvasTexture(canvas);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}
