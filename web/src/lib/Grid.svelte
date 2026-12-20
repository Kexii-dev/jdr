<script lang="ts">
  import { portrait } from "./avatar";
  import sheet from "./tiles/tiny-dungeon.png";
  import type { EncounterView, Token } from "./types";

  interface Props {
    encounter: EncounterView;
    highlight?: string | null;
    onCell?: (x: number, y: number) => void;
    /** Cases où le joueur peut aller (surbrillance). */
    reach?: [number, number][];
    /** Combattants que le joueur peut attaquer (cliquables). */
    targets?: string[];
    onToken?: (id: string) => void;
    /** Portée de l'action en cours, teintée (rouge : attaque, bleu : soin). */
    zone?: [number, number][];
    zoneKind?: "attack" | "heal";
  }
  let {
    encounter,
    highlight = null,
    onCell,
    reach = [],
    targets = [],
    onToken,
    zone = [],
    zoneKind = "attack",
  }: Props = $props();
  let reachable = $derived(new Set(reach.map(([x, y]) => `${x},${y}`)));
  let inZone = $derived(new Set(zone.map(([x, y]) => `${x},${y}`)));

  // Tuiles « Tiny Dungeon » de Kenney (CC0) : une planche de 12 × 11 tuiles de 16 px.
  const TILE = 16;
  const COLS = 12;
  const cell = 40;
  const FLOORS = [48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 48, 42];
  // Murs : la face en briques ; le dessus (tuile sombre) quand un autre mur suit dessous.
  const WALL_FACE = 40;
  const WALL_TOP = 57;

  // Monstres du SRD vers les sprites de la planche (repli : brigand encapuchonné).
  const MONSTERS: [RegExp, number][] = [
    [/goblin|bandit|thug/, 112],
    [/orc|hobgoblin|cultist|zealot|bugbear/, 111],
    [/ooze|slime|jelly|pudding/, 108],
    [/ogre|troll|giant|cyclops|lurker/, 109],
    [/crab|scorpion/, 110],
    [/bat/, 120],
    [/ghost|specter|wraith|shadow/, 121],
    [/spider/, 122],
    [/rat/, 123],
    [/wolf|dog|jackal|hyena|boar/, 124],
    [/skeleton|zombie|ghoul|risen/, 100],
  ];
  // Décor (même planche). Portes et bannières s'accrochent au mur ; le reste pose sur le sol.
  const DECOR: Record<string, number> = {
    barrel: 82,
    crate: 63,
    shelf: 75,
    table: 72,
    stool: 73,
    anvil: 74,
    chest: 89,
    sack: 66,
    tombstone: 64,
    grave: 65,
    well: 31,
    fountain: 32,
    statue: 41,
    fence: 77,
    cart: 54,
    rocks: 42,
    door: 46,
    banner: 29,
  };
  const ON_WALL = new Set(["door", "banner"]);
  const sprite = (t: Token) => MONSTERS.find(([re]) => re.test(t.ref))?.[1] ?? 111;

  /** Petit hachage stable : les mêmes cases ont toujours les mêmes variantes de sol. */
  const noise = (x: number, y: number) => ((x * 73856093) ^ (y * 19349663)) >>> 0;

  let decor = $derived(new Map((encounter.decor ?? []).map((d) => [`${d.x},${d.y}`, d.kind])));
  // Le décor bloquant arrive dans les murs : on le dessine sur du sol, pas en briques.
  let walls = $derived(
    new Set(
      encounter.walls
        .map(([x, y]) => `${x},${y}`)
        .filter((k) => !decor.has(k) || ON_WALL.has(decor.get(k)!)),
    ),
  );
  let cells = $derived(
    Array.from({ length: encounter.width * encounter.height }, (_, i) => {
      const x = i % encounter.width;
      const y = Math.floor(i / encounter.width);
      const wall = walls.has(`${x},${y}`);
      const openBelow = y + 1 < encounter.height && !walls.has(`${x},${y + 1}`);
      const tile = wall ? (openBelow ? WALL_FACE : WALL_TOP) : FLOORS[noise(x, y) % FLOORS.length];
      const kind = decor.get(`${x},${y}`);
      return { x, y, wall, tile, prop: kind ? DECOR[kind] : undefined };
    }),
  );
  const view = (tile: number) =>
    `${(tile % COLS) * TILE} ${Math.floor(tile / COLS) * TILE} ${TILE} ${TILE}`;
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
    <svg x={c.x * cell} y={c.y * cell} width={cell} height={cell} viewBox={view(c.tile)}>
      <image href={sheet} width={TILE * COLS} height={TILE * 11} class="px" />
    </svg>
    {#if c.prop !== undefined}
      <svg x={c.x * cell} y={c.y * cell} width={cell} height={cell} viewBox={view(c.prop)}>
        <image href={sheet} width={TILE * COLS} height={TILE * 11} class="px" />
      </svg>
    {/if}
    <rect
      x={c.x * cell}
      y={c.y * cell}
      width={cell}
      height={cell}
      class={[
        "cell",
        {
          wall: c.wall,
          [`zone-${zoneKind}`]: inZone.has(`${c.x},${c.y}`),
          reach: reachable.has(`${c.x},${c.y}`),
        },
      ]}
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
        heal: zoneKind === "heal" && targets.includes(t.id),
      }]}
      onclick={() => targets.includes(t.id) && onToken?.(t.id)}
      role="presentation"
    >
      <circle r={cell * 0.42} class="ring" />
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
        <svg x={-cell * 0.4} y={-cell * 0.45} width={cell * 0.8} height={cell * 0.8} viewBox={view(sprite(t))}>
          <image href={sheet} width={TILE * COLS} height={TILE * 11} class={["px", { faded: t.down }]} />
        </svg>
        {#if t.name.match(/\d+$/)}
          <text x={cell * 0.3} y={-cell * 0.22} class="badge">{t.name.match(/\d+$/)?.[0]}</text>
        {/if}
      {/if}
      <rect
        x={-cell * 0.4}
        y={cell * 0.34}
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
    background: #1b1410;
    border-radius: 8px;
    touch-action: manipulation;
  }
  .px {
    image-rendering: pixelated;
    image-rendering: crisp-edges;
  }
  rect.cell {
    fill: transparent;
    stroke: #00000022;
    stroke-width: 1;
  }
  rect.cell.wall {
    stroke: none;
  }
  rect.zone-attack {
    fill: #d9583f40;
    stroke: #d9583f66;
  }
  rect.zone-heal {
    fill: #1e8fffa0;
    stroke: #7cc4ffcc;
  }
  rect.reach {
    fill: #7bd38955;
    stroke: #7bd389aa;
    cursor: pointer;
  }
  rect.reach:hover {
    fill: #7bd38999;
  }
  .token {
    pointer-events: none;
  }
  .token.target {
    pointer-events: auto;
    cursor: pointer;
  }
  .ring {
    stroke: #111;
    stroke-width: 2;
  }
  .party .ring {
    fill: #3f7fbf;
  }
  .enemies .ring {
    fill: #00000055;
    stroke: #b5432f;
    stroke-width: 2.5;
  }
  .down .ring {
    fill: #555;
  }
  .active .ring {
    stroke: #f2c14e;
    stroke-width: 4;
  }
  .mine .ring {
    stroke-dasharray: 4 2;
  }
  .target .ring {
    stroke: #ff8a73;
    stroke-width: 4;
    animation: pulse 1.2s infinite;
  }
  .target.heal .ring {
    stroke: #7cc4ff;
  }
  .faded {
    opacity: 0.4;
    filter: grayscale(1);
  }
  .badge {
    fill: white;
    font: bold 11px system-ui;
    text-anchor: middle;
    paint-order: stroke;
    stroke: #000;
    stroke-width: 3px;
  }
  rect.hp {
    fill: #7bd389;
    stroke: none;
  }
</style>
