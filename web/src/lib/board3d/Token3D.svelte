<script lang="ts">
  // Une figurine : socle aux couleurs de l'équipe, silhouette debout tournée
  // vers la caméra (portrait pour les héros, sprite pour les monstres),
  // barre de PV, anneau doré pour le combattant actif.
  import { T, useTask, useThrelte } from "@threlte/core";
  import * as THREE from "three";
  import { sprite } from "../tiles/catalog";
  import type { Token } from "../types";
  import { badge, face, tile } from "./textures";

  let { token, active = false }: { token: Token; active?: boolean } = $props();

  const { camera, invalidate } = useThrelte();
  const party = $derived(token.team === "party");
  const map = $derived(party ? face(token.appearance, token.id) : tile(sprite(token)));
  const number = $derived(token.team === "party" ? null : (token.name.match(/\d+$/)?.[0] ?? null));
  const ratio = $derived(Math.max(0, token.hp / token.hp_max));

  const root = new THREE.Group();
  const figure = new THREE.Group();
  const bar = new THREE.Group();
  const target = new THREE.Vector3();
  let first = true;
  let ring: THREE.Mesh | undefined = $state();
  let clock = 0;

  $effect(() => {
    target.set(token.x + 0.5, 0, token.y + 0.5);
    if (first) {
      root.position.copy(target);
      first = false;
    }
    invalidate();
  });

  // Glisse vers sa case, et garde la silhouette face à la caméra (rotation verticale seule).
  useTask((delta) => {
    root.position.lerp(target, 1 - Math.exp(-delta * 8));
    const cam = camera.current.position;
    figure.rotation.y = Math.atan2(cam.x - root.position.x, cam.z - root.position.z);
    bar.quaternion.copy(camera.current.quaternion);
    clock += delta;
    ring?.scale.setScalar(1 + 0.05 * Math.sin(clock * 4));
  });
</script>

<T is={root}>
  <!-- Socle -->
  <T.Mesh position.y={0.04} castShadow receiveShadow>
    <T.CylinderGeometry args={[0.38, 0.42, 0.08, 32]} />
    <T.MeshStandardMaterial color={token.down ? "#555" : party ? "#3f7fbf" : "#7a2a1e"} roughness={0.6} />
  </T.Mesh>
  {#if active}
    <T.Mesh rotation.x={-Math.PI / 2} position.y={0.09} bind:ref={ring}>
      <T.TorusGeometry args={[0.44, 0.035, 8, 48]} />
      <T.MeshStandardMaterial color="#f2c14e" emissive="#f2c14e" emissiveIntensity={0.8} />
    </T.Mesh>
  {/if}

  <!-- Silhouette : couchée quand le combattant est à terre -->
  <T is={figure}>
    <T.Group rotation.x={token.down ? -Math.PI / 2 + 0.05 : 0} position.y={token.down ? 0.1 : 0.08}>
      <T.Mesh position.y={0.47} castShadow>
        <T.PlaneGeometry args={[0.92, 0.92]} />
        <T.MeshStandardMaterial
          {map}
          transparent
          alphaTest={0.5}
          side={THREE.DoubleSide}
          color={token.down ? "#777" : "#fff"}
          emissive="#ffffff"
          emissiveMap={map}
          emissiveIntensity={token.down ? 0.1 : 0.45}
        />
      </T.Mesh>
    </T.Group>
  </T>
  {#if !token.down}
    <!-- Barre de PV, toujours face à l'écran -->
    <T is={bar} position.y={1.1}>
      <T.Mesh>
        <T.PlaneGeometry args={[0.7, 0.09]} />
        <T.MeshBasicMaterial color="#1b1410" />
      </T.Mesh>
      <T.Mesh position={[-0.34 + (0.68 * ratio) / 2, 0, 0.001]}>
        <T.PlaneGeometry args={[0.68 * Math.max(ratio, 0.001), 0.055]} />
        <T.MeshBasicMaterial color={ratio > 0.5 ? "#7bd389" : ratio > 0.25 ? "#f2c14e" : "#d9583f"} />
      </T.Mesh>
      {#if number}
        <T.Mesh position={[0.47, 0, 0]}>
          <T.PlaneGeometry args={[0.24, 0.24]} />
          <T.MeshBasicMaterial map={badge(number)} transparent />
        </T.Mesh>
      {/if}
    </T>
  {/if}
</T>
