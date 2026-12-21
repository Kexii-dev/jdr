<script lang="ts">
  // Carte de l'écran de table : grille 2D ou plateau 3D, au choix (retenu
  // par le navigateur). La 3D est chargée seulement quand on la demande, et
  // on revient en 2D si le navigateur ne sait pas faire de WebGL.
  import Grid from "./Grid.svelte";
  import type { EncounterView } from "./types";

  let { encounter, grim = false }: { encounter: EncounterView; grim?: boolean } = $props();

  const KEY = "jdr.board";
  const webgl = (() => {
    try {
      return !!document.createElement("canvas").getContext("webgl2");
    } catch {
      return false;
    }
  })();
  let mode = $state<"2d" | "3d">(webgl && localStorage.getItem(KEY) === "3d" ? "3d" : "2d");
  const board3d = () => import("./board3d/Board3D.svelte");

  function toggle() {
    mode = mode === "3d" ? "2d" : "3d";
    localStorage.setItem(KEY, mode);
  }
</script>

<div class="mapview">
  {#if mode === "3d"}
    {#await board3d()}
      <p class="muted loading">Chargement du plateau 3D…</p>
    {:then { default: Board3D }}
      <Board3D {encounter} {grim} />
    {:catch}
      <Grid {encounter} />
    {/await}
  {:else}
    <Grid {encounter} />
  {/if}
  {#if webgl}
    <button class="switch" onclick={toggle} title="Changer l'affichage de la carte">
      {mode === "3d" ? "Vue 2D" : "Vue 3D"}
    </button>
  {/if}
</div>

<style>
  .mapview {
    position: relative;
  }
  .switch {
    position: absolute;
    top: 8px;
    right: 8px;
    padding: 4px 10px;
    font-size: 0.9rem;
    opacity: 0.85;
  }
  .loading {
    padding: 2rem;
    text-align: center;
  }
</style>
