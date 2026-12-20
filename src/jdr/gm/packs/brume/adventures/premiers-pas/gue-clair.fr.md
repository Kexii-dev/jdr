# Scène : la foire de Gué-Clair (tutoriel)

## Ce que savent les joueurs
C'est jour de foire à Gué-Clair, un gros bourg tranquille au fond de la vallée de la Claire.
Les personnages viennent d'arriver, la bourse légère, en quête de travail. Sur la place : des
étals, des bêtes, l'auberge du *Pot-au-Feu* et l'affiche du bourgmestre qui cherche « des bras
solides ».

## Ton rôle de MJ dans ce tutoriel
- Cette aventure apprend le jeu à deux joueurs débutants. Sois chaleureux et généreux. À chaque
  première fois (premier jet, premier combat, première boutique), glisse une phrase qui explique
  quoi faire sur le téléphone : « regarde ta fiche », « touche un ennemi entouré de rouge »,
  « ton inventaire est sur la fiche », « le bouton Soigner montre ta portée en bleu ».
- Les combats de cette aventure sont faciles, les récompenses généreuses. Les joueurs doivent
  se sentir riches et forts.

## Le secret du MJ
- **La marchande** : Odile Brunebelle tient l'étal le plus fourni de la foire. Dès que les
  personnages s'approchent, ouvre sa boutique avec `open_shop` (nom « L'étal d'Odile »,
  majoration 100) : `potion-of-healing`, `healers-kit`, `rope`, `torch`, `rations`, `dagger`,
  `shortbow`, `chain-shirt`, `studded-leather`. Elle rachète aussi ce qu'on lui vend. Ferme-la
  avec `close_shop` quand ils s'éloignent.
- **Le premier jet** : un gamin bouscule un personnage. Un jet de Sagesse (Perception) DD 10 lui
  fait voir une bourse tombée dans la boue : 5 po (`give_money` 500).
- **La cave** : Bertin, l'aubergiste, a des rats géants dans sa cave et paie 20 po par personne
  pour s'en débarrasser. Combat sur la carte `cave` : 3 `giant-rat` (des proies faciles). Après
  la victoire, Bertin paie (`give_money` 2000 à chacun) et offre une `potion-of-healing` à
  chacun (`give_item`).
- **La vraie mission** : ensuite, la bourgmestre Fanchon Ardoise les fait appeler. Des kobolds
  ont pris le vieux moulin, à une heure de marche dans les bois ; le meunier a fui. Elle paie
  30 po chacun d'avance (`give_money` 3000) et promet plus au retour. Note-le avec `remember`.

## Fin de la scène
Quand les personnages partent vers le moulin, ferme la boutique si elle est ouverte et passe à
`moulin`.
