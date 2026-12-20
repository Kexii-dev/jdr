<script lang="ts">
  import Avatar from "./Avatar.svelte";
  import { BACKGROUNDS, HAIR_COLORS, LIMITS, SKINS, randomLook } from "./avatar";
  import type { Appearance } from "./types";

  interface Props {
    initial: Appearance;
    seed: string;
    onSave: (look: Appearance) => void;
    onCancel: () => void;
  }
  let { initial, seed, onSave, onCancel }: Props = $props();
  // svelte-ignore state_referenced_locally
  let look = $state<Appearance>({ ...initial });

  type Part = keyof typeof LIMITS;
  const parts: { key: Part; label: string; none?: boolean }[] = [
    { key: "hair", label: "Coiffure" },
    { key: "eyes", label: "Yeux" },
    { key: "eyebrows", label: "Sourcils" },
    { key: "mouth", label: "Bouche" },
    { key: "nose", label: "Nez" },
    { key: "head", label: "Visage" },
    { key: "beard", label: "Barbe", none: true },
    { key: "glasses", label: "Lunettes", none: true },
    { key: "earrings", label: "Boucles d'oreilles", none: true },
  ];

  function step(p: (typeof parts)[number], d: number) {
    const min = p.none ? 0 : 1;
    const span = LIMITS[p.key] - min + 1;
    look[p.key] = ((look[p.key] - min + d + span) % span) + min;
  }
  const palettes: { key: "skin" | "hair_color" | "background"; label: string; colors: string[] }[] = [
    { key: "skin", label: "Peau", colors: SKINS },
    { key: "hair_color", label: "Cheveux", colors: HAIR_COLORS },
    { key: "background", label: "Fond", colors: BACKGROUNDS },
  ];
</script>

<div class="editor">
  <div class="preview">
    <Avatar look={look} {seed} size={140} />
    <button class="ghost" onclick={() => (look = randomLook())}>🎲 Au hasard</button>
  </div>
  {#each parts as p (p.key)}
    <div class="row">
      <span>{p.label}</span>
      <button class="ghost" aria-label={`${p.label} précédent`} onclick={() => step(p, -1)}>◀</button>
      <span class="val">{look[p.key] || "aucune"}</span>
      <button class="ghost" aria-label={`${p.label} suivant`} onclick={() => step(p, 1)}>▶</button>
    </div>
  {/each}
  <div class="row">
    <label><input type="checkbox" bind:checked={look.freckles} /> Taches de rousseur</label>
    <label><input type="checkbox" bind:checked={look.flowers} /> Fleurs</label>
  </div>
  {#each palettes as pal (pal.key)}
    <div class="row colors">
      <span>{pal.label}</span>
      {#each pal.colors as c (c)}
        <button
          class={["swatch", { on: look[pal.key] === c }]}
          style={`background:#${c}`}
          aria-label={`${pal.label} #${c}`}
          onclick={() => (look[pal.key] = c)}
        ></button>
      {/each}
    </div>
  {/each}
  <div class="buttons">
    <button class="ghost" onclick={onCancel}>Annuler</button>
    <button onclick={() => onSave($state.snapshot(look))}>Enregistrer</button>
  </div>
  <p class="credit">Portraits : « Lorelei » de Lisa Wischofsky (CC0), via DiceBear.</p>
</div>

<style>
  .editor { display: flex; flex-direction: column; gap: 0.5rem; }
  .preview { display: flex; flex-direction: column; align-items: center; gap: 0.5rem; position: sticky; top: -0.8rem; z-index: 1; background: var(--panel); padding: 0.5rem 0; }
  .row { display: flex; align-items: center; gap: 0.5rem; }
  .row > span:first-child { flex: 1; }
  .row label { flex: 1; display: flex; gap: 0.4rem; align-items: center; }
  .row label input { width: auto; margin: 0; }
  .val { min-width: 4.5em; text-align: center; color: var(--muted); }
  .ghost { background: var(--panel); color: var(--text); padding: 0.5em 0.8em; }
  .colors { flex-wrap: wrap; gap: 0.35rem; }
  .colors > span:first-child { flex-basis: 100%; }
  .swatch { width: 1.9rem; height: 1.9rem; padding: 0; border-radius: 50%; border: 2px solid #0006; }
  .swatch.on { outline: 3px solid white; }
  .buttons { display: flex; gap: 0.5rem; justify-content: flex-end; margin-top: 0.5rem; }
  .credit { font-size: 0.75rem; color: var(--muted); text-align: center; }
</style>
