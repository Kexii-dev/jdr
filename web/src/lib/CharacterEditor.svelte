<script lang="ts">
  import Avatar from "./Avatar.svelte";
  import { BACKGROUNDS, HAIR_COLORS, LIMITS, SKINS, fitLook, randomLook } from "./avatar";
  import { suggestName } from "./names";
  import type { Appearance, Gender } from "./types";

  interface Props {
    name: string;
    gender: Gender | null | undefined;
    look: Appearance | null;
    seed: string;
    system?: string;
    /** Vrai juste après avoir pris le personnage. */
    fresh?: boolean;
    error?: string;
    title?: string;
    cancelLabel?: string;
    saveLabel?: string;
    onSave: (name: string, gender: Gender, look: Appearance) => void;
    onCancel: () => void;
  }
  let props: Props = $props();
  const { seed, system, fresh = false, onSave, onCancel } = $derived(props);

  // Valeurs de départ du formulaire : la suite appartient au joueur.
  // svelte-ignore state_referenced_locally
  const start = { name: props.name, look: props.look ?? randomLook(props.seed, props.gender) };
  // svelte-ignore state_referenced_locally
  let gender = $state<Gender | null>(props.gender ?? null);
  let name = $state(start.name);
  let look = $state<Appearance>({ ...start.look });
  // Tant que le nom vient de nous (d'origine ou proposé), il suit le genre choisi.
  // svelte-ignore state_referenced_locally
  let ownName = $state(!props.fresh);

  const genders: { value: Gender; label: string }[] = [
    { value: "f", label: "♀ Femme" },
    { value: "m", label: "♂ Homme" },
  ];
  function pickGender(g: Gender) {
    if (g === gender) return;
    gender = g;
    look = fitLook($state.snapshot(look), g);
    if (!ownName) name = g === props.gender ? start.name : suggestName(system, g, name);
  }
  function drawName() {
    name = suggestName(system, gender ?? "f", name);
    ownName = false;
  }
  function submit(e: SubmitEvent) {
    e.preventDefault();
    if (gender && name.trim()) onSave(name.trim(), gender, $state.snapshot(look));
  }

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

<form class="editor" onsubmit={submit}>
  <h2>{props.title ?? "Personnalise ton personnage"}</h2>
  <div class="genders" role="group" aria-label="Genre">
    {#each genders as g (g.value)}
      <button
        type="button"
        class={["ghost", { on: gender === g.value }]}
        aria-pressed={gender === g.value}
        onclick={() => pickGender(g.value)}
      >{g.label}</button>
    {/each}
  </div>
  <label class="name">
    <span>Nom</span>
    <input bind:value={name} oninput={() => (ownName = true)} maxlength="30" required autocomplete="off" />
    <button type="button" class="ghost" aria-label="Proposer un nom" onclick={drawName}>🎲</button>
  </label>
  {#if props.error}<p class="error">{props.error}</p>{/if}
  <div class="preview">
    <Avatar {look} {seed} size={140} />
    <button type="button" class="ghost" onclick={() => (look = randomLook(undefined, gender))}>🎲 Visage au hasard</button>
  </div>
  {#each parts as p (p.key)}
    <div class="row">
      <span>{p.label}</span>
      <button type="button" class="ghost" aria-label={`${p.label} précédent`} onclick={() => step(p, -1)}>◀</button>
      <span class="val">{look[p.key] || "aucune"}</span>
      <button type="button" class="ghost" aria-label={`${p.label} suivant`} onclick={() => step(p, 1)}>▶</button>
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
          type="button"
          class={["swatch", { on: look[pal.key] === c }]}
          style={`background:#${c}`}
          aria-label={`${pal.label} #${c}`}
          onclick={() => (look[pal.key] = c)}
        ></button>
      {/each}
    </div>
  {/each}
  <div class="buttons">
    <button type="button" class="ghost" onclick={onCancel}>{props.cancelLabel ?? (fresh ? "Garder tel quel" : "Annuler")}</button>
    <button disabled={!gender || !name.trim()}>{props.saveLabel ?? (fresh ? "C'est parti !" : "Enregistrer")}</button>
  </div>
  <p class="credit">Portraits : « Lorelei » de Lisa Wischofsky (CC0), via DiceBear.</p>
</form>

<style>
  .editor { display: flex; flex-direction: column; gap: 0.5rem; }
  h2 { margin: 0; }
  .genders { display: flex; gap: 0.5rem; }
  .genders button { flex: 1; padding: 0.7em; border: 2px solid transparent; }
  .genders .on { border-color: var(--accent); }
  .name { display: flex; align-items: center; gap: 0.5rem; }
  .name input { flex: 1; min-width: 0; margin: 0; }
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
  .buttons { display: flex; gap: 0.5rem; justify-content: flex-end; position: sticky; bottom: -0.8rem; background: var(--panel); padding: 0.5rem 0; }
  .buttons button { white-space: nowrap; }
  .credit { font-size: 0.75rem; color: var(--muted); text-align: center; }
</style>
