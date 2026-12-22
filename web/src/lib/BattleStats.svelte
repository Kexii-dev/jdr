<script lang="ts">
  import type { BattleStat } from "./types";

  let { stats, title }: { stats: BattleStat[]; title: string } = $props();

  // Une ligne par héros ; les ennemis, souvent nombreux, tiennent sur une seule.
  let rows = $derived.by(() => {
    const foes = stats.filter((s) => s.team === "enemies");
    const sum = (key: "attacks" | "hits" | "dealt" | "taken" | "healed") =>
      foes.reduce((n, s) => n + s[key], 0);
    const heroes = stats.filter((s) => s.team === "party");
    if (!foes.length) return heroes;
    return [
      ...heroes,
      {
        id: "enemies",
        name: "Ennemis",
        team: "enemies" as const,
        attacks: sum("attacks"),
        hits: sum("hits"),
        dealt: sum("dealt"),
        taken: sum("taken"),
        healed: sum("healed"),
      },
    ];
  });
</script>

{#if rows.length}
  <div class="battle-stats">
    <h2>{title}</h2>
    <table>
      <thead>
        <tr>
          <th scope="col"></th>
          <th scope="col" title="Coups qui touchent / coups portés">Touchés</th>
          <th scope="col">Infligés</th>
          <th scope="col">Reçus</th>
          <th scope="col">Soins</th>
        </tr>
      </thead>
      <tbody>
        {#each rows as r (r.id)}
          <tr class={r.team}>
            <th scope="row">{r.name}</th>
            <td>{r.hits}/{r.attacks}</td>
            <td>{r.dealt}</td>
            <td>{r.taken}</td>
            <td>{r.healed}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
{/if}
