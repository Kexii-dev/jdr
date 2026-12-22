<script lang="ts">
  import type { StoryEntry } from "./types";

  let { entries, busy = false, big = false, newestFirst = false }: {
    entries: StoryEntry[];
    busy?: boolean;
    big?: boolean;
    /** Le dernier message en haut : rien à faire défiler sur l'écran commun. */
    newestFirst?: boolean;
  } = $props();

  let box = $state<HTMLDivElement>();
  let latest = $derived(entries.map((e) => e.kind).lastIndexOf("gm"));
  let shown = $derived.by(() => {
    const all = entries.map((e, i) => ({ e, i }));
    return newestFirst ? all.reverse() : all;
  });
  $effect(() => {
    void entries.length;
    void busy;
    box?.scrollTo({ top: newestFirst ? 0 : box.scrollHeight, behavior: "smooth" });
  });
</script>

{#snippet thinking()}
  {#if busy}<p class="busy">Le maître du jeu réfléchit…</p>{/if}
{/snippet}

<div class={["story", { large: big }]} bind:this={box}>
  {#if newestFirst}{@render thinking()}{/if}
  {#each shown as { e, i } (i)}
    <p class={[e.kind, { latest: i === latest }]}>
      {#if e.kind === "player"}<strong>{e.who ?? "?"} :</strong> {e.text}
      {:else if e.kind === "whisper"}<em>En secret :</em> {e.text}
      {:else if e.kind === "scene"}— {e.text} —
      {:else}{e.text}{/if}
    </p>
  {:else}
    <p class="muted">Le récit commencera ici.</p>
  {/each}
  {#if !newestFirst}{@render thinking()}{/if}
</div>
