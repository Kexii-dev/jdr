<script lang="ts">
  import { ROLL_MS } from "./dice";

  // Un d20, ou deux d10 (dizaines et unités) pour un d100. Le dé roule en montrant
  // des faces au hasard, puis s'arrête sur `value`.
  let { sides, value, size }: { sides: 20 | 100; value: number; size: number } = $props();

  let shown = $state<number | null>(null);
  $effect(() => {
    const end = value;
    if (!ROLL_MS) {
      shown = end;
      return;
    }
    const face = () => (shown = 1 + Math.floor(Math.random() * sides));
    face();
    const flicker = setInterval(face, 80);
    const stop = setTimeout(() => {
      clearInterval(flicker);
      shown = end;
    }, ROLL_MS * 0.8);
    return () => {
      clearInterval(flicker);
      clearTimeout(stop);
    };
  });

  // Au d100, 100 se lit « 00 » et « 0 ».
  let faces = $derived.by(() => {
    const n = shown ?? value;
    if (sides === 20) return [String(n)];
    return [`${Math.floor(n / 10) % 10}0`, String(n % 10)];
  });
</script>

<span class="dice" style:--size={`${size}px`} style:--ms={`${ROLL_MS}ms`} aria-hidden="true">
  {#each faces as face, i (i)}
    <svg viewBox="0 0 100 100" class={["die", { second: i === 1 }]}>
      {#if sides === 20}
        <polygon class="body" points="50,3 91,26 91,74 50,97 9,74 9,26" />
        <path class="edge" d="M50 3 L23 67 L77 67 Z M9 26 L50 3 L91 26 L77 67 L50 97 L23 67 Z M9 26 L23 67 L9 74 M91 26 L77 67 L91 74" />
        <text x="50" y="57" font-size="27">{face}</text>
      {:else}
        <polygon class="body" points="50,3 95,46 95,58 50,97 5,58 5,46" />
        <path class="edge" d="M50 3 L22 57 L50 71 L78 57 Z M5 46 L22 57 L5 58 M95 46 L78 57 L95 58 M50 71 L50 97" />
        <text x="50" y="53" font-size="29">{face}</text>
      {/if}
    </svg>
  {/each}
</span>

<style>
  .dice { display: inline-flex; flex: none; gap: calc(var(--size) * 0.06); }
  .die { width: var(--size); height: var(--size); animation: tumble var(--ms) cubic-bezier(0.2, 0.7, 0.3, 1); }
  .second { animation-name: tumble-back; }
  .body { fill: var(--accent, #d9a441); stroke: #0008; stroke-width: 2; stroke-linejoin: round; }
  .edge { fill: none; stroke: #0005; stroke-width: 2; stroke-linejoin: round; }
  text { fill: #fff; stroke: #0009; stroke-width: 4; paint-order: stroke; font-weight: 800; text-anchor: middle; dominant-baseline: middle; font-family: system-ui, sans-serif; }
  @keyframes tumble {
    0% { transform: translate(-60%, -50%) rotate(-540deg) scale(0.6); }
    45% { transform: translate(12%, 8%) rotate(-150deg) scale(1.12); }
    80% { transform: translate(0, 0) rotate(0) scale(0.92); }
    90% { transform: scale(1.12); }
    100% { transform: none; }
  }
  @keyframes tumble-back {
    0% { transform: translate(60%, -50%) rotate(540deg) scale(0.6); }
    45% { transform: translate(-12%, 8%) rotate(150deg) scale(1.12); }
    80% { transform: translate(0, 0) rotate(0) scale(0.92); }
    90% { transform: scale(1.12); }
    100% { transform: none; }
  }
</style>
