<script lang="ts">
  import type { ShopView } from "./types";

  let {
    shop,
    purse,
    error = "",
    onDeal,
    onClose,
  }: {
    shop: ShopView;
    purse: string;
    error?: string;
    onDeal: (action: "buy" | "sell", item: string) => void;
    onClose: () => void;
  } = $props();

  let mode = $state<"buy" | "sell">("buy");
  let lines = $derived(mode === "buy" ? shop.buy : shop.sell);
</script>

<svelte:window onkeydown={(e) => { if (e.key === "Escape") onClose(); }} />

<div class="shop" role="dialog" aria-modal="true" aria-label={shop.name}>
  <div class="shop-head">
    <h2>🛒 {shop.name}</h2>
    <button class="close" aria-label="Fermer la boutique" onclick={onClose}>✕</button>
  </div>
  <p class="muted small">Ta bourse : <strong>{purse}</strong></p>
  <div class="chips">
    <button class={{ on: mode === "buy" }} onclick={() => (mode = "buy")}>Acheter</button>
    <button class={{ on: mode === "sell" }} onclick={() => (mode = "sell")}>Vendre</button>
  </div>
  {#if error}<p class="error">{error}</p>{/if}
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
  <button class="wide leave" onclick={onClose}>Quitter la boutique</button>
</div>
