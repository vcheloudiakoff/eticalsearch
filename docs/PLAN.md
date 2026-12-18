# Plan de mise en place — proposition du 18 décembre 2026

Ce document est la première livraison attendue : le plan et l'arborescence.
Rien n'est codé tant qu'il n'est pas validé.

## 1. Ce que j'ai constaté sur la base mdiplo (vérifié le 18/12/2026)

- Dépôt `mdiplo/Medias_francais`, branche `master`, dernier envoi le **17/12/2024**.
  Licence ODC-By confirmée dans `LICENSE.txt` (GitHub ne la reconnaît pas
  automatiquement, d'où « NOASSERTION » dans son API).
- 7 fichiers TSV : `medias`, `organisations`, `personnes` (les entités) et
  `organisation-media`, `organisation-organisation`, `personne-media`,
  `personne-organisation` (les liens).
- **Les entités sont désignées par leur nom**, pas par un identifiant :
  le rapprochement se fera sur le nom exact à l'intérieur de cette base,
  puis par identifiants (QID, SIREN) pour les autres sources.
- Colonnes d'un lien : `id, origine, qualificatif, valeur, cible[, commentaire]`.
  Qualificatifs rencontrés : `égal à` (282), `contrôle` (22), `participe` (5),
  `supérieur à` (4), `inférieur à` (1).
- **Les liens n'ont ni date ni source propres.** La seule date disponible est
  celle de la version du jeu de données.

Conséquences sur le calcul et l'affichage (à valider, voir §5) :

| Qualificatif | Part stockée | Effet sur la part indirecte |
|---|---|---|
| `égal à 40 %` | `[40, 40]` | produit normal |
| `supérieur à 50 %` | `[50, 100]` | on propage un intervalle min–max |
| `inférieur à 10 %` | `[0, 10]` | idem |
| `contrôle` | inconnue | maillon affiché « contrôle, part non chiffrée » ; la part indirecte devient « non chiffrable », jamais 100 % par défaut |
| `participe` | inconnue | « participation, part non chiffrée » |

La part indirecte est donc un **intervalle** (ex. « entre 25 % et 50 % ») ou
« non chiffrable », produit des bornes et plafonné à 100 % à chaque étage.
Quand plusieurs chemins mènent à la même tête de chaîne, on affiche chaque
chemin séparément plutôt que de les additionner (une somme supposerait que
les chemins sont disjoints, ce que la base ne garantit pas).

## 2. Architecture

```
                 ┌────────────── imports (Python, rejouables) ──────────────┐
 TSV mdiplo ───► │ télécharger → normaliser → rapprocher → écrire l'index  │
 Wikidata ─────► │  (une source = un module ; chaque exécution est datée)  │
 OFF, Rappel ──► └──────────────────────────┬──────────────────────────────┘
                                            ▼
                                     Elasticsearch
                       (index entites, liens, faits, sources)
                                            ▲
 téléphone ──► interface statique ──► API (FastAPI) ──► graphe : chaînes, parts
                                            │
                                            └──► repli web : modèles YAML × moteurs
```

- **Elasticsearch** sert la recherche tolérante (analyseur français,
  `asciifolding`, recherche floue, alias en champ multivalué). Le parcours
  de graphe se fait dans l'API, en Python, sur les liens chargés : la base
  tient en mémoire (quelques centaines de liens à l'étape 1, quelques
  dizaines de milliers attendus après Wikidata).
- **API** minimale, en lecture seule : `GET /recherche?q=`, `GET /entite/{id}`,
  `GET /repli?q=&intention=`.
- **Interface** : HTML + CSS + un peu de JS sans dépendance externe, servie
  par le même conteneur que l'API (pas de CDN, pas de police distante).
- **Docker Compose** : `elasticsearch`, `api`, et un service `imports`
  lancé à la demande (`docker compose run --rm imports mdiplo`).

## 3. Arborescence proposée

```
eticalsearch/
├── README.md
├── LICENSE                     # licence du code (à choisir, §5)
├── DATA_LICENSE.md             # licence des données publiées + attributions
├── compose.yaml
├── .env.example                # clés d'API des moteurs (facultatives)
├── docs/
│   ├── PLAN.md                 # ce document
│   ├── modele-de-donnees.md
│   └── banc-essai/             # résultats et recommandation (étape 3)
├── config/
│   ├── sources.yaml            # sources, licences, URL, fréquence d'import
│   ├── peremption.yaml         # seuils « maillon périmé » par source
│   └── requetes/               # un modèle de requête par intention
│       ├── propriete.yaml
│       ├── origine.yaml
│       ├── sanctions.yaml
│       ├── social.yaml
│       └── environnement.yaml
├── eticalsearch/               # paquet Python commun
│   ├── modele.py               # Entite, Lien, Fait, Source (dataclasses)
│   ├── normalisation.py        # accents, casse, alias
│   ├── graphe.py               # chaînes, têtes de chaîne, parts en intervalle
│   ├── index.py                # mappings et écriture Elasticsearch
│   ├── imports/
│   │   ├── mdiplo.py           # étape 1
│   │   ├── wikidata.py         # étape 2
│   │   ├── openfoodfacts.py    # étape 2
│   │   └── rappelconso.py      # étape 2
│   ├── api/
│   │   └── app.py
│   └── repli/                  # étape 3
│       ├── modeles.py          # lecture des YAML, construction des requêtes
│       └── moteurs/
│           ├── base.py         # interface unique Moteur.chercher(requete) → [Resultat]
│           ├── qwant.py
│           ├── mojeek.py
│           ├── brave.py
│           └── duckduckgo.py   # (un futur maison.py s'ajoute ici, rien d'autre ne change)
├── web/                        # interface statique
│   ├── index.html
│   ├── fiche.html
│   ├── style.css
│   └── app.js
├── banc/                       # étape 3
│   ├── entites.yaml            # 20 entités : propriétaire attendu + page de référence
│   ├── executer.py             # moteur × modèle → top 5 → touché / raté
│   └── grille_manuelle.py      # page HTML à remplir à la main sans clé d'API
├── data/                       # ignoré par git sauf les jeux de test
│   └── fixtures/
└── tests/
    ├── test_parts.py           # calcul des parts (intervalles, plafonds, inconnues, cycles)
    ├── test_recherche.py       # accents, fautes de frappe, alias, trois niveaux
    └── test_peremption.py
```

## 4. Étapes et ce que je vous montrerai à la fin de chacune

**Étape 1 — le socle**
1. Modèle de données, import mdiplo, index Elasticsearch.
2. Calcul des parts + tests (dont : cycle dans le graphe, « contrôle » sans
   pourcentage, chemins multiples).
3. Recherche tolérante + tests.
4. API et fiche : têtes de chaîne, chaîne maillon par maillon, même
   portefeuille, faits propres et hérités, maillons périmés.
   *Livrable : `docker compose up`, une fiche « Le Monde » et « BFM TV » sur
   téléphone, la sortie des tests.*

Note : mdiplo ne couvre que les médias et leurs détenteurs. Les niveaux
« marque » et « produit » n'auront de contenu qu'à l'étape 2 ; à l'étape 1
le modèle et la recherche les gèrent déjà, testés sur des jeux de test.

**Étape 2 — élargir** : Wikidata (SPARQL, P127/P749), Open Food Facts, RappelConso.
Rapprochement par identifiants uniquement ; conflits listés sur la fiche.
*Livrable : fiche d'un produit alimentaire avec sa chaîne et un conflit affiché.*

**Étape 3 — repli web** (prioritaire au sens du brief : je peux la faire
avant l'étape 2 si vous préférez, elle ne dépend que de l'étape 1).
*Livrable : tableau moteur × modèle, recommandation, liste des sites
ayant fourni les bonnes réponses.*

## 5. Décisions à prendre avant de coder (difficiles à défaire)

1. **Licence du code.** Je propose **AGPL-3.0** : c'est un service web, l'AGPL
   oblige quiconque l'héberge à publier ses modifications. Alternative : EUPL-1.2.
2. **Licence des données publiées.** Dès qu'on mélange Open Food Facts (ODbL,
   partage à l'identique), la base dérivée doit être publiée sous **ODbL**.
   ODC-By (mdiplo), CC0 (Wikidata) et Licence Ouverte (RappelConso) sont
   compatibles avec ce choix. Je propose ODbL pour l'ensemble dès le départ.
3. **Elasticsearch ou OpenSearch.** Le brief dit Elasticsearch. Depuis
   fin 2024, Elasticsearch est aussi distribué sous AGPL-3.0 (en plus de
   SSPL et Elastic License), donc compatible avec « code libre ».
   OpenSearch (Apache-2.0) est l'alternative. Je propose de rester sur
   Elasticsearch, image officielle, en version AGPL.
4. **Maillons périmés.** mdiplo n'a pas de date par lien. Je propose : date
   du maillon = date de la version du jeu de données (dernier commit), et
   « périmé » au-delà de 12 mois, seuil réglable dans `config/peremption.yaml`.
   Avec ce seuil, **toute la base mdiplo serait marquée périmée aujourd'hui**
   (dernière mise à jour il y a un an jour pour jour). C'est exact, mais
   à décider en connaissance de cause.
5. **Dépôt distant.** Je n'ai créé que le dépôt local. GitHub ? public dès
   maintenant ?

## 6. Ce que je n'ai pas vérifié

- Le contenu complet des TSV (j'ai lu les en-têtes et compté les qualificatifs,
  pas inspecté chaque ligne ni les noms en double).
- L'état actuel des API de Qwant, Mojeek, Brave, DuckDuckGo (accès, quotas,
  conditions d'utilisation) : à vérifier au début de l'étape 3.
- La date exacte du passage d'Elasticsearch sous AGPL et les conditions de
  l'image Docker : à revérifier avant de figer `compose.yaml`.
