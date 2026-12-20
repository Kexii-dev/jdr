# JDR

Moteur de jeu de rôle multijoueur pour jouer dans un salon : le plateau
s'affiche sur la TV, chaque joueur utilise son téléphone, et une IA tient le
rôle de maître du jeu. Les règles de départ sont compatibles 5e (SRD 5.2).

Le projet en est au jalon **J0** : le socle technique (API FastAPI,
PostgreSQL, tests, CI). Le moteur de règles arrive aux jalons suivants.

## Lancer le projet

Avec Docker :

```sh
docker compose up --build
curl http://localhost:8000/health
```

En développement, avec [uv](https://docs.astral.sh/uv/) :

```sh
docker compose up -d db
uv sync
uv run uvicorn jdr.main:app --reload
```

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
