<script lang="ts">
  import { portrait } from "./avatar";
  import type { Appearance, Gender } from "./types";

  interface Props {
    look: Appearance | null | undefined;
    seed: string;
    gender?: Gender | null;
    size?: number;
  }
  let { look, seed, gender, size = 48 }: Props = $props();
</script>

<img class="avatar" src={portrait(look, seed, gender)} alt="" width={size} height={size} />

<style>
  .avatar {
    border-radius: 50%;
    flex: none;
    vertical-align: middle;
  }
</style>
