<script lang="ts">
  import type { ProgressOption, ProgressView } from "./types";

  let {
    progress,
    onBuy,
  }: {
    progress: ProgressView;
    onBuy: (option: ProgressOption) => void;
  } = $props();

  let picked = $state("");
  const id = (o: ProgressOption) => `${o.kind}:${o.key}`;
</script>

<section class="progress">
  <h3>Progression</h3>
  <p class="muted small">
    {progress.xp} XP à dépenser.
    {#if !progress.options.length && progress.next !== null}
      Le prochain progrès coûte {progress.next} XP.
    {/if}
  </p>
  {#each progress.options as o (id(o))}
    <div class="deal">
      <span>{o.label} <span class="muted small">({o.detail})</span></span>
      {#if picked === id(o)}
        <button class="primary" onclick={() => { onBuy(o); picked = ""; }}>Confirmer · {o.cost} XP</button>
      {:else}
        <button onclick={() => (picked = id(o))}>{o.cost} XP</button>
      {/if}
    </div>
  {/each}
</section>
