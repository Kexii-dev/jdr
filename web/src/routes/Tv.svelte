<script lang="ts">
  import Grid from "../lib/Grid.svelte";
  import Story from "../lib/Story.svelte";
  import { connect } from "../lib/socket";
  import type { AdventureInfo, TvView } from "../lib/types";

  let { code }: { code: string } = $props();
  let view = $state<TvView | null>(null);
  let online = $state(false);
  let missing = $state(false);
  // Le code du salon ne change pas pendant la vie de la page.
  // svelte-ignore state_referenced_locally
  const joinUrl = `${location.origin}/p/${code}`;

  // svelte-ignore state_referenced_locally
  connect(`/ws/${code}`, (m) => {
    if (m.type === "tv") view = m.view as TvView;
  }, (s) => {
    online = s;
  });
  // svelte-ignore state_referenced_locally
  fetch(`/api/games/${code}`).then((r) => (missing = r.status === 404));

  let adventures = $state<AdventureInfo[]>([]);
  fetch("/api/adventures").then(async (r) => (adventures = await r.json()));

  async function adventure(id: string) {
    await fetch(`/api/games/${code}/adventure`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ adventure_id: id }),
    });
  }

  async function demo() {
    await fetch(`/api/games/${code}/demo`, { method: "POST" });
  }

  let logBox = $state<HTMLDivElement>();
  $effect(() => {
    void view?.log.length;
    logBox?.scrollTo({ top: logBox.scrollHeight, behavior: "smooth" });
  });

  let enc = $derived(view?.encounter ?? null);
  let byId = $derived(new Map(enc?.tokens.map((t) => [t.id, t]) ?? []));
  let ordered = $derived(enc ? enc.order.flatMap((id) => byId.get(id) ?? []) : []);
</script>

{#if missing}
  <main class="home"><h1>Salon {code} introuvable</h1><a href="/">Retour</a></main>
{:else}
  <main class="tv">
    <aside>
      <h1>{view?.game.name ?? "…"}</h1>
      <div class="join">
        <img src={`/api/games/${code}/qr.svg?url=${encodeURIComponent(joinUrl)}`} alt="QR code" />
        <p>Scanne pour rejoindre<br /><strong class="code">{code}</strong></p>
      </div>
      <h2>Joueurs</h2>
      <ul>
        {#each view?.players ?? [] as p (p.id)}
          <li>
            {p.name}
            {#each view?.characters.filter((c) => c.player_id === p.id) ?? [] as c (c.id)}
              <span class="muted"> · {c.name}</span>
            {/each}
          </li>
        {:else}
          <li class="muted">En attente des joueurs…</li>
        {/each}
      </ul>
      {#if view?.journal.adventure}
        <h2>{view.journal.adventure}</h2>
        <p class="muted">{view.journal.epilogue ? "Aventure terminée" : view.journal.scene}</p>
      {:else if view?.gm.enabled}
        <h2>Aventures</h2>
        {#each adventures as a (a.id)}
          <button class="adventure" onclick={() => adventure(a.id)}>
            <strong>{a.title}</strong><br /><span>{a.pitch}</span><br />
            <span class="muted">{a.players}</span>
          </button>
        {/each}
      {/if}
      {#if !view?.encounter || view.encounter.winner}
        <button class="link" onclick={demo}>Lancer l'embuscade seule (démo)</button>
      {/if}
      {#if !online}<p class="error">Connexion perdue, reconnexion…</p>{/if}
    </aside>

    <section class="board">
      {#if enc && !enc.winner}
        <div class="status">
          {#if enc.winner}
            <strong>{enc.winner === "party" ? "Victoire du groupe !" : "Le groupe est vaincu."}</strong>
          {:else}
            Round {enc.round} · au tour de <strong>{byId.get(enc.active ?? "")?.name}</strong>
          {/if}
        </div>
        <Grid encounter={enc} />
        <ol class="initiative">
          {#each ordered as t (t.id)}
            <li class={[t.team, { active: t.id === enc.active, down: t.down }]}>
              {t.name} <span class="muted">{t.hp}/{t.hp_max} PV · CA {t.ac}</span>
            </li>
          {/each}
        </ol>
      {:else if view?.story.length || view?.gm.busy}
        {#if enc?.winner}
          <div class="status">
            <strong>{enc.winner === "party" ? "Victoire du groupe !" : "Le groupe est vaincu."}</strong>
          </div>
        {/if}
        <div class="scene"><Story entries={view.story} busy={view.gm.busy} big /></div>
      {:else if enc}
        <div class="status">
          <strong>{enc.winner === "party" ? "Victoire du groupe !" : "Le groupe est vaincu."}</strong>
        </div>
        <Grid encounter={enc} />
      {:else}
        <p class="muted big">Le maître du jeu prépare la scène…</p>
      {/if}
    </section>

    <section class="log">
      {#if (!enc || enc.winner) && view?.journal.adventure}
        <h2>Journal de campagne</h2>
        <div class="lines">
          {#each view.journal.scenes as sc, i (i)}
            <h3>{sc.title}</h3>
            <p>{sc.summary}</p>
          {:else}
            <p class="muted">Les scènes jouées seront résumées ici.</p>
          {/each}
          {#if view.journal.notes.length}
            <h3>À retenir</h3>
            {#each view.journal.notes as n, i (i)}<p>· {n}</p>{/each}
          {/if}
        </div>
      {:else}
        <h2>Journal</h2>
        <div class="lines" bind:this={logBox}>
          {#each view?.log ?? [] as line, i (i)}
            <p class={{ turn: line.startsWith("—"), last: i === (view?.log.length ?? 0) - 1 }}>{line}</p>
          {/each}
        </div>
      {/if}
    </section>
  </main>
{/if}
