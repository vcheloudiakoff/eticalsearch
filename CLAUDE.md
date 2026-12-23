# Eticalsearch — consignes pour l'agent

Lire avant toute action :
1. `docs/BRIEF.md` — le cahier des charges d'origine (règles non négociables).
2. `docs/PLAN.md` — le plan validé, l'arborescence, les décisions prises
   (§5) et ce qui reste à vérifier (§6). Le plan prime sur le brief quand
   il le précise (ex. sources récentes ajoutées dès l'étape 1).

## Décisions prises (ne pas rediscuter)

- Code : AGPL-3.0. Données publiées : ODbL 1.0 (`DATA_LICENSE.md`).
- Index : Elasticsearch, image Docker officielle (Elastic License 2.0 ;
  l'AGPL ne couvre que le code source). Décidé le 18/12/2026.
- mdiplo (déc. 2024) = ossature ; carte v21.1 via data.gouv.fr
  (fév. 2026) importée dès l'étape 1. Arcom (juil. 2025) **reportée**
  le 18/12/2026 faute de licence ouverte (PLAN §6). Aucune source
  n'en écrase une autre : les désaccords sont affichés.
- Pas d'étiquette « périmé » sèche : date de la source + message factuel.

## Façon de travailler

- Langue : français (code, commentaires, messages de commit, interface).
- Avancer étape par étape ; montrer le résultat de chaque étape et
  attendre la validation avant la suivante.
- Demander avant tout choix difficile à défaire (dépendance majeure,
  schéma d'index, publication, dépôt distant).
- Dire clairement ce qui n'a pas pu être vérifié.
- Aucune IA dans la recherche ni pour répondre en direct : la recherche et
  les fiches reposent sur des règles lisibles. L'IA est permise pour la
  collecte des données en amont (ex. Tesseract, reconnaissance de texte des
  PDF scannés), décidé par Vincent le 22/12/2026. Aucune ressource tierce
  chargée par l'interface.

## Commandes

```sh
docker compose up -d --build                # index + API/interface → http://localhost:8000
docker compose run --rm imports tout        # télécharger, fusionner, indexer (≈ 2 min)
docker compose run --rm imports tout --sans-sirene   # idem sans Sirene (≈ 10 s)
docker compose run --rm imports tout --sans-etablissements  # sans le stock des établissements Sirene (3 Go)
docker compose run --rm imports tout --sans-off --sans-obf  # sans Open Food Facts ni Open Beauty Facts (aussi --sans-opf, --sans-opff)
docker compose run --rm imports tout --sans-off    # sans Open Food Facts (1,6 Go)
docker compose run --rm imports tout --sans-agencebio --sans-epv --sans-ecolabel  # sans les listes d'engagements (≈ 10 Mo)
docker compose run --rm imports tout --sans-hve --sans-achats-responsables --sans-inclusion  # sans HVE, achats responsables, insertion et ESAT
docker compose run --rm imports verifier    # idem sans écrire l'index
docker compose run --rm imports proposer    # libellés à ajouter aux rapprochements

uv venv .venv && uv pip install --python .venv/bin/python -e '.[dev]'
.venv/bin/pytest                            # tests/test_index.py exige Elasticsearch
.venv/bin/python -m eticalsearch.graphe media:le-monde   # têtes de chaîne d'après data/normalise
.venv/bin/python -m eticalsearch.recherche "le figarro"   # recherche dans l'index
.venv/bin/python -m eticalsearch.admin      # empreinte du mot de passe admin → ADMIN_EMPREINTE dans .env
.venv/bin/python -m eticalsearch.banc       # banc d'essai du repli web → docs/banc-essai/resultats.md
```

Rapport du dernier import : `data/normalise/rapport.md` ; données fusionnées :
`data/normalise/fusion.json`.
