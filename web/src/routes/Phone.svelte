<script lang="ts">
  import Avatar from "../lib/Avatar.svelte";
  import BattleStats from "../lib/BattleStats.svelte";
  import CharacterCreator from "../lib/CharacterCreator.svelte";
  import CharacterEditor from "../lib/CharacterEditor.svelte";
  import Die from "../lib/Die.svelte";
  import { ROLL_MS } from "../lib/dice";
  import Grid from "../lib/Grid.svelte";
  import Inventory from "../lib/Inventory.svelte";
  import Progress from "../lib/Progress.svelte";
  import Shop from "../lib/Shop.svelte";
  import JournalView from "../lib/JournalView.svelte";
  import Story from "../lib/Story.svelte";
  import Tutorial from "../lib/Tutorial.svelte";
  import { canListen, listen, listenNeedsHttps } from "../lib/voice";
  import { connect, type Live } from "../lib/socket";
  import type {
    Action,
    Appearance,
    BattleResult,
    CharacterView,
    Field,
    Gender,
    HealSource,
    HeroDraft,
    PlayerView,
    Roll,
  } from "../lib/types";

  let { code }: { code: string } = $props();
  // Le code du salon ne change pas pendant la vie de la page.
  // svelte-ignore state_referenced_locally
  const key = `jdr:${code}`;
  let token = $state(localStorage.getItem(key));
  let name = $state("");
  let view = $state<PlayerView | null>(null);
  let error = $state("");
  let online = $state(false);
  /** La partie a été supprimée. */
  let gone = $state(false);
  let tab = $state<"jeu" | "fiche" | "journal">("jeu");
  let sheetOf = $state("");
  let live: Live | null = null;
  let tutorial = $state(false);
  let help = $state<Field | null>(null);
  /** Personnage en cours de personnalisation ; `fresh` juste après l'avoir pris. */
  let editing = $state("");
  let fresh = $state(false);
  let edited = $derived(view?.characters.find((c) => c.id === editing) ?? null);

  // Boutique : une fenêtre à part, ouverte pour un personnage et fermée par le joueur,
  // par le MJ ou par le début d'un combat (la vue n'a alors plus de boutique).
  let shopFor = $state("");
  let shopper = $derived(view?.characters.find((c) => c.id === shopFor && c.shop) ?? null);
  $effect(() => {
    if (shopFor && view && !shopper) shopFor = "";
  });

  function showTutorialOnce() {
    if (!localStorage.getItem("jdr:tuto")) tutorial = true;
  }
  function closeTutorial() {
    tutorial = false;
    localStorage.setItem("jdr:tuto", "vu");
  }

  function start() {
    live?.close();
    live = connect(`/ws/${code}?token=${encodeURIComponent(token ?? "")}`, (m) => {
      if (m.type === "player") {
        if (!view) showTutorialOnce();
        view = m.view as PlayerView;
        announce(view.battle_results, view.rolls);
        error = "";
      } else if (m.type === "error") {
        error = m.message;
      }
    }, (s) => {
      online = s;
    }, () => {
      localStorage.removeItem(key);
      gone = true;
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

  // Coups, soins et tests : chaque résultat nouveau s'affiche quelques secondes, quel que soit
  // l'onglet. S'il vient d'un dé, le dé roule d'abord.
  interface News {
    id: number;
    look: string[];
    text: string;
    roll?: Roll;
  }
  let news = $state<News[]>([]);
  let newsTimer: ReturnType<typeof setTimeout> | undefined;
  let lastNews: number | null = null;
  function announce(results: BattleResult[], rolls: Roll[]) {
    const seen = lastNews;
    lastNews = Math.max(results.at(-1)?.id ?? -1, rolls.at(-1)?.id ?? -1, seen ?? -1);
    // Au chargement de la page, on ne rejoue pas les anciens coups.
    if (seen === null) return;
    const items = new Map<number, News>();
    for (const r of rolls) {
      const look = r.ok === null ? [] : [r.ok ? "party" : "miss"];
      items.set(r.id, { id: r.id, look, text: r.text, roll: r });
    }
    // Un coup porte le même numéro que son dé : une seule ligne pour les deux.
    for (const r of results) {
      items.set(r.id, { id: r.id, look: [r.kind, r.team], text: r.text, roll: items.get(r.id)?.roll });
    }
    const fresh = [...items.values()].filter((n) => n.id > seen).sort((a, b) => a.id - b.id);
    if (!fresh.length) return;
    news = fresh.slice(-6);
    clearTimeout(newsTimer);
    newsTimer = setTimeout(() => (news = []), ROLL_MS + 3000 + 1000 * news.length);
  }

  function send(c: CharacterView, action: string, extra: object = {}) {
    live?.send({ action, character_id: c.id, ...extra });
  }

  const find = (c: CharacterView | null, id: string): Action | undefined =>
    c?.actions.find((a) => a.id === id);
  let atk = $derived(find(active, "attack"));
  let mv = $derived(find(active, "move"));
  let heal = $derived(find(active, "heal"));

  // Mode soin : le joueur choisit ce qui soigne, voit sa portée en bleu, puis touche un allié.
  let healingWith = $state("");
  let choosingHeal = $state(false);
  let source = $derived<HealSource | null>(
    heal?.sources?.find((s) => s.value === healingWith) ?? null,
  );
  $effect(() => {
    if (!heal) {
      healingWith = "";
      choosingHeal = false;
    }
  });
  function startHeal() {
    const sources = heal?.sources ?? [];
    if (source || choosingHeal) {
      healingWith = "";
      choosingHeal = false;
    } else if (sources.length === 1) {
      healingWith = sources[0].value;
    } else {
      choosingHeal = true;
    }
  }
  function healTarget(c: CharacterView, target: string) {
    if (!source) return;
    send(c, "heal", { source: source.value, target });
    healingWith = "";
  }

  let speech = $state("");
  let speaker = $state("");

  function speak() {
    const who = speaker || view?.characters[0]?.id;
    if (!who || !speech.trim()) return;
    live?.send({ action: "say", character_id: who, text: speech.trim() });
    speech = "";
  }

  function claim(id: string) {
    live?.send({ action: "claim", character_id: id });
    editing = id;
    fresh = true;
  }
  // Création libre : la fenêtre se ferme quand le nouveau personnage apparaît dans la vue.
  let creating = $state(false);
  let awaiting = $state<string | null>(null);
  function openCreator() {
    error = "";
    awaiting = null;
    creating = true;
  }
  function createHero(hero: HeroDraft) {
    error = "";
    awaiting = hero.name.replace(/\s+/g, " ");
    live?.send({ action: "create", hero });
  }
  $effect(() => {
    if (!awaiting) return;
    if (error) awaiting = null;
    else if (view?.characters.some((c) => c.name === awaiting)) {
      awaiting = null;
      creating = false;
    }
  });
  let releasing = $state("");
  function release(c: CharacterView) {
    releasing = "";
    tab = "jeu";
    send(c, "release");
  }

  function customize(c: CharacterView) {
    error = "";
    editing = c.id;
    fresh = false;
  }
  // La fenêtre reste ouverte si le serveur refuse le nom ; sinon la vue suivante la ferme.
  let saving = $state<{ name: string; gender: Gender } | null>(null);
  function saveCharacter(c: CharacterView, name: string, gender: Gender, look: Appearance) {
    error = "";
    saving = { name: name.replace(/\s+/g, " "), gender };
    send(c, "appearance", { appearance: look });
    send(c, "identity", { name, gender });
  }
  $effect(() => {
    if (saving && error) saving = null;
    else if (saving && edited?.name === saving.name && edited.gender === saving.gender) {
      saving = null;
      editing = "";
    }
  });

  // Dictée : le texte reconnu remplit la zone de saisie, le joueur relit puis envoie.
  let stopListening = $state<(() => void) | null>(null);
  function dictate() {
    if (stopListening) {
      stopListening();
      return;
    }
    if (listenNeedsHttps) {
      error = "La dictée du navigateur demande une connexion sécurisée (https). En attendant, utilise le micro de ton clavier.";
      return;
    }
    const before = speech.trim();
    stopListening = listen(
      (text) => (speech = before ? `${before} ${text}` : text),
      (err) => {
        stopListening = null;
        if (err === "not-allowed") error = "Autorise le micro pour dicter.";
        else if (err && err !== "no-speech" && err !== "aborted") error = "La dictée n'a pas marché, réessaie.";
      },
    );
  }

  function leave() {
    localStorage.removeItem(key);
    location.reload();
  }
</script>

<main class="phone" data-system={view?.system} data-ext={view?.extensions?.join(" ")}>
  {#if gone}
    <div class="welcome">
      <h1>Salon {code} introuvable</h1>
      <p class="muted">Cette partie n'existe pas ou a été supprimée.</p>
      <a href="/">Retour à l'accueil</a>
    </div>
  {:else if !token}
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
      <span class="who">
        {#each view.characters as c (c.id)}<Avatar look={c.appearance} seed={c.id} gender={c.gender} size={28} />{/each}
        {view.player.name}{#if view.characters.length}&nbsp;· {view.characters.map((c) => c.name).join(", ")}{/if}
      </span>
      <span class="right">
        <button class="help-btn" aria-label="Guide du débutant" onclick={() => (tutorial = true)}>?</button>
        <span class={["dot", { off: !online }]} title={online ? "connecté" : "reconnexion…"}></span>
      </span>
    </header>

    <div class="content">
      {#if edited}
        <article>
          {#key edited.id}
            <CharacterEditor
              name={edited.name}
              gender={edited.gender}
              look={edited.appearance}
              seed={edited.id}
              system={view.system}
              {fresh}
              {error}
              onSave={(name, gender, look) => edited && saveCharacter(edited, name, gender, look)}
              onCancel={() => (editing = "")}
            />
          {/key}
        </article>
      {:else if creating}
        <article>
          <CharacterCreator
            system={view.system ?? "dnd5e"}
            {error}
            busy={!!awaiting}
            onCreate={createHero}
            onCancel={() => { creating = false; error = ""; }}
          />
        </article>
      {:else if tab === "jeu"}
        {#if view.characters.length === 0}
          {#if view.can_create}
            <h2>Ton personnage</h2>
            <button class="card create" onclick={openCreator}>
              <span class="plus" aria-hidden="true">✦</span>
              <span class="txt"><strong>Créer le mien</strong><span>Tu choisis tout, étape par étape</span></span>
            </button>
          {/if}
          {#if view.claimable.length}
            <h3>Ou prends un personnage prêt à jouer</h3>
            {#each view.claimable as c (c.id)}
              <button class="card" onclick={() => claim(c.id)}>
                <Avatar look={null} seed={c.id} gender={c.gender} size={52} />
                <span class="txt"><strong>{c.name}</strong><span>{c.class}</span></span>
              </button>
            {/each}
          {:else if !view.can_create}
            <p class="muted center">Le maître du jeu n'a pas encore préparé de personnages.</p>
          {/if}
        {:else if fighting && view.encounter}
          <div class="combat">
            {#if active}
              <p class="turn">À toi, {active.name} !</p>
              <p class="hint">
                {#if source}
                  {source.label} : la zone bleue montre sa portée. Touche un allié entouré de bleu.
                  {#if !source.targets.length}Personne à portée : rapproche-toi d'abord.{/if}
                {:else}
                  {#if atk}Touche un ennemi entouré de rouge pour l'attaquer.{/if}
                  {#if mv}Touche une case verte pour te déplacer.{/if}
                  {#if active.combat?.attack_zone?.length}La zone rouge montre la portée de ton arme.{/if}
                {/if}
              </p>
              {#if source}
                <Grid
                  encounter={view.encounter}
                  highlight={active.id}
                  zone={source.zone}
                  zoneKind="heal"
                  targets={source.targets}
                  onToken={(id) => healTarget(active, id)}
                />
              {:else}
                <Grid
                  encounter={view.encounter}
                  highlight={active.id}
                  reach={mv?.cells ?? []}
                  zone={active.combat?.attack_zone ?? []}
                  targets={(atk?.options ?? []).map((o) => o.value)}
                  onCell={(x, y) => send(active, "move", { x, y })}
                  onToken={(id) => send(active, "attack", { target: id })}
                />
              {/if}
              {#if choosingHeal && !source}
                <p class="muted small">Soigner avec :</p>
                <div class="actions">
                  {#each heal?.sources ?? [] as s (s.value)}
                    <button onclick={() => { healingWith = s.value; choosingHeal = false; }}>{s.label}</button>
                  {/each}
                </div>
              {/if}
              <div class="actions">
                {#if heal}
                  <button class={["heal-btn", { on: !!source || choosingHeal }]} onclick={startHeal}>
                    {source || choosingHeal ? "✕ Annuler le soin" : "✚ Soigner"}
                  </button>
                {/if}
                {#each active.actions.filter((a) => !["attack", "move", "heal"].includes(a.id)) as a (a.id)}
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
                  {c.name} : {c.combat.hp}/{c.combat.hp_max} {c.combat.unit ?? "PV"}
                  {#if c.combat.conditions.length}· {c.combat.conditions.join(", ")}{/if}
                </p>
              {/if}
            {/each}
            {#if view.battle_results.length}
              <div class="exchanges">
                <h2>Derniers coups et soins</h2>
                {#each view.battle_results.slice(-5).reverse() as r (r.id)}
                  <p class={[r.kind, r.team]}>{r.text}</p>
                {/each}
              </div>
            {/if}
            <BattleStats stats={view.battle_stats} title="Statistiques du combat" />
          </div>
        {:else}
          {#if view.characters[0].shop}
            <button class="shop-banner" onclick={() => (shopFor = view?.characters[0].id ?? "")}>
              🛒 {view.characters[0].shop.name} : voir la boutique
            </button>
          {/if}
          {#if !view.journal.adventure && !view.story.length}
            <h2>{view.characters.map((c) => c.name).join(" et ")}, l'aventure t'attend !</h2>
            <p class="muted">Elle se lance depuis l'écran commun, quand tout le monde a son personnage.</p>
            <button class="link" onclick={() => view && customize(view.characters[0])}>Modifier le nom, le genre ou le portrait</button>
          {:else}
            <Story entries={view.story} busy={view.gm.busy} />
          {/if}
          {#each view.characters as c (c.id)}
            {#each c.offers ?? [] as o (o.id)}
              <button class="offer" onclick={() => send(c, o.id)}>{o.label}</button>
            {/each}
          {/each}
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
            <div class="sheet-head">
              <Avatar look={sheet.appearance} seed={sheet.id} gender={sheet.gender} size={88} />
              <div>
                <h1>{sheet.name}</h1>
                <button class="link" onclick={() => customize(sheet)}>Nom, genre et portrait</button>
              </div>
            </div>
            <p class="muted small">Touche une ligne pour savoir à quoi elle sert.</p>
            {#each sheet.sections as s, i (s.title)}
              <section>
                <h3>{s.title}</h3>
                <dl>
                  {#each s.fields as f (f.label)}
                    {#if f.help}
                      <button class="field" onclick={() => (help = f)}>
                        <span>{f.label} <span class="i">ⓘ</span></span><span>{f.value}</span>
                      </button>
                    {:else}
                      <div class="field"><span>{f.label}</span><span>{f.value}</span></div>
                    {/if}
                  {/each}
                </dl>
              </section>
              {#if i === 0 && sheet.shop}
                <button class="shop-banner" onclick={() => (shopFor = sheet.id)}>
                  🛒 {sheet.shop.name} : voir la boutique
                </button>
              {/if}
              {#if i === 0 && sheet.inventory}
                <Inventory
                  items={sheet.inventory}
                  purse={sheet.purse}
                  onAct={(op, item, target) => send(sheet, "item", { op, item, target })}
                />
              {/if}
              {#if i === 0 && sheet.abilities?.length}
                <Inventory
                  title="Capacités"
                  items={sheet.abilities}
                  onAct={(_, item, target) => send(sheet, "heal", { source: item, target })}
                />
              {/if}
              {#if i === 0 && sheet.progress}
                <Progress
                  progress={sheet.progress}
                  onBuy={(o) => send(sheet, "advance", { kind: o.kind, key: o.key })}
                />
              {/if}
            {/each}
          </article>
        {#if view.can_release}
          {#if releasing === sheet.id}
            <div class="confirm">
              <p>Rendre {sheet.name} ? Un personnage que tu as créé sera effacé.</p>
              <div class="actions">
                <button onclick={() => (releasing = "")}>Non, le garder</button>
                <button onclick={() => sheet && release(sheet)}>Oui, en changer</button>
              </div>
            </div>
          {:else}
            <button class="link" onclick={() => (releasing = sheet?.id ?? "")}>Changer de personnage</button>
          {/if}
        {/if}
        {#if view.can_create}
          <button class="link" onclick={openCreator}>Créer un personnage de plus</button>
        {/if}
        {#if view.claimable.length}
          <h3>Jouer aussi un autre personnage</h3>
          {#each view.claimable as c (c.id)}
            <button class="card" onclick={() => claim(c.id)}>
              <Avatar look={null} seed={c.id} gender={c.gender} size={52} />
              <span class="txt"><strong>{c.name}</strong><span>{c.class}</span></span>
            </button>
          {/each}
        {/if}
      {:else if tab === "journal"}
        {#if view.encounter}
          <BattleStats
            stats={view.battle_stats}
            title={fighting ? "Statistiques du combat" : "Bilan du dernier combat"}
          />
        {/if}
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
        {#if canListen}
          <button
            type="button"
            class={["mic", { on: !!stopListening }]}
            aria-label={stopListening ? "Arrêter la dictée" : "Dicter"}
            onclick={dictate}
          >🎤</button>
        {/if}
        <button disabled={!speech.trim()} aria-label="Envoyer">➤</button>
      </form>
    {/if}

    <div class="news" role="status">
      {#each news as n (n.id)}
        <p class={[...n.look, { rolled: n.roll }]} style:--roll={`${ROLL_MS}ms`}>
          {#if n.roll}<Die sides={n.roll.sides} value={n.roll.value} size={40} />{/if}
          <span>{n.text}</span>
        </p>
      {/each}
    </div>
    {#if shopper?.shop}
      <Shop
        shop={shopper.shop}
        purse={shopper.purse ?? ""}
        {error}
        onDeal={(action, item) => send(shopper, action, { item })}
        onClose={() => (shopFor = "")}
      />
    {/if}
    {#if help}
      <div class="sheet-help" role="dialog" aria-modal="true" aria-label={help.label}>
        <button class="backdrop" aria-label="Fermer" onclick={() => (help = null)}></button>
        <div class="panel">
          <h3>{help.label} <span class="muted">{help.value}</span></h3>
          <p>{help.help}</p>
          <button onclick={() => (help = null)}>Compris</button>
        </div>
      </div>
    {/if}
    {#if tutorial}<Tutorial onClose={closeTutorial} system={view?.system} />{/if}

    <nav class="tabs">
      <button class={{ on: tab === "jeu", alert: !!active && tab !== "jeu" }} onclick={() => (tab = "jeu")}>
        {fighting ? "⚔ Combat" : "📜 Récit"}
      </button>
      <button class={{ on: tab === "fiche" }} onclick={() => (tab = "fiche")}>🛡 Fiche</button>
      <button class={{ on: tab === "journal" }} onclick={() => (tab = "journal")}>📖 Journal</button>
    </nav>
  {/if}
</main>
