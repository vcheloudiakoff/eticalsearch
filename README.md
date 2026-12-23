# Eticalsearch

Un moteur de recherche qui répond à « à qui appartient… ? » pour un média, une
entreprise, une marque ou un produit, et qui montre la chaîne de détention avec
ses sources.

- Aucune IA à l'exécution : comparaison de texte, parcours de graphe, règles lisibles.
- Aucun pistage, aucune publicité, aucune ressource tierce.
- Chaque information affichée porte sa source et sa date. Des faits, pas de note.
- « Aucun fait recensé » ne veut pas dire « rien à signaler ».

État : **étape 1 faite** (imports mdiplo et carte 2025, calcul des parts,
recherche tolérante, API et fiche). Étape 2 à venir.

## Essayer en local

```sh
docker compose up -d --build              # Elasticsearch + API et interface
docker compose run --rm imports tout      # télécharge (≈ 1 Go) et indexe les sources (≈ 4 min la 1re fois)
```

Puis ouvrir <http://localhost:8000>. Documentation de l'API :
<http://localhost:8000/api/docs>. Voir [docs/PLAN.md](docs/PLAN.md).

## Sources de données prévues

| Source | Licence | Étape |
|---|---|---|
| [Médias français : qui possède quoi ?](https://github.com/mdiplo/Medias_francais) (Le Monde diplomatique, Acrimed) | ODC-By 1.0 | 1 |
| [Arcom, base de transparence des médias](https://www.arcom.fr/nous-connaitre-notre-institution/regulation-europeenne-et-internationale/base-de-donnees-sur-la-transparence-des-medias) | aucune licence ouverte : reportée | — |
| [data.gouv.fr, carte v21.1 recopiée](https://www.data.gouv.fr/datasets/medias-francais-qui-possede-quoi) | ODC-By 1.0 | 1 |
| [Base Sirene](https://www.data.gouv.fr/datasets/base-sirene-des-entreprises-et-de-leurs-etablissements-siren-siret) (Insee), secteurs édition, presse, radio, télévision | Licence Ouverte 2.0 | 1 bis |
| [BODACC](https://www.data.gouv.fr/datasets/bodacc) (DILA), annonces des sociétés connues | Licence Ouverte 2.0 | 1 bis |
| Wikidata (P127, P749) | CC0 | 2 |
| Open Food Facts | ODbL 1.0 | 2 |
| Open Beauty Facts, Open Products Facts, Open Pet Food Facts (bases sœurs) | ODbL 1.0 | 2 |
| RappelConso | Licence Ouverte 2.0 | 2 |

## Ce qui est reproché à une entreprise

- **Recherche préréglée** « Que reproche-t-on à… ? », pour toute entité et ses
  détenteurs : `config/requetes/controverses.yaml`.
- **Articles** de sites qui l'autorisent (titre, chapô, lien), dans notre propre
  index : `config/articles.yaml`, [docs/autorisations.md](docs/autorisations.md).
- **Dossiers** relus à la main, pour les cas étudiés : qui reproche quoi, à qui
  exactement, avec quelle preuve, et la réponse de l'entreprise
  (`config/dossiers/`, [docs/dossiers.md](docs/dossiers.md)).

## Licences

- Code : [AGPL-3.0](LICENSE)
- Données : [ODbL 1.0](DATA_LICENSE.md), avec l'attribution de chaque source
