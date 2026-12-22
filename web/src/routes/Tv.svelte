<script lang="ts">
  import Avatar from "../lib/Avatar.svelte";
  import BattleStats from "../lib/BattleStats.svelte";
  import Die from "../lib/Die.svelte";
  import { ROLL_MS } from "../lib/dice";
  import MapView from "../lib/MapView.svelte";
  import Story from "../lib/Story.svelte";
  import { connect } from "../lib/socket";
  import type { AdventureInfo, Roll, TvView } from "../lib/types";
  import { canSpeak, frenchVoices, hush, say } from "../lib/voice";

  let { code }: { code: string } = $props();
  let view = $state<TvView | null>(null);
  let online = $state(false);
  let missing = $state(false);
  // Le code du salon ne change pas pendant la vie de la page.
  // Lien du QR code. Si le serveur sert aussi le https, les téléphones y vont :
  // c'est la condition pour que la dictée marche dans leur navigateur.
  // svelte-ignore state_referenced_locally
  let joinUrl = $state(`${location.origin}/p/${code}`);
  fetch("/api/server").then(async (r) => {
    const { https_port, voice } = (await r.json()) as { https_port: number | null; voice: boolean };
    serverVoice = voice;
    if (https_port && location.protocol === "http:") {
      joinUrl = `https://${location.hostname}:${https_port}/p/${code}`;
    }
  });

  // svelte-ignore state_referenced_locally
  connect(`/ws/${code}`, (m) => {
    if (m.type !== "tv") return;
    view = m.view as TvView;
    showRolls(view.rolls);
  }, (s) => {
    online = s;
  }, () => {
    missing = true;
    stopVoice();
  });
  // svelte-ignore state_referenced_locally
  fetch(`/api/games/${code}`).then((r) => (missing = r.status === 404));

  let adventures = $state<AdventureInfo[]>([]);
  let system = $derived(view?.system ?? "");
  let ext = $derived((view?.extensions ?? []).join(","));
  $effect(() => {
    if (!system) return;
    const query = new URLSearchParams({ system, ext });
    fetch(`/api/adventures?${query}`).then(async (r) => (adventures = await r.json()));
  });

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

  // Dés : chacun roule au centre de l'écran, puis montre son résultat. Quand plusieurs
  // arrivent d'un coup (tour des monstres), ils passent l'un après l'autre.
  const HOLD = 1800;
  const HOLD_LAST = 3000;
  let roll = $state<Roll | null>(null);
  let landed = $state(false);
  let waiting: Roll[] = [];
  let lastRoll: number | null = null;
  function nextRoll() {
    landed = false;
    roll = waiting.shift() ?? null;
    if (!roll) return;
    setTimeout(() => (landed = true), ROLL_MS);
    setTimeout(nextRoll, ROLL_MS + (waiting.length ? HOLD : HOLD_LAST));
  }
  function showRolls(rolls: Roll[]) {
    const seen = lastRoll;
    lastRoll = rolls.at(-1)?.id ?? seen ?? -1;
    // Au chargement de la page, on ne relance pas les anciens dés.
    if (seen === null) return;
    waiting = [...waiting, ...rolls.filter((r) => r.id > seen)].slice(-3);
    if (!roll) nextRoll();
  }

  let lastNarration = $derived(
    [...(view?.story ?? [])].reverse().find((e) => e.kind === "gm")?.text ?? null,
  );

  // Voix du MJ. De préférence fabriquée par le serveur (Piper) : beaucoup de
  // navigateurs de TV n'ont aucune voix. Sinon, la voix du navigateur.
  // Le navigateur exige un clic avant de jouer du son, d'où le bouton.
  let serverVoice = $state(false);
  let voiceOn = $state(false);
  let voiceName = $state(localStorage.getItem("jdr:voix") ?? "");
  let voices = $state<SpeechSynthesisVoice[]>([]);
  if (canSpeak) {
    voices = frenchVoices();
    speechSynthesis.addEventListener("voiceschanged", () => (voices = frenchVoices()));
  }
  let showVoice = $derived(serverVoice || canSpeak);

  const player = new Audio();
  // Un son vide, joué au clic, débloque la lecture pour la suite.
  const SILENCE =
    "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAIlYAAESsAAACABAAZGF0YQAAAAA=";
  let queue: Promise<string | null>[] = [];
  let playing = false;

  function fetchAudio(text: string): Promise<string | null> {
    return fetch("/api/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    })
      .then(async (r) => (r.ok ? URL.createObjectURL(await r.blob()) : null))
      .catch(() => null);
  }

  async function playNext() {
    if (playing) return;
    const next = queue.shift();
    if (!next) return;
    playing = true;
    const url = await next;
    if (url && voiceOn) {
      player.src = url;
      await new Promise<void>((done) => {
        player.onended = player.onerror = () => done();
        player.play().catch(() => done());
      });
      URL.revokeObjectURL(url);
    }
    playing = false;
    playNext();
  }

  function narrate(text: string) {
    if (serverVoice) {
      queue.push(fetchAudio(text));
      playNext();
    } else {
      say(text, voiceName);
    }
  }

  function stopVoice() {
    queue = [];
    player.pause();
    hush();
  }

  // Dernière narration déjà lue (null tant que la vue n'est pas arrivée). Le récit
  // envoyé est une fenêtre glissante : on se repère au texte, pas à la position.
  let spoken: string | null = null;
  $effect(() => {
    if (!view) return;
    const gm = view.story.filter((e) => e.kind === "gm").map((e) => e.text);
    const latest = gm.at(-1) ?? "";
    if (spoken !== null && voiceOn && latest !== spoken) {
      const from = gm.lastIndexOf(spoken);
      for (const text of gm.slice(from + 1)) narrate(text);
    }
    spoken = latest;
  });
  function toggleVoice() {
    voiceOn = !voiceOn;
    if (voiceOn) {
      player.src = SILENCE;
      player.play().catch(() => {});
      narrate("La voix du maître du jeu est prête.");
    } else stopVoice();
  }
  function pickVoice(name: string) {
    voiceName = name;
    localStorage.setItem("jdr:voix", name);
    hush();
    say("Voici ma nouvelle voix.", name);
  }

  let enc = $derived(view?.encounter ?? null);
  let byId = $derived(new Map(enc?.tokens.map((t) => [t.id, t]) ?? []));
  let ordered = $derived(enc ? enc.order.flatMap((id) => byId.get(id) ?? []) : []);
</script>

{#if roll}
  {#key roll.id}
    <div
      class={["dice-pop", { ok: landed && roll.ok === true, ko: landed && roll.ok === false }]}
      data-system={view?.system}
      data-ext={view?.extensions?.join(" ")}
      role="status"
    >
      <Die sides={roll.sides} value={roll.value} size={120} />
      <p class={{ hidden: !landed }}>{roll.text}</p>
    </div>
  {/key}
{/if}

{#if missing}
  <main class="home"><h1>Salon {code} introuvable</h1><p>Cette partie n'existe pas ou a été supprimée.</p><a href="/">Retour à l'accueil</a></main>
{:else}
  <main class="tv" data-system={view?.system} data-ext={view?.extensions?.join(" ")}>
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
              <span class="pc"><Avatar look={c.appearance} seed={c.id} gender={c.gender} size={36} /> {c.name}</span>
            {/each}
          </li>
        {:else}
          <li class="muted">En attente des joueurs…</li>
        {/each}
      </ul>
      {#if view?.journal.adventure}
        <h2>{view.journal.adventure}</h2>
        <p class="muted">{view.journal.epilogue ? "Aventure terminée" : view.journal.scene}</p>
      {/if}
      {#if showVoice}
        <h2>Voix du MJ</h2>
        <button class={["voice", { on: voiceOn }]} onclick={toggleVoice}>
          {voiceOn ? "🔊 Voix activée" : "🔇 Activer la voix"}
        </button>
        {#if voiceOn && !serverVoice && voices.length > 1}
          <select value={voiceName || voices[0]?.name} onchange={(e) => pickVoice(e.currentTarget.value)}>
            {#each voices as v (v.name)}<option value={v.name}>{v.name}</option>{/each}
          </select>
        {/if}
        {#if voiceOn && !serverVoice && voices.length === 0}
          <p class="muted">Aucune voix française sur cet appareil : le navigateur utilisera sa voix par défaut.</p>
        {/if}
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
        {#if lastNarration}<p class="narration">{lastNarration}</p>{/if}
        <MapView encounter={enc} grim={view?.system === "d100"} />
        <ol class="initiative">
          {#each ordered as t (t.id)}
            <li class={[t.team, { active: t.id === enc.active, down: t.down }]}>
              {#if t.team === "party"}<Avatar look={t.appearance} seed={t.id} gender={t.gender} size={28} />{/if}
              {t.name} <span class="muted">{t.summary ?? `${t.hp}/${t.hp_max} PV · CA ${t.ac}`}</span>
            </li>
          {/each}
        </ol>
      {:else if view?.story.length || view?.gm.busy}
        {#if enc?.winner}
          <div class="status">
            <strong>{enc.winner === "party" ? "Victoire du groupe !" : "Le groupe est vaincu."}</strong>
          </div>
        {/if}
        <div class="scene"><Story entries={view.story} busy={view.gm.busy} big newestFirst /></div>
      {:else if enc}
        <div class="status">
          <strong>{enc.winner === "party" ? "Victoire du groupe !" : "Le groupe est vaincu."}</strong>
        </div>
        <MapView encounter={enc} grim={view?.system === "d100"} />
      {:else if view && !view.journal.adventure}
        <div class="lobby">
          <h2>Bienvenue autour de la table</h2>
          <ol>
            <li class={{ done: view.players.length > 0 }}>
              Chaque joueur scanne le QR code avec son téléphone
              {#if view.players.length}<span class="muted"> · {view.players.length} connecté(s)</span>{/if}
            </li>
            <li class={{ done: view.players.length > 0 && view.players.every((p) => view?.characters.some((c) => c.player_id === p.id)) }}>
              Sur le téléphone, chacun crée son personnage ou en prend un prêt à jouer
            </li>
            <li>Quand tout le monde est prêt, choisissez une aventure</li>
          </ol>
          {#if view.gm.enabled}
            <div class="adventures">
              {#each adventures as a (a.id)}
                <button class="adventure" onclick={() => adventure(a.id)}>
                  <strong>{a.title}</strong>
                  <span>{a.pitch}</span>
                  <span class="muted">{a.players}</span>
                </button>
              {/each}
            </div>
          {:else}
            <p class="muted">Le MJ IA est désactivé sur ce serveur : seule l'embuscade de démo est disponible.</p>
          {/if}
        </div>
      {:else}
        <p class="muted big">Le maître du jeu prépare la scène…</p>
      {/if}
    </section>

    <section class="log">
      {#if enc && view}
        <BattleStats stats={view.battle_stats} title={enc.winner ? "Bilan du dernier combat" : "Statistiques du combat"} />
      {/if}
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
