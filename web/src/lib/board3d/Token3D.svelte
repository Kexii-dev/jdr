<script lang="ts">
  // Une figurine : socle aux couleurs de l'équipe, personnage KayKit animé
  // quand il en existe un (sinon silhouette de carton tournée vers la
  // caméra), médaillon du portrait pour les héros, barre de PV, anneau doré
  // pour le combattant actif.
  import { T, useTask, useThrelte } from "@threlte/core";
  import * as THREE from "three";
  import { clone } from "three/examples/jsm/utils/SkeletonUtils.js";
  import { sprite } from "../tiles/catalog";
  import type { Token } from "../types";
  import { figureFile, loadFigure } from "./models";
  import { badge, face, tile } from "./textures";

  let {
    token,
    active = false,
    facing = null,
  }: { token: Token; active?: boolean; facing?: [number, number] | null } = $props();

  const { camera, invalidate } = useThrelte();
  const party = $derived(token.team === "party");
  const number = $derived(party ? null : (token.name.match(/\d+$/)?.[0] ?? null));
  const ratio = $derived(Math.max(0, token.hp / token.hp_max));
  const file = $derived(figureFile(token));

  const root = new THREE.Group();
  const card = new THREE.Group();
  const bar = new THREE.Group();
  const target = new THREE.Vector3();
  let first = true;
  let ring: THREE.Mesh | undefined = $state();
  let clock = 0;

  // Figurine 3D : une copie par pion (squelette compris), avec son mixeur.
  let model = $state<THREE.Object3D | null>(null);
  let mixer: THREE.AnimationMixer | null = null;
  let clips: THREE.AnimationClip[] = [];
  let current: THREE.AnimationAction | null = null;

  $effect(() => {
    const f = file;
    if (!f) return;
    let gone = false;
    loadFigure(f).then((fig) => {
      if (gone) return;
      const copy = clone(fig.scene);
      copy.scale.setScalar(0.95 / fig.height);
      mixer = new THREE.AnimationMixer(copy);
      clips = fig.clips;
      current = null;
      model = copy;
      invalidate();
    });
    return () => {
      gone = true;
      mixer?.stopAllAction();
      mixer = null;
      model = null;
    };
  });

  function play(name: string, once = false) {
    if (!mixer) return;
    const clip = clips.find((c) => c.name === name);
    if (!clip) return;
    const next = mixer.clipAction(clip);
    if (next === current) return;
    next.reset();
    if (once) {
      next.setLoop(THREE.LoopOnce, 1);
      next.clampWhenFinished = true;
    }
    next.play();
    if (current) next.crossFadeFrom(current, 0.25, false);
    current = next;
  }

  // À terre : la figurine reste couchée ; sinon elle respire.
  $effect(() => {
    void model;
    play(token.down ? "Death_A_Pose" : "Idle", token.down);
  });

  $effect(() => {
    target.set(token.x + 0.5, 0, token.y + 0.5);
    if (first) {
      root.position.copy(target);
      first = false;
    }
    invalidate();
  });

  useTask((delta) => {
    root.position.lerp(target, 1 - Math.exp(-delta * 8));
    const cam = camera.current.position;
    card.rotation.y = Math.atan2(cam.x - root.position.x, cam.z - root.position.z);
    bar.quaternion.copy(camera.current.quaternion);
    if (model && facing) {
      // Tourné vers l'adversaire le plus proche, en douceur.
      const want = Math.atan2(facing[0] + 0.5 - root.position.x, facing[1] + 0.5 - root.position.z);
      const diff = Math.atan2(Math.sin(want - model.rotation.y), Math.cos(want - model.rotation.y));
      model.rotation.y += diff * (1 - Math.exp(-delta * 6));
    }
    mixer?.update(delta);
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

  {#if model}
    <T is={model} position.y={0.08} />
  {:else if !file}
    <!-- Silhouette de carton, couchée quand le combattant est à terre -->
    <T is={card}>
      <T.Group rotation.x={token.down ? -Math.PI / 2 + 0.05 : 0} position.y={token.down ? 0.1 : 0.08}>
        <T.Mesh position.y={0.47} castShadow>
          <T.PlaneGeometry args={[0.92, 0.92]} />
          <T.MeshStandardMaterial
            map={party ? face(token.appearance, token.id) : tile(sprite(token))}
            transparent
            alphaTest={0.5}
            side={THREE.DoubleSide}
            color={token.down ? "#777" : "#fff"}
            emissive="#ffffff"
            emissiveMap={party ? face(token.appearance, token.id) : tile(sprite(token))}
            emissiveIntensity={token.down ? 0.1 : 0.45}
          />
        </T.Mesh>
      </T.Group>
    </T>
  {/if}

  <!-- Au-dessus de la tête, toujours face à l'écran : portrait, PV, numéro -->
  <T is={bar} position.y={token.down ? 0.55 : 1.2}>
    {#if party}
      <T.Mesh position.y={0.26}>
        <T.PlaneGeometry args={[0.42, 0.42]} />
        <T.MeshBasicMaterial map={face(token.appearance, token.id)} transparent alphaTest={0.5} />
      </T.Mesh>
    {/if}
    {#if !token.down}
      <T.Mesh>
        <T.PlaneGeometry args={[0.7, 0.09]} />
        <T.MeshBasicMaterial color="#1b1410" />
      </T.Mesh>
      <T.Mesh position={[-0.34 + (0.68 * ratio) / 2, 0, 0.001]}>
        <T.PlaneGeometry args={[0.68 * Math.max(ratio, 0.001), 0.055]} />
        <T.MeshBasicMaterial color={ratio > 0.5 ? "#7bd389" : ratio > 0.25 ? "#f2c14e" : "#d9583f"} />
      </T.Mesh>
    {/if}
    {#if number}
      <T.Mesh position={[0.47, 0, 0]}>
        <T.PlaneGeometry args={[0.24, 0.24]} />
        <T.MeshBasicMaterial map={badge(number)} transparent />
      </T.Mesh>
    {/if}
  </T>
</T>
