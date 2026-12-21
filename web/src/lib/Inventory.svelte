<script lang="ts">
  import type { InventoryItem, ItemAction } from "./types";

  let {
    items,
    purse,
    title = "Inventaire",
    empty = "Ton sac est vide.",
    onAct,
  }: {
    items: InventoryItem[];
    purse?: string;
    title?: string;
    empty?: string;
    onAct: (op: ItemAction["op"], item: string, target?: string) => void;
  } = $props();

  let open = $state("");
  let choosing = $state<ItemAction | null>(null);

  function toggle(id: string) {
    open = open === id ? "" : id;
    choosing = null;
  }

  function act(item: InventoryItem, a: ItemAction) {
    if (a.targets && a.targets.length > 1) {
      choosing = choosing?.op === a.op ? null : a;
      return;
    }
    onAct(a.op, item.id, a.targets?.[0]?.value);
    open = "";
    choosing = null;
  }

  function pick(item: InventoryItem, a: ItemAction, target: string) {
    onAct(a.op, item.id, target);
    open = "";
    choosing = null;
  }
</script>

<section class="inventory">
  <h3>{title}</h3>
  {#if purse}<p class="purse small">Bourse : {purse}</p>{/if}
  {#if !items.length}
    <p class="muted small">{empty}</p>
  {/if}
  {#each items as item (item.id)}
    <div class={["item", { open: open === item.id, usable: item.actions.some((a) => a.op === "use" || a.op === "heal" || a.op === "gadget"), broken: item.note === "En panne" }]}>
      <button class="row" onclick={() => toggle(item.id)}>
        <span class="name">
          {item.label}
          {#if item.quantity > 1}<span class="qty">×{item.quantity}</span>{/if}
          {#if item.equipped}<span class="badge">équipé</span>{/if}
        </span>
        {#if item.note}<span class="note">{item.note}</span>{/if}
      </button>
      {#if open === item.id}
        {#if item.actions.length}
          <div class="item-actions">
            {#each item.actions as a (a.op)}
              <button class={{ on: choosing?.op === a.op }} onclick={() => act(item, a)}>{a.label}</button>
            {/each}
          </div>
          {#if choosing && choosing.targets}
            <p class="muted small">{choosing.op === "give" ? "À qui ?" : choosing.op === "gadget" && !choosing.targets.some((t) => t.label === "Moi") ? "Sur qui ?" : "Pour qui ?"}</p>
            <div class="item-actions">
              {#each choosing.targets as t (t.value)}
                <button onclick={() => choosing && pick(item, choosing, t.value)}>{t.label}</button>
              {/each}
            </div>
          {/if}
        {:else}
          <p class="muted small">Rien à faire avec ceci pour l'instant.</p>
        {/if}
      {/if}
    </div>
  {/each}
</section>
