<script lang="ts">
  import { portrait } from "./avatar";
  import type { EncounterView } from "./types";

  interface Props {
    encounter: EncounterView;
    highlight?: string | null;
    onCell?: (x: number, y: number) => void;
    /** Cases où le joueur peut aller (surbrillance). */
    reach?: [number, number][];
    /** Combattants que le joueur peut attaquer (cliquables). */
    targets?: string[];
    onToken?: (id: string) => void;
  }
  let { encounter, highlight = null, onCell, reach = [], targets = [], onToken }: Props = $props();
  let reachable = $derived(new Set(reach.map(([x, y]) => `${x},${y}`)));

  const cell = 40;
  let walls = $derived(new Set(encounter.walls.map(([x, y]) => `${x},${y}`)));
  let cells = $derived(
    Array.from({ length: encounter.width * encounter.height }, (_, i) => ({
      x: i % encounter.width,
      y: Math.floor(i / encounter.width),
      wall: walls.has(`${i % encounter.width},${Math.floor(i / encounter.width)}`),
    })),
  );
</script>

<svg
  viewBox={`0 0 ${encounter.width * cell} ${encounter.height * cell}`}
  class="grid"
  role="img"
  aria-label="Carte du combat"
>
  <defs>
    <clipPath id="token-clip"><circle r={cell * 0.36} /></clipPath>
  </defs>
  {#each cells as c (`${c.x},${c.y}`)}
    <rect
      x={c.x * cell}
      y={c.y * cell}
      width={cell}
      height={cell}
      class={{ wall: c.wall, reach: reachable.has(`${c.x},${c.y}`) }}
      onclick={() => reachable.has(`${c.x},${c.y}`) && onCell?.(c.x, c.y)}
      role="presentation"
    />
  {/each}
  {#each encounter.tokens.filter((t) => !t.dead) as t (t.id)}
    <g
      transform={`translate(${t.x * cell + cell / 2} ${t.y * cell + cell / 2})`}
      class={["token", t.team, {
        down: t.down,
        active: t.id === encounter.active,
        mine: t.id === highlight,
        target: targets.includes(t.id),
      }]}
      onclick={() => targets.includes(t.id) && onToken?.(t.id)}
      role="presentation"
    >
      <circle r={cell * 0.4} />
      {#if t.team === "party"}
        <image
          href={portrait(t.appearance, t.id)}
          x={-cell * 0.36}
          y={-cell * 0.36}
          width={cell * 0.72}
          height={cell * 0.72}
          clip-path="url(#token-clip)"
          class={{ faded: t.down }}
        />
      {:else}
        <text dy="0.35em">{t.name.slice(0, 1)}{t.name.match(/\d+$/)?.[0] ?? ""}</text>
      {/if}
      <rect
        x={-cell * 0.4}
        y={cell * 0.32}
        width={cell * 0.8 * Math.max(0, t.hp / t.hp_max)}
        height="4"
        class="hp"
      />
    </g>
  {/each}
</svg>

<style>
  .grid {
    width: 100%;
    height: auto;
    background: #2b2620;
    border-radius: 8px;
    touch-action: manipulation;
  }
  rect {
    fill: #3a332a;
    stroke: #4a4136;
    stroke-width: 1;
  }
  rect.wall {
    fill: #15120f;
  }
  rect.reach {
    fill: #44513a;
    cursor: pointer;
  }
  rect.reach:hover {
    fill: #56684a;
  }
  .token {
    pointer-events: none;
  }
  .token.target {
    pointer-events: auto;
    cursor: pointer;
  }
  .target circle {
    stroke: #ff8a73;
    stroke-width: 4;
    animation: pulse 1.2s infinite;
  }
  .token circle {
    stroke: #111;
    stroke-width: 2;
  }
  .party circle {
    fill: #3f7fbf;
  }
  .enemies circle {
    fill: #b5432f;
  }
  .down circle {
    fill: #555;
  }
  .active circle {
    stroke: #f2c14e;
    stroke-width: 4;
  }
  .mine circle {
    stroke-dasharray: 4 2;
  }
  text {
    fill: white;
    font: bold 14px system-ui;
    text-anchor: middle;
  }
  image.faded {
    opacity: 0.4;
    filter: grayscale(1);
  }
  rect.hp {
    fill: #7bd389;
    stroke: none;
  }
</style>
