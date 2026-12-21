<script lang="ts">
  // Plateau 3D de l'écran de table (Three.js via Threlte). Chargé à la demande :
  // le téléphone ne télécharge jamais ce code.
  import { Canvas } from "@threlte/core";
  import { PCFSoftShadowMap } from "three";
  import type { EncounterView } from "../types";
  import Scene from "./Scene.svelte";

  let { encounter, grim = false }: { encounter: EncounterView; grim?: boolean } = $props();
  let top = $state(false);
</script>

<div class="board3d">
  <Canvas shadows={PCFSoftShadowMap} dpr={Math.min(window.devicePixelRatio, 2)}>
    <Scene {encounter} {grim} {top} />
  </Canvas>
  <button class="view" onclick={() => (top = !top)} title="Changer l'angle de la caméra">
    {top ? "Vue plongeante" : "Vue du dessus"}
  </button>
</div>

<style>
  .board3d {
    position: relative;
    width: 100%;
    aspect-ratio: 16 / 10;
    max-height: 72vh;
    border-radius: 8px;
    overflow: hidden;
    background: radial-gradient(ellipse at center, #2a1f18 0%, #0e0a08 80%);
  }
  .view {
    position: absolute;
    top: 8px;
    left: 8px;
    padding: 4px 10px;
    font-size: 0.9rem;
    opacity: 0.85;
  }
</style>
