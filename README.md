# JDR

Moteur de jeu de rôle multijoueur pour jouer dans un salon : le plateau
s'affiche sur la TV, chaque joueur utilise son téléphone, et une IA tient le
rôle de maître du jeu. Les règles de départ sont compatibles 5e (SRD 5.2).

Le projet en est au jalon **J4** : le salon. La TV affiche la grille, les
téléphones rejoignent par QR code et jouent leurs personnages. Le MJ IA
arrive au J5 ; en attendant, le bouton « Lancer l'embuscade » de la TV joue
le rôle du MJ.

## Architecture du noyau

- Tout changement d'une partie est un **événement** (`jdr.core.events`),
  ajouté à un journal en ajout seul (`jdr.core.store`, table `events`).
- L'**état** d'une partie n'est jamais stocké : il se reconstruit en
  rejouant le journal (`jdr.core.state.replay`).
- Les **dés** sont tirés d'un générateur à graine (`jdr.core.dice`) : même
  graine, mêmes tirages. Le résultat est enregistré dans l'événement, donc
  un replay ne relance jamais les dés.
- Les **commandes** (`jdr.core.game.GameService`) valident, produisent les
  événements et les enregistrent ; une écriture concurrente est refusée.

## Système 5e (`jdr.rules.dnd5e`)

- Les **données** du SRD 5.2.1 (classes, espèces, historiques, armes,
  armures, équipement, sorts, monstres) sont des fichiers JSON dans
  `src/jdr/rules/dnd5e/data/srd52/`, générés par `scripts/import_srd.py`.
- Le système déclare ses **événements** (`CharacterCreated`, `ItemGiven`,
  `CheckMade`…) et ses **réducteurs** ; le noyau n'en sait rien.
- Les **commandes** (`Dnd5e`) valident les choix du joueur : tableau
  standard ou achat de points, bonus d'historique, compétences de classe.
- Les noms s'affichent en français via `locales/fr.json`, avec repli sur le
  nom anglais du SRD.

## Salon (`jdr.server`, `web/`)

- `POST /api/games` crée un salon ; son code de 6 lettres est aussi
  l'identifiant de la partie. La TV affiche un QR code vers `/p/<code>`.
- `POST /api/games/<code>/join` donne au téléphone un jeton d'appareil signé,
  gardé dans le navigateur : il se reconnecte seul après une mise en veille.
- `/ws/<code>` diffuse après chaque changement une vue publique à la TV et
  une vue privée à chaque téléphone ; les téléphones y envoient leurs actions.
- Le téléphone n'a pas d'écran codé en dur : il affiche les sections et les
  actions décrites par le système de règles (`jdr.rules.dnd5e.views`).

