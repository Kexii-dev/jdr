<script lang="ts">
  import Home from "./routes/Home.svelte";
  import Phone from "./routes/Phone.svelte";
  import Saves from "./routes/Saves.svelte";
  import Tv from "./routes/Tv.svelte";

  const [, kind, code] = location.pathname.split("/");
</script>

{#if kind === "tv" && code}
  <Tv code={code.toUpperCase()} />
{:else if kind === "p" && code}
  <Phone code={code.toUpperCase()} />
{:else if kind === "parties"}
  <Saves />
{:else}
  <Home />
{/if}
