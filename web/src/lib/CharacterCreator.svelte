<script lang="ts">
  // Création libre : le serveur décrit les choix du système de règles, ce composant
  // les présente étape par étape sans connaître les règles, puis renvoie le tout.
  import Avatar from "./Avatar.svelte";
  import CharacterEditor from "./CharacterEditor.svelte";
  import type { Appearance, CreationForm, CreationOption, Gender, HeroDraft } from "./types";

  interface Props {
    system: string;
    error?: string;
    busy?: boolean;
    onCreate: (hero: HeroDraft) => void;
    onCancel: () => void;
  }
  let { system, error = "", busy = false, onCreate, onCancel }: Props = $props();

  let form = $state<CreationForm | null>(null);
  let failed = $state(false);
  // Le système ne change pas pendant la vie du salon.
  // svelte-ignore state_referenced_locally
  fetch(`/api/systems/${system}/creation`)
    .then(async (r) => {
      if (!r.ok) throw new Error();
      form = await r.json();
    })
    .catch(() => (failed = true));

  let identity = $state<{ name: string; gender: Gender; look: Appearance } | null>(null);
  let choices = $state<Record<string, string>>({});
  let stats = $state<Record<string, number>>({});
  let bonus = $state<Record<string, number>>({});
  let skills = $state<Record<string, string[]>>({});
  let at = $state(0);
  let top = $state<HTMLElement>();
  const seed = Math.random().toString(36);

  const option = (key: string): CreationOption | undefined =>
    form?.steps.find((s) => s.key === key)?.options.find((o) => o.id === choices[key]);
  let chosen = $derived((form?.steps ?? []).flatMap((s) => option(s.key) ?? []));
  let name = (o: CreationOption) => o.labels[identity?.gender ?? "f"];

  let pages = $derived([
    { id: "identity", title: "Identité" },
    ...(form?.steps ?? []).map((s) => ({ id: s.key, title: s.title })),
    { id: "stats", title: "Valeurs" },
    ...(form?.steps.some((s) => s.options.some((o) => o.picks)) ? [{ id: "skills", title: "Compétences" }] : []),
    { id: "recap", title: "Résumé" },
  ]);
  let page = $derived(pages[at]);
  let step = $derived(form?.steps.find((s) => s.key === page.id) ?? null);

  function go(to: number) {
    at = to;
    requestAnimationFrame(() => top?.scrollIntoView({ block: "start" }));
  }

  // --- Choix et réglages conseillés ---------------------------------------------

  function pick(key: string, o: CreationOption) {
    if (choices[key] === o.id) return;
    choices[key] = o.id;
    if (Object.keys(o.suggested.stats).length) stats = { ...o.suggested.stats };
    // Un conseil remplit une étape à venir, sans écraser les étapes déjà passées.
    const index = form!.steps.findIndex((s) => s.key === key);
    for (const [k, v] of Object.entries(o.suggested.choices)) {
      if (form!.steps.findIndex((s) => s.key === k) > index) choices[k] = v;
    }
    adviseBonus();
    adviseSkills();
  }
  const advised = (key: string, id: string) =>
    chosen.some((o) => o.suggested.choices[key] === id);

  let bonuses = $derived(chosen.flatMap((o) => o.bonuses));
  function adviseBonus() {
    const all = (form?.steps ?? []).flatMap((s) => option(s.key)?.bonuses ?? []);
    const worth = (b: Record<string, number>) =>
      Object.entries(b).reduce((sum, [k, v]) => sum + v * (stats[k] ?? 0), 0);
    bonus = all.length ? all.reduce((a, b) => (worth(b) > worth(a) ? b : a)) : {};
  }
  function adviseSkills() {
    const known = new Set((form?.steps ?? []).flatMap((s) => option(s.key)?.grants ?? []));
    const next: Record<string, string[]> = {};
    for (const s of form?.steps ?? []) {
      const picks = option(s.key)?.picks;
      if (!picks) continue;
      next[s.key] = picks.options.filter((id) => !known.has(id)).slice(0, picks.count);
      next[s.key].forEach((id) => known.add(id));
    }
    skills = next;
  }

  // --- Caractéristiques -----------------------------------------------------------

  let costs = $derived(form?.stats.costs ?? {});
  let left = $derived(
    (form?.stats.budget ?? 0) - Object.values(stats).reduce((sum, v) => sum + (costs[v] ?? 0), 0),
  );
  function canStep(id: string, d: number): boolean {
    const now = stats[id];
    const next = costs[now + d];
    return next !== undefined && next - costs[now] <= left;
  }
  const label = (id: string) => form?.stats.rows.find((r) => r.id === id)?.label ?? id;
  const bonusText = (b: Record<string, number>) =>
    Object.entries(b)
      .map(([k, v]) => `${label(k)} +${v}`)
      .join(", ");
  const same = (a: Record<string, number>, b: Record<string, number>) => bonusText(a) === bonusText(b);
  const total = (id: string) => stats[id] + (bonus[id] ?? 0);

  // --- Compétences ------------------------------------------------------------------

  let granted = $derived(new Set(chosen.flatMap((o) => o.grants)));
  let groups = $derived(
    (form?.steps ?? []).flatMap((s) => {
      const picks = option(s.key)?.picks;
      return picks ? [{ key: s.key, ...picks }] : [];
    }),
  );
  const taken = (id: string, but: string) =>
    granted.has(id) || Object.entries(skills).some(([k, list]) => k !== but && list.includes(id));
  const has = (key: string, id: string) => skills[key]?.includes(id) ?? false;
  function toggleSkill(key: string, id: string, count: number) {
    const list = skills[key] ?? [];
    if (list.includes(id)) skills[key] = list.filter((s) => s !== id);
    else if (list.length < count) skills[key] = [...list, id];
  }
  let allSkills = $derived([...new Set([...granted, ...Object.values(skills).flat()])]);

  let ready = $derived(
    step
      ? !!choices[step.key]
      : page.id === "stats"
        ? left >= 0
        : page.id === "skills"
          ? groups.every((g) => skills[g.key]?.length === g.count)
          : true,
  );
  /** Étape la plus lointaine qu'on peut rouvrir depuis le fil du haut. */
  let reached = $derived.by(() => {
    if (!identity) return 0;
    const missing = (form?.steps ?? []).findIndex((s) => !choices[s.key]);
    return missing < 0 ? pages.length - 1 : 1 + missing;
  });

  function create() {
    if (!identity) return;
    onCreate({
      name: identity.name,
      gender: identity.gender,
      appearance: identity.look,
      choices: $state.snapshot(choices),
      stats: $state.snapshot(stats),
      bonus: $state.snapshot(bonus),
      skills: $state.snapshot(skills),
    });
  }
