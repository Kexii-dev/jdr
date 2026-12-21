import { svelte } from "@sveltejs/vite-plugin-svelte";
import { defineConfig } from "vite";

// En développement, Vite relaie l'API et le WebSocket vers FastAPI (port 8000).
// La build part dans src/jdr/static, que FastAPI sert tel quel.
export default defineConfig({
  plugins: [svelte()],
  // Three.js (plateau 3D, chargé à la demande) pèse à lui seul environ 800 Ko.
  build: { outDir: "../src/jdr/static", emptyOutDir: true, chunkSizeWarningLimit: 900 },
  server: {
    host: true,
    proxy: {
      "/api": "http://localhost:8000",
      "/ws": { target: "ws://localhost:8000", ws: true },
    },
  },
});
