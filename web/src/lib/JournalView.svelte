<script lang="ts">
  import type { Journal } from "./types";

  let { journal, open = false }: { journal: Journal; open?: boolean } = $props();
</script>

{#if journal.adventure}
  <details class="journal" {open}>
    <summary>Journal de campagne · {journal.adventure}</summary>
    {#each journal.scenes as s, i (i)}
      <h4>{s.title}</h4>
      <p>{s.summary}</p>
    {/each}
    {#if journal.scene && !journal.epilogue}<h4>En cours : {journal.scene}</h4>{/if}
    {#if journal.notes.length}
      <h4>À retenir</h4>
      <ul>{#each journal.notes as n, i (i)}<li>{n}</li>{/each}</ul>
    {/if}
    {#if journal.epilogue}<h4>Épilogue</h4><p>{journal.epilogue}</p>{/if}
  </details>
{/if}