</script>

<div class="creator" bind:this={top}>
  {#if failed}
    <p class="error">Impossible de charger les choix de création.</p>
    <button class="ghost" onclick={onCancel}>Retour</button>
  {:else if form}
    <ol class="trail" aria-label="Étapes de la création">
      {#each pages as p, i (p.id)}
        <li>
          <button
            type="button"
            class={{ on: i === at }}
            disabled={i > reached}
            aria-current={i === at ? "step" : undefined}
            aria-label={p.title}
            onclick={() => go(i)}
          >{i + 1}</button>
        </li>
      {/each}
    </ol>

    {#if page.id === "identity"}
      <CharacterEditor
        name={identity?.name ?? ""}
        gender={identity?.gender ?? null}
        look={identity?.look ?? null}
        {seed}
        {system}
        fresh={!identity}
        title="Qui es-tu ?"
        cancelLabel="Annuler"
        saveLabel="Suivant"
        onSave={(name, gender, look) => {
          identity = { name, gender, look };
          go(1);
        }}
        {onCancel}
      />
    {:else}
      <h2>{page.title}</h2>
      {#if step}
        <p class="muted">{step.hint}</p>
        <div class="options" role="radiogroup" aria-label={step.title}>
          {#each step.options as o (o.id)}
            <button
              type="button"
              role="radio"
              aria-checked={choices[step.key] === o.id}
              class={["option", { on: choices[step.key] === o.id }]}
              onclick={() => pick(step.key, o)}
            >
              <span class="head">
                <strong>{name(o)}</strong>
                {#if advised(step.key, o.id)}<span class="tag">Conseillé</span>{/if}
              </span>
              <span class="muted small">
                {o.detail}{#if o.bonuses.length === 1}&nbsp;· {bonusText(o.bonuses[0])}{/if}
              </span>
              <span class="about">{o.help}</span>
            </button>
          {/each}
        </div>
      {:else if page.id === "stats"}
        <p class="muted">{form.stats.hint}</p>
        <p class="points">Points à répartir : <strong>{left}</strong></p>
        {#each form.stats.rows as r (r.id)}
          <div class="stat">
            <div class="what">
              <strong>{r.label}</strong>
              <span class="muted small">{r.help}</span>
            </div>
            <button
              type="button"
              class="ghost"
              aria-label={`Baisser ${r.label}`}
              disabled={!canStep(r.id, -form.stats.step)}
              onclick={() => (stats[r.id] -= form!.stats.step)}
            >−</button>
            <span class="val">
              {total(r.id)}
              {#if form.stats.notes[total(r.id)]}<small>{form.stats.notes[total(r.id)]}</small>{/if}
            </span>
            <button
              type="button"
              class="ghost"
              aria-label={`Monter ${r.label}`}
              disabled={!canStep(r.id, form.stats.step)}
              onclick={() => (stats[r.id] += form!.stats.step)}
            >+</button>
          </div>
        {/each}
        {#if bonuses.length > 1}
          <h3>Bonus d'historique</h3>
          <div class="pills" role="radiogroup" aria-label="Bonus d'historique">
            {#each bonuses as b (bonusText(b))}
              <button
                type="button"
                role="radio"
                aria-checked={same(b, bonus)}
                class={{ on: same(b, bonus) }}
                onclick={() => (bonus = b)}
              >{bonusText(b)}</button>
            {/each}
          </div>
          <p class="muted small">Déjà compté dans les valeurs ci-dessus.</p>
        {:else if bonuses.length === 1}
          <p class="muted small">Bonus d'origine compris : {bonusText(bonuses[0])}.</p>
        {/if}
      {:else if page.id === "skills"}
        {#if granted.size}
          <p class="muted">Déjà acquises : {[...granted].map((s) => form!.skills[s].label).join(", ")}.</p>
        {/if}
        {#each groups as g (g.key)}
          <h3>{g.title} <span class="muted">{skills[g.key]?.length ?? 0}/{g.count}</span></h3>
          {#each g.options.filter((id) => !taken(id, g.key)) as id (id)}
            <label class={["skill", { on: has(g.key, id) }]}>
              <input
                type="checkbox"
                checked={has(g.key, id)}
                disabled={!has(g.key, id) && (skills[g.key]?.length ?? 0) >= g.count}
                onchange={() => toggleSkill(g.key, id, g.count)}
              />
              <span><strong>{form.skills[id].label}</strong><br /><span class="muted small">{form.skills[id].help}</span></span>
            </label>
          {/each}
        {/each}
      {:else if identity}
        <div class="recap">
          <Avatar look={identity.look} {seed} gender={identity.gender} size={110} />
          <h3>{identity.name}</h3>
          <p>{chosen.map(name).join(" · ")}</p>
        </div>
        <dl>
          {#each form.stats.rows as r (r.id)}
            <div class="field">
              <span>{r.label}</span>
              <span>{total(r.id)}{#if form.stats.notes[total(r.id)]}&nbsp;({form.stats.notes[total(r.id)]}){/if}</span>
            </div>
          {/each}
          <div class="field"><span>Compétences</span><span class="list">{allSkills.map((s) => form!.skills[s].label).join(", ")}</span></div>
        </dl>
        <p class="muted small">Ton équipement de départ est fourni. Le nom et le portrait restent modifiables ensuite.</p>
      {/if}
      {#if error}<p class="error" role="alert">{error}</p>{/if}
      <div class="buttons">
        <button type="button" class="ghost" onclick={() => go(at - 1)}>Retour</button>
        {#if page.id === "recap"}
          <button type="button" disabled={busy} onclick={create}>Créer mon personnage</button>
        {:else}
          <button type="button" disabled={!ready} onclick={() => go(at + 1)}>Suivant</button>
        {/if}
      </div>
    {/if}
  {:else}
    <p class="muted">Chargement…</p>
  {/if}
</div>

<style>
  .creator { display: flex; flex-direction: column; gap: 0.6rem; scroll-margin-top: 1rem; }
  h2, h3, p { margin: 0; }
  h3 { margin-top: 0.6rem; }
  .small { font-size: 0.85rem; margin: 0; }
  .ghost { background: #2a231c; color: var(--text); }
  .trail { list-style: none; display: flex; gap: 0.3rem; margin: 0; padding: 0; }
  .trail li { flex: 1; }
  .trail button { width: 100%; padding: 0.45em 0; background: #2a231c; color: var(--text); font-size: 0.85rem; }
  .trail button.on { background: var(--accent); color: #1a1410; }
  .trail button:disabled { opacity: 0.4; }
  .options { display: flex; flex-direction: column; gap: 0.5rem; }
  .option { display: flex; flex-direction: column; gap: 0.2rem; text-align: left; font-weight: normal; background: #2a231c; color: var(--text); border: 2px solid transparent; padding: 0.7rem 0.8rem; }
  .option.on { border-color: var(--accent); }
  .head { display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; font-size: 1.1rem; }
  .tag { font-size: 0.75rem; color: var(--accent); border: 1px solid var(--accent); border-radius: 99px; padding: 0.1em 0.6em; }
  .about { font-size: 0.92rem; line-height: 1.35; }
  .what .small::first-letter { text-transform: uppercase; }
  .points { position: sticky; top: -0.8rem; background: var(--panel); padding: 0.5rem 0; z-index: 1; }
  .points strong { color: var(--accent); font-size: 1.2rem; }
  .stat { display: flex; align-items: center; gap: 0.5rem; }
  .what { flex: 1; min-width: 0; }
  .what .small { display: block; }
  .stat button { width: 2.6rem; height: 2.6rem; padding: 0; font-size: 1.3rem; }
  .stat button:disabled { opacity: 0.35; }
  .val { min-width: 2.6rem; text-align: center; font-size: 1.15rem; font-weight: bold; line-height: 1.1; }
  .val small { display: block; color: var(--muted); font-weight: normal; }
  .pills { display: flex; flex-wrap: wrap; gap: 0.4rem; }
  .pills button { background: #2a231c; color: var(--text); font-weight: normal; font-size: 0.9rem; border: 2px solid transparent; padding: 0.5em 0.7em; }
  .pills .on { border-color: var(--accent); }
  .skill { display: flex; gap: 0.7rem; align-items: flex-start; background: #2a231c; border: 2px solid transparent; border-radius: 8px; padding: 0.6rem 0.7rem; }
  .skill.on { border-color: var(--accent); }
  .skill input { width: 1.2rem; height: 1.2rem; margin: 0.15rem 0 0; flex: none; accent-color: var(--accent); }
  .recap { text-align: center; }
  .field { display: flex; justify-content: space-between; gap: 1rem; padding: 0.35rem 0; border-bottom: 1px solid #2c2620; }
  .list { text-align: right; }
  .buttons { display: flex; gap: 0.5rem; justify-content: space-between; position: sticky; bottom: -0.8rem; background: var(--panel); padding: 0.6rem 0; z-index: 1; }
</style>
