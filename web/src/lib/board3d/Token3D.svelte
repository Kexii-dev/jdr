<script lang="ts">
  // Une figurine : socle aux couleurs de l'équipe, personnage KayKit animé
  // quand il en existe un (sinon silhouette de carton tournée vers la
  // caméra), médaillon du portrait pour les héros, barre de PV, anneau doré
  // pour le combattant actif.
  import { T, useTask, useThrelte } from "@threlte/core";
  import { untrack } from "svelte";
  import * as THREE from "three";
  import { clone } from "three/examples/jsm/utils/SkeletonUtils.js";
  import { sprite } from "../tiles/catalog";
  import type { Token } from "../types";
  import { type Cue, SPEED } from "./cues";
  import { figureFile, loadFigure } from "./models";
  import { badge, face, floating, tile } from "./textures";

  let {
    token,
    active = false,
    facing = null,
    cues = [],
    serial = 0,
  }: {
    token: Token;
    active?: boolean;
    facing?: [number, number] | null;
    /** Ce qui vient d'arriver à ce pion (voir cues.ts), renouvelé à chaque vue. */
    cues?: Cue[];
    serial?: number;
  } = $props();

  const { camera, invalidate } = useThrelte();
  const party = $derived(token.team === "party");
  const number = $derived(party ? null : (token.name.match(/\d+$/)?.[0] ?? null));
  const ratio = $derived(Math.max(0, token.hp / token.hp_max));
  const file = $derived(figureFile(token));
  // Grandes machines et véhicules : centrés sur leurs cases, agrandis d'autant.
  const half = $derived([(token.w ?? 1) / 2, (token.h ?? 1) / 2] as const);
  const big = $derived(Math.min(token.w ?? 1, token.h ?? 1));

  const root = new THREE.Group();
  const card = new THREE.Group();
  const bar = new THREE.Group();
  const target = new THREE.Vector3();
  let first = true;
  let ring: THREE.Mesh | undefined = $state();
  let clock = 0;
  /** Horloge visible du gabarit, avancée seulement quand un chiffre flotte. */
  let now = $state(0);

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

  /** Joue une animation ; une animation unique revient ensuite au repos (ou reste couchée). */
  function play(name: string, once = false) {
    if (!mixer) return;
    const clip = clips.find((c) => c.name === name);
    if (!clip) return;
    const next = mixer.clipAction(clip);
    if (next === current && !once) return;
    next.reset();
    next.setLoop(once ? THREE.LoopOnce : THREE.LoopRepeat, once ? 1 : Infinity);
    next.clampWhenFinished = once;
    next.play();
    if (current && current !== next) next.crossFadeFrom(current, 0.2, false);
    current = next;
  }
  const rest = () => (fallen ? "Death_A_Pose" : walking ? "Walking_A" : "Idle");
  let walking = false;
  let fallen = untrack(() => token.down || token.dead);
  let gone = $state(untrack(() => token.dead));

  $effect(() => {
    if (!model) return;
    mixer!.addEventListener("finished", () => play(rest()));
    play(rest());
  });

  // Trajet en cours (cases) et actions à venir (en secondes).
  let waypoints: [number, number][] = [];
  let timeline: { at: number; run: () => void }[] = [];
  let elapsed = 0;
  let pops = $state<{ id: number; tex: THREE.Texture; born: number }[]>([]);
  let popId = 0;
  const lookAt = (x: number, y: number) => {
    if (model) model.rotation.y = Math.atan2(x + 0.5 - root.position.x, y + 0.5 - root.position.z);
  };
  let aim: [number, number] | null = null;
  let wobble = 0;

  $effect(() => {
    void serial;
    const list = cues;
    untrack(() => {
      if (first) return;
      elapsed = 0;
      timeline = [];
      for (const c of list) {
        if (c.kind === "move") waypoints = c.path.slice(1);
        else if (c.kind === "strike")
          timeline.push({
            at: c.delay,
            run: () => {
              aim = c.at;
              play("1H_Melee_Attack_Chop", true);
              wobble = 0.25;
            },
          });
        else if (c.kind === "hit")
          timeline.push({
            at: c.delay,
            run: () => {
              if (!fallen) play("Hit_A", true);
              wobble = 0.35;
              pops = [...pops, { id: ++popId, tex: floating(`−${c.amount}`, "#ff6b57"), born: clock }];
            },
          });
        else if (c.kind === "heal")
          timeline.push({
            at: c.delay,
            run: () => (pops = [...pops, { id: ++popId, tex: floating(`+${c.amount}`, "#7bd389"), born: clock }]),
          });
        else if (c.kind === "fall")
          timeline.push({
            at: c.delay,
            run: () => {
              fallen = true;
              play("Death_A", true);
            },
          });
      }
      // Debout de nouveau (soigné, relevé) : retour au repos.
      if (!token.down && !token.dead && fallen && !list.some((c) => c.kind === "fall")) {
        fallen = false;
        play(rest());
      }
      // Mort : la figurine s'efface après sa chute.
      if (token.dead) timeline.push({ at: (list.find((c) => c.kind === "fall")?.delay ?? 0) + 2.5, run: () => (gone = true) });
    });
  });

  $effect(() => {
    target.set(token.x + half[0], 0, token.y + half[1]);
    root.scale.setScalar(big);
    if (first) {
      root.position.copy(target);
      first = false;
    }
    invalidate();
  });

  useTask((delta) => {
    // Marche case par case le long du trajet, puis glisse sur la case finale.
    if (waypoints.length) {
      const [wx, wy] = waypoints[0];
      const step = new THREE.Vector3(wx + half[0], 0, wy + half[1]).sub(root.position);
      const d = step.length();
      if (!walking) {
        walking = true;
        play(rest());
      }
      if (model && d > 0.01) model.rotation.y = Math.atan2(step.x, step.z);
      if (d <= SPEED * delta) {
        root.position.add(step);
        waypoints.shift();
      } else root.position.addScaledVector(step, (SPEED * delta) / d);
    } else {
      if (walking) {
        walking = false;
        play(rest());
      }
      root.position.lerp(target, 1 - Math.exp(-delta * 8));
    }

    elapsed += delta;
    for (const step of timeline.filter((s) => s.at <= elapsed)) step.run();
    timeline = timeline.filter((s) => s.at > elapsed);

    // Carton face à l'écran, même vu du dessus.
    card.quaternion.copy(camera.current.quaternion);
    // Carton : un petit sursaut quand il frappe ou encaisse.
    wobble = Math.max(0, wobble - delta);
    card.position.y = 0.55 + Math.sin(wobble * 25) * wobble * 0.3;
    bar.quaternion.copy(camera.current.quaternion);
    if (model && !walking && !fallen) {
      // Tourné vers sa cible, sinon vers l'adversaire le plus proche, en douceur.
      const to = aim ?? facing;
      if (to) {
        const want = Math.atan2(to[0] + 0.5 - root.position.x, to[1] + 0.5 - root.position.z);
        const diff = Math.atan2(Math.sin(want - model.rotation.y), Math.cos(want - model.rotation.y));
        model.rotation.y += diff * (1 - Math.exp(-delta * 8));
      }
    }
    if (aim && elapsed > 1.5) aim = null;
    mixer?.update(delta);
    clock += delta;
    ring?.scale.setScalar(1 + 0.05 * Math.sin(clock * 4));
    if (pops.length) now = clock;
    if (pops.some((p) => clock - p.born > 1.4)) pops = pops.filter((p) => clock - p.born <= 1.4);
  });
</script>

{#if !gone}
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
      <T.Group rotation.x={token.down ? -Math.PI / 2 + 0.05 : 0} position.y={token.down ? -0.4 : 0}>
        <T.Mesh castShadow>
          <T.PlaneGeometry args={[0.92, 0.92]} />
          <T.MeshStandardMaterial
            map={party ? face(token.appearance, token.id, token.gender) : tile(sprite(token))}
            transparent
            alphaTest={0.5}
            side={THREE.DoubleSide}
            color={token.down ? "#777" : "#fff"}
            emissive="#ffffff"
            emissiveMap={party ? face(token.appearance, token.id, token.gender) : tile(sprite(token))}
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
        <T.MeshBasicMaterial map={face(token.appearance, token.id, token.gender)} transparent alphaTest={0.5} />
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
  {#each pops as p (p.id)}
    <T.Sprite position.y={1.55 + (now - p.born) * 0.5} scale={[0.7, 0.35, 1]}>
      <T.SpriteMaterial map={p.tex} transparent depthTest={false} />
    </T.Sprite>
  {/each}
</T>
{/if}
