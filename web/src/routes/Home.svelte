<script lang="ts">
  let name = $state("Soirée jeu de rôle");
  let code = $state("");
  let error = $state("");
  let systems = $state<{ id: string; title: string; pitch: string }[]>([]);
  let system = $state("dnd5e");
  fetch("/api/systems").then(async (r) => (systems = await r.json()));

  async function create() {
    const res = await fetch("/api/games", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, rules_system: system }),
    });
    if (!res.ok) {
      error = "Impossible de créer le salon.";
      return;
    }
    location.href = `/tv/${(await res.json()).code}`;
  }
</script>

<main class="home">
  <h1>JDR</h1>
  <p>Le plateau s'affiche ici, chaque joueur rejoint avec son téléphone.</p>
  <form onsubmit={(e) => { e.preventDefault(); create(); }}>
    <label>Nom de la partie <input bind:value={name} maxlength="80" /></label>
    <fieldset class="systems">
      <legend>Quel jeu ?</legend>
      {#each systems as s (s.id)}
        <label class={["system", { on: system === s.id }]}>
          <input type="radio" name="system" value={s.id} bind:group={system} />
          <strong>{s.title}</strong>
          <span class="muted">{s.pitch}</span>
        </label>
      {/each}
    </fieldset>
    <button>Créer un salon sur cet écran</button>
  </form>
  <form onsubmit={(e) => { e.preventDefault(); location.href = `/p/${code}`; }}>
    <label>Code du salon <input bind:value={code} maxlength="6" autocapitalize="characters" /></label>
    <button disabled={code.length !== 6}>Rejoindre avec ce téléphone</button>
  </form>
  {#if error}<p class="error">{error}</p>{/if}
</main>
