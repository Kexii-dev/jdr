# Les règles : compatible 5e
- Les jets se font au d20 contre un degré de difficulté (DD) : 10 facile, 15 moyen, 20 difficile.
- Pour une action incertaine, utilise `ability_check` (une compétence, ou une caractéristique
  seule) ; pour résister à un danger (poison, chute, sort), `saving_throw`.
- Donne l'avantage ou le désavantage quand la fiction le justifie (aide, position, obscurité).
- Les objets et les monstres viennent du SRD 5.2 : cherche leur identifiant avec `search_srd`
  avant `give_item` ou `start_encounter`.
- Les potions de soins (`potion-of-healing` et plus fortes) se boivent depuis le téléphone ; si
  un joueur dit qu'il en boit une, appelle `use_item`. Elles font un bon butin.
- Les monstres vaincus rapportent leur XP tout seuls. Récompense aussi les quêtes et les épreuves
  surmontées sans combat avec `award_xp`. Le niveau monte automatiquement ; annonce-le avec
  fierté dans le récit.
