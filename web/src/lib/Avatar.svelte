<script lang="ts">
  import { portrait } from "./avatar";
  import type { Appearance } from "./types";

  let { look, seed, size = 48 }: { look: Appearance | null | undefined; seed: string; size?: number } =
    $props();
</script>

<img class="avatar" src={portrait(look, seed)} alt="" width={size} height={size} />

<style>
  .avatar {
    border-radius: 50%;
    flex: none;
    vertical-align: middle;
  }
</style>