- **Parties enregistrées** (`/parties`, lien sur l'accueil) : `GET /api/games`
  liste les parties, la dernière jouée d'abord ; `DELETE /api/games/<code>` en
  efface une pour de bon, arrête son MJ et prévient les écrans ouverts. Comme
  le reste du salon, c'est ouvert à tous ceux qui accèdent au serveur.

### Confort de jeu

- **Fiche expliquée** : chaque caractéristique, compétence, PV, CA… porte une
  explication (`dnd5e.help.*` dans `locales/fr.json`) ; on la lit en touchant
  la ligne sur le téléphone.
- **Guide du débutant** : six écrans affichés à la première connexion, puis
  via le bouton « ? ».
- **Personnalisation** : les prétirés existent dès l'ouverture du salon ; en
  prenant le sien, chaque joueur choisit femme ou homme, un nom (ou un nom
  proposé) et un visage, modifiables ensuite depuis la fiche (événement
  `identity_set`). Classe, espèce et récit du MJ s'accordent au genre.
- **Création libre** : chaque joueur peut créer son personnage étape par étape
  (5e : classe, espèce, historique, valeurs, compétences ; d100 : vocation,
  origine, caractéristiques), avec des réglages conseillés à chaque choix. Le
  système décrit ses choix dans un format commun (`jdr.rules.creation`,
  `GET /api/systems/<id>/creation`) et valide le résultat (action `create`).
  Avant l'aventure, on peut rendre son personnage. Les prétirés que personne
  n'a pris ne participent ni au récit ni aux combats. Six personnages au plus.
- **Portraits** : chaque joueur compose le portrait de son personnage
  (DiceBear, style Lorelei, CC0). Le serveur ne garde que les choix
  (événement `appearance_set`, validé par `jdr.core.appearance`).
- **Voix du MJ** : le serveur fabrique la voix avec Piper (hors ligne, voix
  `fr_FR-tom-medium`, téléchargée par le Dockerfile dans `voices/`) et la TV
  la joue (`POST /api/tts`). Sans voix installée, la TV essaie la synthèse de
  son navigateur. Bouton « Activer la voix » : les navigateurs exigent un clic
  avant de jouer du son. Hors Docker :
  `uv run python -m piper_tts.download_voices fr_FR-tom-medium --data-dir voices`.
- **Dictée** : le téléphone propose 🎤 quand le navigateur sait dicter. Il
  faut une page en https (voir ci-dessous) ; sinon le micro du clavier fait
  l'affaire.

- **Cartes** : la grille est dessinée avec les tuiles « Tiny Dungeon » de
  Kenney (CC0, `web/src/lib/tiles/`) : sol, murs en briques, sprites des
  monstres choisis d'après leur identifiant SRD (`ref` du pion).

- **Plateau 3D (prototype)** : le bouton « Vue 3D » de l'écran de table
  redessine la carte en 3D (Three.js via Threlte, `web/src/lib/board3d/`) :
  sol, murs et décor en modèles KayKit (CC0, `web/public/assets/models/kaykit/`,
  correspondances dans `board3d/models.ts`), le reste du décor et les monstres
  en figurines de carton, héros en figurines KayKit animées choisies d'après
  leur classe ou vocation (champ `figure` des pions), avec leur portrait en
  médaillon, squelettes, brigands et cultistes en figurines aussi, barre de PV, anneau du combattant actif, animations déduites de deux vues
  successives (`board3d/cues.ts` : marche case par case, attaque, coup reçu
  avec chiffre flottant, soin, chute), torches murales qui vacillent, brouillard, caméra qui suit
  l'action sur les grandes cartes, bouton « Vue du dessus », ombres coupées si
  la machine peine, ambiance sombre en
  d100. Le choix est retenu par le navigateur ; sans WebGL, la grille 2D
  reste seule. Le code 3D n'est chargé qu'à la demande : le téléphone ne le
  télécharge jamais.

### https sur le réseau local

La dictée du navigateur n'existe que sur une page sécurisée. Avec
`JDR_HTTPS_PORT` (8443 dans `docker-compose.yml`), le serveur écoute aussi en
https avec un certificat local auto-signé, créé au premier démarrage et gardé
dans le volume `certs`. Le QR code de la TV envoie alors les téléphones sur
l'adresse https ; chaque téléphone affiche un avertissement la première fois,
à accepter (« Paramètres avancés » puis « Continuer »).

Pour que le certificat porte l'adresse du PC, mettez son IP Wi-Fi dans `.env` :
`JDR_HTTPS_HOST=192.168.1.20`. Lancement hors Docker : `uv run python -m jdr.serve`.

## Combat (`jdr.rules.dnd5e.combat`)

- Grille de cases de 5 pieds, diagonales à 5 pieds, murs.
- Initiative, tours et rounds ; action (attaque, foncer, esquiver, se
  désengager), déplacement case par case.
- Attaques au contact, à distance et lancées : avantage et désavantage,
  portée longue, coups critiques, attaques d'opportunité.
- PV, inconscience, jets de sauvegarde contre la mort, dégâts massifs ; les
  PV sont reportés sur la fiche à la fin de la rencontre.
- Les monstres jouent seuls avec une IA à base de règles (`combat/ai.py`).

Magicien, ensorceleur, occultiste et druide ont un sort mineur d'attaque. Pas
encore gérés : les autres sorts offensifs, la rage, l'attaque sournoise, les créatures
de grande taille sur plusieurs cases, les terrains difficiles.

Pas encore gérés hors combat : les dons et les sorts connus. La plupart
des traits d'espèce (vision dans le noir, résistances) passent par le MJ.

## Démos

```sh
uv run python -m jdr.demo              # J2 : deux personnages, jets, inventaire
uv run python -m jdr.demo --postgres   # idem, journal dans PostgreSQL
uv run python -m jdr.demo --journal    # J1 : replay du journal et des dés
uv run python -m jdr.demo_combat       # J3 : 2 personnages contre 3 gobelins
uv run python -m jdr.demo_combat --jouer   # idem, en jouant les personnages
```

Pour régénérer les données du SRD :

```sh
npm pack @opencharacter/5e-srd-5.2 && tar xzf opencharacter-5e-srd-5.2-*.tgz
uv run python scripts/import_srd.py package src/jdr/rules/dnd5e/data/srd52
```

## MJ IA (`jdr.gm`)

Claude, via l'API Anthropic, raconte et arbitre ; il ne détient jamais l'état.

- À chaque tour, il reçoit un prompt en couches : consignes fixes du MJ
  (`gm/prompts/fr/system.md`), trame de la scène (mise en cache), puis l'état
  de la partie et le récit récent relus dans le journal d'événements.
- Il n'agit que par des outils (`gm/tools.py`) : `narrate`, `whisper`,
  `ability_check`, `saving_throw`, `roll_dice`, `give_item`, `remove_item`,
  `search_srd`, `start_encounter`. Chacun appelle une commande du moteur, qui
  valide ou refuse ; un refus revient au modèle, qui corrige.
- En combat, Claude choisit la tactique de chaque monstre (cible, case,
  attaque) ; le moteur vérifie le plan et, s'il est impossible, joue le
  monstre avec l'IA à règles simples.
- Hors combat, les joueurs écrivent sur leur téléphone ce que font leurs
  personnages. Les textes envoyés au modèle sont dans `gm/prompts/<langue>/`.
- Aventures en données (`gm/packs/<univers>/`) : lore de l'univers, scènes,
  cartes de combat et trame de chaque scène en Markdown par langue. Le MJ passe
  d'une scène à l'autre (`change_scene`) et termine l'aventure (`end_adventure`).
  Aventure fournie : « Le sel de Brumeval » (3 scènes), à lancer depuis la TV.
- Mémoire de campagne : à chaque fin de scène, le MJ en écrit le résumé ; il
  note aussi les faits à retenir (`remember`). Le prompt ne garde en détail que
  la scène en cours et résume les précédentes. Le journal s'affiche sur la TV
  et les téléphones.

Identifiants : `ant auth login` (ou la variable `ANTHROPIC_API_KEY`, seule
possibilité dans Docker). Réglages : `JDR_GM=off` pour désactiver le MJ IA,
`JDR_GM_MODEL` (par défaut `claude-opus-5-5`), `JDR_GM_EFFORT` (`medium`),
`JDR_GM_TACTICS_MODEL` (`claude-haiku-5-5`) pour les monstres de la 5e,
`JDR_GM_TACTICS=false` pour garder leur IA à règles. Si Claude refuse une
réponse du MJ, l'API la rejoue sur un autre modèle (`fallbacks`).

Coût : après chaque tour du MJ ou d'un monstre, le serveur écrit dans ses logs
les tokens utilisés, le montant estimé et le total depuis le démarrage
(`gm/usage.py`). La facture de la console Anthropic fait foi.

## Lancer le projet

Avec Docker :

```sh
docker compose up --build
```

Puis ouvre `http://<ip-du-laptop>:8000` sur l'écran principal (pas
`localhost`, sinon le QR code renvoie les téléphones vers eux-mêmes), crée un
salon et scanne le QR code avec les téléphones, connectés au même Wi-Fi.

En développement, avec [uv](https://docs.astral.sh/uv/) et Node 22 :

```sh
docker compose up -d db
uv sync
uv run uvicorn jdr.main:app --reload --host 0.0.0.0   # API sur :8000
cd web && npm ci && npm run dev                         # écrans sur :5173
```

Sans base de données : `JDR_STORE=memory uv run uvicorn jdr.main:app`.
Pour que FastAPI serve les écrans lui-même : `cd web && npm run build`.

## Vérifier le code

```sh
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest
```

Le test qui touche à PostgreSQL ne tourne que si `JDR_DATABASE_URL` est
définie, par exemple `postgresql://jdr:jdr@localhost:5432/jdr`.

## Langues

Le jeu est en français. Tous les textes destinés aux joueurs passent par
`jdr.i18n.t()` et vivent dans `src/jdr/locales/<langue>.json` : ajouter une
langue revient à ajouter un fichier.

## Licence

Le code est sous [AGPL-3.0](LICENSE). Les données issues du SRD 5.2 restent
sous CC-BY-4.0 ; voir [NOTICE](NOTICE).
