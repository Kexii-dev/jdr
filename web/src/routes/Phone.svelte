<script lang="ts">
  import Grid from "../lib/Grid.svelte";
  import JournalView from "../lib/JournalView.svelte";
  import Story from "../lib/Story.svelte";
  import { connect, type Live } from "../lib/socket";
  import type { Action, CharacterView, PlayerView } from "../lib/types";

  let { code }: { code: string } = $props();
  // Le code du salon ne change pas pendant la vie de la page.
  // svelte-ignore state_referenced_locally
  const key = `jdr:${code}`;
  let token = $state(localStorage.getItem(key));
  let name = $state("");
  let view = $state<PlayerView | null>(null);
  let error = $state("");
  let online = $state(false);
  let tab = $state<"jeu" | "fiche" | "journal">("jeu");
  let sheetOf = $state("");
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

  let fighting = $derived(!!view?.encounter && !view.encounter.winner);
  let active = $derived(view?.characters.find((c) => c.your_turn) ?? null);
  let sheet = $derived(
    view?.characters.find((c) => c.id === sheetOf) ?? view?.characters[0] ?? null,
  );

  // Quand vient le tour du joueur : retour sur l'onglet de jeu et petite vibration.
  let wasMyTurn = false;
  $effect(() => {
    const mine = !!active;
    if (mine && !wasMyTurn) {
      tab = "jeu";
      navigator.vibrate?.(200);
    }
    wasMyTurn = mine;
  });

  function send(c: CharacterView, action: string, extra: object = {}) {
    live?.send({ action, character_id: c.id, ...extra });
  }

  const find = (c: CharacterView | null, id: string): Action | undefined =>
    c?.actions.find((a) => a.id === id);
  let atk = $derived(find(active, "attack"));
  let mv = $derived(find(active, "move"));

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
    <div class="welcome">
      <h1>Salon {code}</h1>
      <p class="muted">Entre ton prénom pour rejoindre la partie.</p>
      <form onsubmit={(e) => { e.preventDefault(); join(); }}>
        <input bind:value={name} maxlength="40" required placeholder="Ton prénom" />
        <button>Rejoindre</button>
      </form>
      {#if error}<p class="error">{error}</p>{/if}
    </div>
  {:else if !view}
    <p class="muted">Connexion au salon {code}…</p>
  {:else}
    <header>
      <span>{view.player.name}{#if view.characters.length} · {view.characters.map((c) => c.name).join(", ")}{/if}</span>
      <span class={["dot", { off: !online }]} title={online ? "connecté" : "reconnexion…"}></span>
    </header>

    <div class="content">
      {#if tab === "jeu"}
        {#if view.characters.length === 0}
          {#if view.claimable.length}
            <h2>Choisis ton personnage</h2>
            {#each view.claimable as c (c.id)}
              <button class="card" onclick={() => live?.send({ action: "claim", character_id: c.id })}>
                <strong>{c.name}</strong><span>{c.class}</span>
              </button>
            {/each}
          {:else}
            <p class="muted center">Le maître du jeu n'a pas encore préparé de personnages.</p>
          {/if}
        {:else if fighting && view.encounter}
          <div class="combat">
            {#if active}
              <p class="turn">À toi, {active.name} !</p>
              <p class="hint">
                {#if atk}Touche un ennemi entouré de rouge pour l'attaquer.{/if}
                {#if mv}Touche une case verte pour te déplacer.{/if}
              </p>
              <Grid
                encounter={view.encounter}
                highlight={active.id}
                reach={mv?.cells ?? []}
                targets={(atk?.options ?? []).map((o) => o.value)}
                onCell={(x, y) => send(active, "move", { x, y })}
                onToken={(id) => send(active, "attack", { target: id })}
              />
              <div class="actions">
                {#each active.actions.filter((a) => !["attack", "move"].includes(a.id)) as a (a.id)}
                  <button class={{ primary: a.id === "end_turn" }} onclick={() => send(active, a.id)}>
                    {a.label}
                  </button>
                {/each}
              </div>
            {:else}
              <p class="muted center">
                Au tour de {view.encounter.tokens.find((t) => t.id === view?.encounter?.active)?.name ?? "…"}
              </p>
              <Grid encounter={view.encounter} highlight={view.characters[0].id} />
            {/if}
            {#each view.characters as c (c.id)}
              {#if c.combat}
                <p class="hpbar">
                  {c.name} : {c.combat.hp}/{c.combat.hp_max} PV
                  {#if c.combat.conditions.length}· {c.combat.conditions.join(", ")}{/if}
                </p>
              {/if}
            {/each}
          </div>
        {:else}
          <Story entries={view.story} busy={view.gm.busy} />
        {/if}
        {#if error}<p class="error">{error}</p>{/if}
      {:else if tab === "fiche" && sheet}
        {#if view.characters.length > 1}
          <div class="chips">
            {#each view.characters as c (c.id)}
              <button class={{ on: c.id === sheet.id }} onclick={() => (sheetOf = c.id)}>{c.name}</button>
            {/each}
          </div>
        {/if}
        <article>
          <h1>{sheet.name}</h1>
          {#each sheet.sections as s (s.title)}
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
        {#if view.claimable.length}
          <h3>Jouer aussi un autre personnage</h3>
          {#each view.claimable as c (c.id)}
            <button class="card" onclick={() => live?.send({ action: "claim", character_id: c.id })}>
              <strong>{c.name}</strong><span>{c.class}</span>
            </button>
          {/each}
        {/if}
      {:else if tab === "journal"}
        {#if view.journal.adventure}
          <JournalView journal={view.journal} open />
        {:else}
          <p class="muted center">Le journal de campagne se remplira au fil des scènes.</p>
        {/if}
        <button class="link" onclick={leave}>Quitter ce salon sur ce téléphone</button>
      {/if}
    </div>

    {#if tab === "jeu" && view.can_speak}
      <form class="speak" onsubmit={(e) => { e.preventDefault(); speak(); }}>
        {#if view.characters.length > 1}
          <select
            value={speaker || view.characters[0].id}
            onchange={(e) => (speaker = e.currentTarget.value)}
          >
            {#each view.characters as c (c.id)}<option value={c.id}>{c.name}</option>{/each}
          </select>
        {/if}
        <textarea
          bind:value={speech}
          maxlength="500"
          rows="2"
          placeholder={view.gm.busy ? "Le MJ réfléchit… tu peux déjà écrire" : "Que faites-vous ?"}
          onkeydown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); speak(); }
          }}
        ></textarea>
        <button disabled={!speech.trim()} aria-label="Envoyer">➤</button>
      </form>
    {/if}

    <nav class="tabs">
      <button class={{ on: tab === "jeu", alert: !!active && tab !== "jeu" }} onclick={() => (tab = "jeu")}>
        {fighting ? "⚔ Combat" : "📜 Récit"}
      </button>
      <button class={{ on: tab === "fiche" }} onclick={() => (tab = "fiche")}>🛡 Fiche</button>
      <button class={{ on: tab === "journal" }} onclick={() => (tab = "journal")}>📖 Journal</button>
    </nav>
  {/if}
</main>
