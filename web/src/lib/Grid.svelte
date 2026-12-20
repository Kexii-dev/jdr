<script lang="ts">
  import type { EncounterView } from "./types";

  interface Props {
    encounter: EncounterView;
    highlight?: string | null;
    onCell?: (x: number, y: number) => void;
  }
  let { encounter, highlight = null, onCell }: Props = $props();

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
  {#each cells as c (`${c.x},${c.y}`)}
    <rect
      x={c.x * cell}
      y={c.y * cell}
      width={cell}
      height={cell}
      class={{ wall: c.wall, clickable: !!onCell && !c.wall }}
      onclick={() => !c.wall && onCell?.(c.x, c.y)}
      role="presentation"
    />
  {/each}
  {#each encounter.tokens.filter((t) => !t.dead) as t (t.id)}
    <g
      transform={`translate(${t.x * cell + cell / 2} ${t.y * cell + cell / 2})`}
      class={["token", t.team, { down: t.down, active: t.id === encounter.active, mine: t.id === highlight }]}
    >
      <circle r={cell * 0.4} />
      <text dy="0.35em">{t.name.slice(0, 1)}{t.name.match(/\d+$/)?.[0] ?? ""}</text>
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
  rect.clickable:hover {
    fill: #4d4436;
    cursor: pointer;
  }
  .token {
    pointer-events: none;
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
  rect.hp {
    fill: #7bd389;
    stroke: none;
  }
</style>
