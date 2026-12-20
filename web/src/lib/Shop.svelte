<script lang="ts">
  import type { ShopView } from "./types";

  let {
    shop,
    purse,
    onDeal,
  }: {
    shop: ShopView;
    purse: string;
    onDeal: (action: "buy" | "sell", item: string) => void;
  } = $props();

  let mode = $state<"buy" | "sell">("buy");
  let lines = $derived(mode === "buy" ? shop.buy : shop.sell);
</script>

<section class="shop">
  <h3>🛒 {shop.name}</h3>
  <p class="muted small">Ta bourse : <strong>{purse}</strong></p>
  <div class="chips">
    <button class={{ on: mode === "buy" }} onclick={() => (mode = "buy")}>Acheter</button>
    <button class={{ on: mode === "sell" }} onclick={() => (mode = "sell")}>Vendre</button>
  </div>
  {#if !lines.length}
    <p class="muted small">{mode === "buy" ? "Plus rien en vente." : "Rien que le marchand veuille te prendre."}</p>
  {/if}
  {#each lines as line (line.id)}
    <div class="deal">
      <span>{line.label}</span>
      <button disabled={mode === "buy" && !line.affordable} onclick={() => onDeal(mode, line.id)}>
        {mode === "buy" ? "Acheter" : "Vendre"} · {line.price}
      </button>
    </div>
  {/each}
</section>
