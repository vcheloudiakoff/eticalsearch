# Modèle de données

Code : `eticalsearch/modele.py`. Index : `eticalsearch/index.py`.

## Les quatre objets

| Objet | Champs | Remarques |
|---|---|---|
| **Entite** | `id`, `nom`, `genre`, `alias`, `identifiants` (qid, siren, lei, ean), `attributs` (par source), `sources` | `id` = `<genre>:<slug du nom>`, ex. `media:le-monde` : stable d'un import à l'autre. `genre` ∈ media, organisation, personne, marque, produit. |
| **Lien** | `id`, `de`, `vers`, `nature`, `part_min`, `part_max`, `qualificatif`, `valeur_brute`, `date`, `source`, `ids_source` | « `de` détient ou contrôle `vers` ». `nature` ∈ capital, controle, participation, marque. |
| **Fait** | `id`, `entite`, `theme`, `nature`, `date`, `texte`, `source`, `references` | Affirmation conservée telle quelle. `references` = entités que le texte désigne, d'après `config/rapprochements.yaml`. |
| **Source** | `id`, `nom`, `producteur`, `url`, `licence`, `licence_url`, `attribution`, `date_donnees`, `date_consultation`, `version`, `url_telechargement`, `note` | `date_donnees` = date de la version des données ; `date_consultation` = date du téléchargement. |

## La part : un intervalle, jamais une valeur inventée

| Dans la source (mdiplo) | `nature` | `[part_min, part_max]` |
|---|---|---|
| égal à 40 % | capital | [40, 40] |
| supérieur à 50 % | capital | [50, 100] |
| inférieur à 50 % | capital | [0, 50] |
| contrôle | controle | [None, None] : « part non chiffrée » |
| participe | participation | [None, None] : « part non chiffrée » |

Un qualificatif inconnu arrête l'import au lieu d'être deviné. Le texte
d'origine reste dans `qualificatif` et `valeur_brute`.

## Ce que chaque source apporte

- **mdiplo** (déc. 2024) : entités (médias, organisations, personnes) et
  liens avec pourcentages. Les liens n'ont pas de date propre : ils prennent la
  date du commit importé (`2024-12-17`). Les colonnes descriptives (type,
  périodicité, échelle, prix, disparu, classements Challenges/Forbes) sont
  gardées dans `attributs.mdiplo`, sans interprétation.
- **carte 2025** (data.gouv.fr, fév. 2026) : pour chaque média, un **fait**
  `proprietaire_final` avec le texte exact de la source. Ce n'est pas un lien :
  la source ne donne ni chaîne ni pourcentage. Les libellés sont rapprochés des
  entités mdiplo uniquement par `config/rapprochements.yaml`. Les médias
  absents de mdiplo deviennent des entités dont la seule source est
  `carte2025`.
- **Arcom** : reporté (pas de licence ouverte, voir `docs/PLAN.md` §6).

Aucune source n'écrase une autre : une entité garde la liste de ses sources,
les liens mdiplo restent intacts, et la carte 2025 n'ajoute que des faits.
La comparaison (désaccords affichés sur la fiche) est faite au point 4.

## Rapprochements

`config/rapprochements.yaml`, relu à la main. Tout libellé de la carte 2025
doit y figurer, sinon l'import s'arrête. `imports proposer` liste les
libellés manquants avec une proposition (nom identique après normalisation)
à relire avant de la recopier.

Pour un propriétaire, on liste le ou les **propriétaires finaux** désignés,
pas les intermédiaires entre parenthèses (« Vivendi (Vincent Bolloré) » →
Vincent Bolloré). Quand la granularité diffère (« Famille Lagardère » dans la
carte, « Arnaud Lagardère » dans mdiplo), on ne rapproche pas : la liste
reste vide et le libellé est affiché tel quel.

## Index Elasticsearch

Index `entites`, `liens`, `faits`, `sources`, derrière des alias. Chaque
import remplit des index neufs datés, puis bascule tous les alias en une
seule opération : en cas d'échec, rien ne change ; rejouer un import ne
laisse pas de restes. Mappings stricts (`dynamic: strict`) : un champ
inattendu fait échouer l'import.

Analyse des noms (`nom`, `alias`) :
- `nom` : analyseur `pliage` (élisions françaises, minuscules, sans accents),
  sans racinisation, pour la recherche floue ;
- `nom.fr` : même chose plus racinisation légère du français ;
- `nom.exact` : mot-clé normalisé (minuscules, sans accents).

La recherche elle-même (point 3) pourra encore modifier ces réglages : les
imports étant rejouables, changer un mapping coûte une ré-importation.
