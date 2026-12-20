<script lang="ts">
  import Grid from "../lib/Grid.svelte";
  import JournalView from "../lib/JournalView.svelte";
  import Story from "../lib/Story.svelte";
  import { connect, type Live } from "../lib/socket";
  import type { Action, PlayerView } from "../lib/types";

  let { code }: { code: string } = $props();
  // Le code du salon ne change pas pendant la vie de la page.
  // svelte-ignore state_referenced_locally
  const key = `jdr:${code}`;
  let token = $state(localStorage.getItem(key));
  let name = $state("");
  let view = $state<PlayerView | null>(null);
  let error = $state("");
  let online = $state(false);
  let moving = $state(false);
  let live: Live | null = null;

  function start() {
    live?.close();
    live = connect(`/ws/${code}?token=${encodeURIComponent(token ?? "")}`, (m) => {
      if (m.type === "player") {
        view = m.view as PlayerView;
        error = "";
      } else if (m.type === "error") {
        error = m.message;
      }
    }, (s) => {
      online = s;
    });
  }
  // svelte-ignore state_referenced_locally
  if (token) start();

  async function join() {
    const res = await fetch(`/api/games/${code}/join`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    if (!res.ok) {
      error = res.status === 404 ? "Salon introuvable." : "Impossible de rejoindre.";
      return;
    }
    token = (await res.json()).token as string;
    localStorage.setItem(key, token);
    start();
  }

  function act(characterId: string, a: Action, extra: object = {}) {
    if (a.id === "move") {
      moving = !moving;
      return;
    }
    moving = false;
    live?.send({ action: a.id, character_id: characterId, ...extra });
  }

  function moveTo(characterId: string, x: number, y: number) {
    if (!moving) return;
    moving = false;
    live?.send({ action: "move", character_id: characterId, x, y });
  }

  let speech = $state("");
  let speaker = $state("");

  function speak() {
    const who = speaker || view?.characters[0]?.id;
    if (!who || !speech.trim()) return;
    live?.send({ action: "say", character_id: who, text: speech.trim() });
    speech = "";
  }

  function leave() {
    localStorage.removeItem(key);
    location.reload();
  }
</script>

<main class="phone">
  {#if !token}
    <h1>Salon {code}</h1>
    <form onsubmit={(e) => { e.preventDefault(); join(); }}>
      <label>Ton prénom <input bind:value={name} maxlength="40" required /></label>
      <button>Rejoindre</button>
    </form>
  {:else if !view}
    <p class="muted">Connexion au salon {code}…</p>
  {:else}
    <header>
      <span>{view.player.name}</span>
      <span class={{ error: !online }}>{online ? "connecté" : "reconnexion…"}</span>
    </header>

    {#if view.characters.length === 0 && view.claimable.length === 0}
      <p class="muted">Le maître du jeu n'a pas encore préparé de personnages.</p>
    {/if}

    <JournalView journal={view.journal} />
    {#if view.gm.enabled && (view.story.length || view.gm.busy)}
      <Story entries={view.story} busy={view.gm.busy} />
    {/if}
    {#if view.can_speak}
      {#if error}<p class="error">{error}</p>{/if}
      <form class="speak" onsubmit={(e) => { e.preventDefault(); speak(); }}>
        {#if view.characters.length > 1}
          <select
            value={speaker || view.characters[0].id}
            onchange={(e) => (speaker = e.currentTarget.value)}
          >
            {#each view.characters as c (c.id)}<option value={c.id}>{c.name}</option>{/each}
          </select>
        {/if}
        <textarea bind:value={speech} maxlength="500" placeholder="Que faites-vous ?"></textarea>
        <button disabled={!speech.trim()}>Dire</button>
      </form>
    {/if}

    {#each view.characters as c (c.id)}
      <article class={{ turn: c.your_turn }}>
        <h1>{c.name}</h1>
        {#if c.combat}
          <p class="hpbar">
            {c.combat.hp}/{c.combat.hp_max} PV
            {#if c.combat.conditions.length}· {c.combat.conditions.join(", ")}{/if}
          </p>
        {/if}

        {#if c.your_turn}
          <h2>À toi de jouer</h2>
          {#if error}<p class="error">{error}</p>{/if}
          <div class="actions">
            {#each c.actions as a (a.id)}
              {#if a.param === "target"}
                {#each a.options ?? [] as o (o.value)}
                  <button onclick={() => act(c.id, a, { target: o.value })}>⚔ {o.label}</button>
                {/each}
              {:else}
                <button class={{ on: a.id === "move" && moving }} onclick={() => act(c.id, a)}>
                  {a.label}
                </button>
              {/if}
            {/each}
          </div>
          {#if moving}<p class="muted">Touche la case où aller.</p>{/if}
        {/if}

        {#if view.encounter && !view.encounter.winner}
          <Grid
            encounter={view.encounter}
            highlight={c.id}
            onCell={c.your_turn ? (x, y) => moveTo(c.id, x, y) : undefined}
          />
        {/if}

        {#each c.sections as s (s.title)}
          <section>
            <h3>{s.title}</h3>
            <dl>
              {#each s.fields as f (f.label)}
                <dt>{f.label}</dt>
                <dd>{f.value}</dd>
              {/each}
            </dl>
          </section>
        {/each}
      </article>
    {/each}
    {#if view.claimable.length}
      <h2>{view.characters.length ? "Jouer aussi un autre personnage" : "Choisis ton personnage"}</h2>
      {#each view.claimable as c (c.id)}
        <button class="wide" onclick={() => live?.send({ action: "claim", character_id: c.id })}>
          {c.name} · {c.class}
        </button>
      {/each}
    {/if}
    <button class="link" onclick={leave}>Quitter ce salon sur ce téléphone</button>
  {/if}
</main>
