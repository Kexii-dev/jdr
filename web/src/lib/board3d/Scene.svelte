<script lang="ts">
  import { T, useTask, useThrelte } from "@threlte/core";
  import { untrack } from "svelte";
  import * as THREE from "three";
  import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
  import type { EncounterView, Token } from "../types";
  import { type Cue, diff } from "./cues";
  import { buildMap, dispose } from "./layout";
  import Token3D from "./Token3D.svelte";

  let {
    encounter,
    grim = false,
    top = false,
  }: { encounter: EncounterView; grim?: boolean; top?: boolean } = $props();
  const { scene, dom, invalidate, renderer } = useThrelte();

  // La partie fixe ne se reconstruit que si la carte elle-même change.
  let mapKey = $derived(
    JSON.stringify([encounter.width, encounter.height, encounter.walls, encounter.decor ?? []]),
  );
  let board = $state<THREE.Group | null>(null);
  $effect(() => {
    void mapKey;
    let gone = false;
    let built: THREE.Group | null = null;
    untrack(() => buildMap(encounter)).then((g) => {
      if (gone) return dispose(g);
      built = board = g;
      invalidate();
    });
    return () => {
      gone = true;
      if (built) dispose(built);
    };
  });

  // Brouillard : les bords de la carte se perdent dans le noir.
  $effect(() => {
    scene.background = null;
    scene.fog = new THREE.Fog(grim ? 0x120806 : 0x1b1410, span * 1.1, span * 2.6);
  });

  // Torches murales : une lumière qui vacille chacune.
  let torches = $derived((board?.userData.torches ?? []) as [number, number, number][]);
  let flames: (THREE.PointLight | undefined)[] = $state([]);
  let t = 0;
  useTask((delta) => {
    t += delta;
    flames.forEach((l, i) => {
      if (l) l.intensity = (grim ? 2.2 : 1.8) * (0.85 + 0.15 * Math.sin(t * 9 + i * 1.7) * Math.sin(t * 5.3 + i));
    });
  });

  // Qualité : si la machine peine (moins de 30 images/s sur 3 s), on coupe les
  // ombres et on dessine en résolution normale.
  let low = $state(false);
  let frames = 0;
  let measured = 0;
  useTask((delta) => {
    if (low || measured > 3) return;
    measured += delta;
    frames += 1;
    if (measured > 3 && frames / measured < 30) {
      low = true;
      renderer.setPixelRatio(1);
    }
  });

  let cx = $derived(encounter.width / 2);
  let cz = $derived(encounter.height / 2);
  let span = $derived(Math.max(encounter.width, encounter.height * 1.6));
  let alive = $derived(encounter.tokens.filter((t) => !t.dead));
  let controls: OrbitControls | undefined;
  $effect(() => {
    if (controls) controls.maxDistance = span * 2.2;
  });
  // Caméra : suit le combattant actif en douceur ; vue plongeante ou du dessus.
  const focus = new THREE.Vector3();
  let following = false;
  $effect(() => {
    const a = encounter.tokens.find((x) => x.id === encounter.active);
    focus.set(a ? a.x + 0.5 : cx, 0, a ? a.y + 0.5 : cz);
    // Sur une grande carte seulement, et à moitié chemin du centre : la carte reste en vue.
    const pull = span > 16 ? 0.5 : 0;
    focus.x = cx + (focus.x - cx) * pull;
    focus.z = cz + (focus.z - cz) * pull;
    following = true;
  });
  let reangle = false;
  let primed = false;
  $effect(() => {
    void top;
    if (primed) reangle = following = true;
    primed = true;
  });
  useTask((delta) => {
    if (!controls) return;
    if (following) {
      const k = 1 - Math.exp(-delta * 2.5);
      const cam = controls.object.position;
      const shift = focus.clone().sub(controls.target).multiplyScalar(k);
      controls.target.add(shift);
      cam.add(shift);
      // Vue du dessus : la caméra monte à la verticale de la cible.
      const t0 = controls.target;
      const want = top
        ? new THREE.Vector3(t0.x, span * 1.1, t0.z + 0.01)
        : reangle
          ? new THREE.Vector3(t0.x, span * 0.7, t0.z + span * 0.85)
          : null;
      if (want) cam.lerp(want, k);
      if (shift.length() < 0.002 && (!want || cam.distanceTo(want) < 0.01)) following = reangle = false;
    }
    controls.update();
  });

  /** Case de l'adversaire vivant le plus proche : la figurine se tourne vers lui. */
  function nearestFoe(t: Token): [number, number] | null {
    let best: [number, number] | null = null;
    let d = Infinity;
    for (const o of alive) {
      if (o.team === t.team || o.down) continue;
      const k = (o.x - t.x) ** 2 + (o.y - t.y) ** 2;
      if (k < d) [d, best] = [k, [o.x, o.y]];
    }
    return best;
  }

  // Indices d'animation : comparaison avec la vue précédente.
  let previous: EncounterView | null = null;
  let cues = $state(new Map<string, Cue[]>());
  let serial = $state(0);
  $effect(() => {
    const now = encounter;
    untrack(() => {
      cues = diff(previous, now);
      serial += 1;
      previous = now;
    });
  });

  let active = $derived(encounter.tokens.find((t) => t.id === encounter.active) ?? null);
</script>

<T.PerspectiveCamera
  makeDefault
  fov={40}
  position={[cx, span * 0.7, cz + span * 0.85]}
  oncreate={(cam) => {
    // Caméra plongeante : on tourne et zoome à la souris, sans passer sous la table.
    controls = new OrbitControls(cam, dom);
    controls.enableDamping = true;
    controls.maxPolarAngle = Math.PI / 2.3;
    controls.minDistance = 4;
    controls.target.set(cx, 0, cz);
    controls.addEventListener("change", invalidate);
    // La main reprend la caméra : on arrête de la guider.
    controls.addEventListener("start", () => (following = false));
    return () => controls?.dispose();
  }}
/>

<T.HemisphereLight args={[grim ? "#6b5a5a" : "#cfd8ff", grim ? "#1a0d0b" : "#3b2a1e", grim ? 0.75 : 0.9]} />
<T.DirectionalLight
  position={[cx - span * 0.4, span, cz + span * 0.3]}
  intensity={grim ? 1.0 : 1.4}
  color={grim ? "#ffb59a" : "#fff1dd"}
  castShadow={!low}
  shadow.mapSize={[2048, 2048]}
  shadow.camera.left={-span}
  shadow.camera.right={span}
  shadow.camera.top={span}
  shadow.camera.bottom={-span}
  shadow.bias={-0.0005}
  shadow.normalBias={0.03}
  oncreate={(light) => {
    light.target.position.set(cx, 0, cz);
    light.target.updateMatrixWorld();
  }}
/>
{#if active}
  <!-- Torche au-dessus du combattant actif -->
  <T.PointLight
    position={[active.x + 0.5, 1.6, active.y + 0.5]}
    intensity={grim ? 5 : 3}
    distance={6}
    color={grim ? "#ff6a3d" : "#ffc977"}
  />
{/if}

{#if board}<T is={board} />{/if}

{#each torches as [x, y, z], i (i)}
  <T.PointLight
    position={[x, y, z]}
    distance={5}
    decay={1.5}
    color={grim ? "#ff5a2a" : "#ffb347"}
    bind:ref={flames[i]}
  />
{/each}

{#each encounter.tokens as t (t.id)}
  <Token3D
    token={t}
    active={t.id === encounter.active}
    facing={nearestFoe(t)}
    cues={cues.get(t.id) ?? []}
    {serial}
  />
{/each}
