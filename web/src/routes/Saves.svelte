<script lang="ts">
  import type { SavedGame } from "../lib/types";

  let games = $state<SavedGame[] | null>(null);
  let error = $state("");
  /** Suppression à confirmer : le code d'une partie, ou "*" pour toutes. */
  let asking = $state("");
  let busy = $state(false);

  const STATUS = {
    lobby: "Au salon",
    playing: "En cours",
    over: "Terminée",
    unreadable: "Illisible",
  };
  const date = new Intl.DateTimeFormat("fr", { dateStyle: "long", timeStyle: "short" });

  async function load() {
    try {
      const res = await fetch("/api/games");
      if (!res.ok) throw new Error();
      games = await res.json();
    } catch {
      error = "Impossible de lire les parties enregistrées.";
    }
  }
  load();

  /** Efface les parties montrées à l'écran, pas celles créées depuis. */
  async function remove(codes: string[]) {
    busy = true;
    error = "";
    let failed = 0;
    for (const code of codes) {
      const res = await fetch(`/api/games/${encodeURIComponent(code)}`, { method: "DELETE" }).catch(() => null);
      // 404 : déjà supprimée depuis un autre écran.
      if (res?.ok || res?.status === 404) localStorage.removeItem(`jdr:${code}`);
      else failed++;
    }
    await load();
    if (failed) error = failed > 1 ? `${failed} parties n'ont pas pu être supprimées.` : "La partie n'a pas pu être supprimée.";
    asking = "";
    busy = false;
  }

  function group(g: SavedGame) {
    return (g.characters.length ? g.characters : g.players).join(", ");
  }
</script>

{#snippet confirm(question: string, yes: string, codes: string[])}
  <div class="confirm" role="alert">
    <p>{question} C'est définitif.</p>
    <div class="buttons">
      <button class="plain" disabled={busy} onclick={() => (asking = "")}>Annuler</button>
      <button class="danger" disabled={busy} onclick={() => remove(codes)}>{busy ? "Suppression…" : yes}</button>
    </div>
  </div>
{/snippet}

<main class="home saves">
  <a href="/">← Accueil</a>
  <h1>Parties enregistrées</h1>
  {#if error}<p class="error" role="alert">{error}</p>{/if}
  {#if games?.length === 0}
    <p class="muted">Aucune partie pour l'instant. Crée un salon depuis l'accueil pour commencer.</p>
  {:else if games}
    <ul>
      {#each games as g (g.code)}
        <li>
          <h2>{g.name}</h2>
          <p class="muted">{[STATUS[g.status], g.system, ...g.extensions].filter(Boolean).join(" · ")}</p>
          {#if g.adventure}
            <p>{g.adventure}{#if g.scene && g.status === "playing"}&nbsp;: {g.scene}{/if}</p>
          {/if}
          {#if group(g)}<p>Avec {group(g)}</p>{/if}
          <p class="muted">Jouée le {date.format(new Date(g.played_at))} · code {g.code}</p>
          {#if asking === g.code}
            {@render confirm(`Supprimer « ${g.name} » ?`, "Supprimer", [g.code])}
          {:else}
            <div class="buttons">
              {#if g.status !== "unreadable"}
                <a class="menu" href={`/tv/${g.code}`}>{g.status === "over" ? "Revoir" : "Reprendre"} sur cet écran</a>
                {#if localStorage.getItem(`jdr:${g.code}`)}
                  <a class="menu" href={`/p/${g.code}`}>Reprendre avec ce téléphone</a>
                {/if}
              {/if}
              <button class="plain" disabled={busy} aria-label={`Supprimer ${g.name}`} onclick={() => (asking = g.code)}>Supprimer</button>
            </div>
          {/if}
        </li>
      {/each}
    </ul>
    {#if games.length > 1}
      {#if asking === "*"}
        {@render confirm(`Supprimer les ${games.length} parties ?`, "Tout supprimer", games.map((g) => g.code))}
      {:else}
        <button class="plain" disabled={busy} onclick={() => (asking = "*")}>Supprimer toutes les parties</button>
      {/if}
    {/if}
  {:else if !error}
    <p class="muted">Chargement…</p>
  {/if}
</main>
