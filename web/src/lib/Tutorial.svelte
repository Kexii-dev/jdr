<script lang="ts">
  // Petit guide pour les joueurs qui découvrent le jeu de rôle.
  let { onClose }: { onClose: () => void } = $props();

  const steps = [
    {
      icon: "🎭",
      title: "Bienvenue à la table",
      text: "Un jeu de rôle, c'est une histoire que l'on raconte ensemble. Le maître du jeu (ici, une IA) décrit le monde sur la TV. Toi, tu décides de ce que fait ton personnage, depuis ce téléphone.",
    },
    {
      icon: "💬",
      title: "Dis ce que tu fais",
      text: "Pas besoin de connaître les règles. Écris (ou dicte) simplement ton action : « Je fouille le chariot », « Je demande au berger s'il a vu quelqu'un ». Le maître du jeu s'occupe du reste.",
    },
    {
      icon: "🎲",
      title: "Les jets de dés",
      text: "Quand le résultat est incertain, le maître du jeu lance un dé à 20 faces pour toi et ajoute un bonus tiré de ta fiche. S'il atteint la difficulté, c'est une réussite. Le jet s'affiche en grand sur la TV.",
    },
    {
      icon: "🛡",
      title: "Ta fiche",
      text: "L'onglet Fiche montre ce que ton personnage sait faire. Touche n'importe quelle ligne (Force, CA, Discrétion…) pour savoir à quoi elle sert. Tu peux aussi y changer son portrait.",
    },
    {
      icon: "⚔",
      title: "Le combat",
      text: "On joue chacun son tour. Quand c'est le tien, le téléphone vibre. Touche une case verte pour te déplacer, puis un ennemi entouré de rouge pour l'attaquer, puis « Finir le tour ». À 0 point de vie, ton personnage tombe : tes amis peuvent encore le sauver.",
    },
    {
      icon: "📖",
      title: "Le journal",
      text: "L'onglet Journal résume les scènes déjà jouées et ce qu'il faut retenir. Pratique pour reprendre la partie un autre soir. Tu peux revoir ce guide à tout moment avec le bouton « ? ».",
    },
  ];
  let i = $state(0);
  let s = $derived(steps[i]);
</script>

<div class="tuto" role="dialog" aria-modal="true" aria-label="Guide du débutant">
  <div class="tuto-card">
    <p class="icon">{s.icon}</p>
    <h2>{s.title}</h2>
    <p>{s.text}</p>
    <div class="dots">
      {#each steps as _, j (j)}<span class={{ on: j === i }}></span>{/each}
    </div>
    <div class="buttons">
      {#if i > 0}
        <button class="ghost" onclick={() => i--}>Précédent</button>
      {:else}
        <button class="ghost" onclick={onClose}>Passer</button>
      {/if}
      {#if i < steps.length - 1}
        <button onclick={() => i++}>Suivant</button>
      {:else}
        <button onclick={onClose}>C'est parti !</button>
      {/if}
    </div>
  </div>
</div>

<style>
  .tuto { position: fixed; inset: 0; background: #000b; display: flex; align-items: center; justify-content: center; z-index: 20; padding: 1rem; }
  .tuto-card { background: var(--panel); border: 1px solid var(--accent); border-radius: 14px; padding: 1.5rem; max-width: 420px; text-align: center; }
  .icon { font-size: 3rem; margin: 0; }
  .tuto-card p { line-height: 1.5; }
  .dots { display: flex; gap: 0.4rem; justify-content: center; margin: 1rem 0; }
  .dots span { width: 8px; height: 8px; border-radius: 50%; background: #4a4136; }
  .dots span.on { background: var(--accent); }
  .buttons { display: flex; gap: 0.5rem; justify-content: space-between; }
  .buttons button { flex: 1; }
  .ghost { background: #2a231c; color: var(--text); }
</style>
