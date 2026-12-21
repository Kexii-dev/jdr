<script lang="ts">
  import { T, useTask, useThrelte } from "@threlte/core";
  import type * as THREE from "three";
  import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
  import type { EncounterView } from "../types";
  import { buildMap, dispose } from "./layout";
  import Token3D from "./Token3D.svelte";

  let { encounter, grim = false }: { encounter: EncounterView; grim?: boolean } = $props();
  const { scene, dom, invalidate } = useThrelte();

  // La partie fixe ne se reconstruit que si la carte elle-même change.
  let mapKey = $derived(
    JSON.stringify([encounter.width, encounter.height, encounter.walls, encounter.decor ?? []]),
  );
  let board = $state<THREE.Group | null>(null);
  $effect(() => {
    void mapKey;
    const g = buildMap(encounter);
    board = g;
    return () => dispose(g);
  });

  $effect(() => {
    scene.background = null;
  });

  let cx = $derived(encounter.width / 2);
  let cz = $derived(encounter.height / 2);
  let span = $derived(Math.max(encounter.width, encounter.height * 1.6));
  let alive = $derived(encounter.tokens.filter((t) => !t.dead));
  let controls: OrbitControls | undefined;
  $effect(() => {
    if (controls) controls.maxDistance = span * 2.2;
  });
  useTask(() => controls?.update());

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
    return () => controls?.dispose();
  }}
/>

<T.HemisphereLight args={[grim ? "#6b5a5a" : "#cfd8ff", grim ? "#1a0d0b" : "#3b2a1e", grim ? 0.5 : 0.8]} />
<T.DirectionalLight
  position={[cx - span * 0.4, span, cz + span * 0.3]}
  intensity={grim ? 0.7 : 1.3}
  color={grim ? "#ffb59a" : "#fff1dd"}
  castShadow
  shadow.mapSize={[2048, 2048]}
  shadow.camera.left={-span}
  shadow.camera.right={span}
  shadow.camera.top={span}
  shadow.camera.bottom={-span}
  shadow.bias={-0.0005}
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

{#each alive as t (t.id)}
  <Token3D token={t} active={t.id === encounter.active} />
{/each}
