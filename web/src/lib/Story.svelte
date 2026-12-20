<script lang="ts">
  import type { StoryEntry } from "./types";

  let { entries, busy = false, big = false }: {
    entries: StoryEntry[];
    busy?: boolean;
    big?: boolean;
  } = $props();

  let box = $state<HTMLDivElement>();
  let latest = $derived(entries.map((e) => e.kind).lastIndexOf("gm"));
  $effect(() => {
    void entries.length;
    void busy;
    box?.scrollTo({ top: box.scrollHeight, behavior: "smooth" });
  });
</script>

<div class={["story", { large: big }]} bind:this={box}>
  {#each entries as e, i (i)}
    <p class={[e.kind, { latest: i === latest }]}>
      {#if e.kind === "player"}<strong>{e.who ?? "?"} :</strong> {e.text}
      {:else if e.kind === "whisper"}<em>En secret :</em> {e.text}
      {:else if e.kind === "scene"}— {e.text} —
      {:else}{e.text}{/if}
    </p>
  {:else}
    <p class="muted">Le récit commencera ici.</p>
  {/each}
  {#if busy}<p class="busy">Le maître du jeu réfléchit…</p>{/if}
</div>
