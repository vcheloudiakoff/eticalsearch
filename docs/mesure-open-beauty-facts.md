# Bases sœurs d'Open Food Facts : mesure préalable (23/12/2026)

Bases mesurées : **Open Beauty Facts** (cosmétiques, hygiène), **Open
Products Facts** (autres produits : entretien, papeterie, électronique…) et
**Open Pet Food Facts** (alimentation animale). Même association, même
logiciel et même format d'export qu'Open Food Facts
(docs/mesure-open-food-facts.md).

Question : ces bases permettent-elles de remonter d'une marque ou d'un
code-barres à la société qui la possède, rattachée à Sirene sans ambiguïté ?

Réponse courte : **un peu, et presque seulement pour les marques de
distributeur de deux groupes** (Carrefour et Les Mousquetaires). Sur
l'ensemble des produits vendus en France, **moins de 1 %** sont rattachés à
une société Sirene par les règles d'Open Food Facts : 48 marques distinctes
(56 liens, certaines marques étant dans deux bases) et 267 produits pour les
trois bases. Les grands comptes producteurs (Unilever France
GMS, Auchan, Système U) ne portent pas le nom d'une société Sirene et restent
sans lien. Coût très faible (32 Mo à télécharger, quelques secondes de
lecture) : les trois bases sont importées, avec ces limites écrites.

## Licence et attribution (vérifié le 23/12/2026)

Page « data » de chaque base (`https://world.<base>.org/data`, rubrique
« Conditions for reuse ») : « The Open Beauty Facts database [resp. Open
Products Facts, Open Pet Food Facts] is available under the Open Database
License (ODbL). The individual contents of the database are available under
the Database Contents License (DbCL). Products images are available under the
Creative Commons Attribution ShareAlike licence (CC-BY-SA). » La page des
conditions d'utilisation (`/terms-of-use`) est celle d'Open Food Facts, mot
pour mot (attribution par un lien vers la fiche du produit, partage à
l'identique).

- base **ODbL 1.0**, contenus **DbCL 1.0** : compatibles avec nos données
  publiées sous ODbL 1.0 (`DATA_LICENSE.md`) ;
- images CC BY-SA : non importées, jamais chargées par l'interface ;
- attribution exigée (page « data ») : « Contains data from Open Beauty
  Facts, available under the Open Database License ». Texte retenu par base
  (config/sources.yaml), sur le modèle d'Open Food Facts : « Open Beauty Facts
  (https://world.openbeautyfacts.org), contributeurs d'Open Beauty Facts, base
  ODbL 1.0, contenus DbCL 1.0 » ; chaque produit garde le lien vers sa fiche
  sur le site de **sa** base.

## Méthode

1. **API** (comme demandé) : pour chaque base, une requête
   `/api/v2/search?countries_tags_en=france&sort_by=unique_scans_n&page_size=100`
   (les 100 produits vendus en France les plus scannés), champs `brands`,
   `owner`, `brand_owner` ; requêtes espacées de 8 s, User-Agent
   « Eticalsearch/0.1 (logiciel libre, AGPL-3.0) ». Aucun refus (pas de 429
   ni de page réservée aux comptes, contrairement à Open Food Facts).
2. **Exports complets** : ils sont petits (tableau ci-dessous), donc lus en
   entier plutôt qu'échantillonnés. Les chiffres « exports » portent sur
   **tous** les produits vendus en France, pas sur un échantillon.
3. **Rapprochement** : sociétés citées comparées par `cle_societe` aux
   30 397 333 unités légales du stock Sirene du 01/12/2026 (actives,
   diffusibles, personnes morales), puis règles de l'importeur
   (imports/openfoodfacts.py, `relier`) avec les activités de chaque base
   (config/sources.yaml). Aucun rapprochement flou.

## Exports (en-têtes HTTP et téléchargement, 23/12/2026)

| Base | CSV compressé | JSONL compressé | Lignes | Vendus en France | Lignes mal formées |
|---|---|---|---|---|---|
| Open Beauty Facts | **21,7 Mo** | 111,9 Mo | 84 526 | 21 894 | 30 |
| Open Products Facts | **6,9 Mo** | 42,8 Mo | 52 339 | 16 023 | 0 |
| Open Pet Food Facts | **3,0 Mo** | 19,7 Mo | 16 509 | 4 965 | 51 |

Adresse : `https://static.<base>.org/data/en.<base>.org.products.csv.gz`,
refait chaque nuit ; même traitement que pour Open Food Facts (export le plus
récent, gardé `reutiliser_jours` jours, date et empreinte dans le rapport).

**Différence de format** : ces exports n'ont **pas** les colonnes `brands`,
`manufacturing_places` ni `emb_codes` d'Open Food Facts, seulement
`brands_tags` (« xx:yves-rocher »), `brands_en`, `manufacturing_places_tags`
et `emb_codes_tags`. `brands_en` mêle le nom écrit (« Aroma-Zone »,
« Colgate ») et l'identifiant (« yves-rocher ») : l'importeur lit `brands_en`
(réglage `colonnes`) et, pour le nom affiché d'une marque, préfère la forme
écrite la plus fréquente à l'identifiant.

## Champs remplis

Échantillon API (100 produits vendus en France les plus scannés, par base) :

| Champ | Beauty | Products | Pet Food |
|---|---|---|---|
| `brands` | 82 | 63 | 76 |
| `owner` (compte « org-… ») | 3 | 6 | 3 |
| `brand_owner` | 0 | 0 | 0 |

Exports, tous les produits vendus en France :

| Champ | Beauty (21 894) | Products (16 023) | Pet Food (4 965) |
|---|---|---|---|
| marque (`brands_en`) | 13 698 (63 %) | 8 369 (52 %) | 2 467 (50 %) |
| `owner` (compte « org-… ») | 2 235 (10 %) | 2 441 (15 %) | 1 001 (20 %) |
| `brand_owner` | 38 (0,2 %) | 41 (0,3 %) | 45 (0,9 %) |
| lieu de fabrication | 2 367 (11 %) | 453 (3 %) | 292 (6 %) |
| code emballeur | 612 (3 %) | 362 (2 %) | 349 (7 %) |
| code-barres GS1 valide | 21 266 (97 %) | 15 652 (98 %) | 4 886 (98 %) |
| marques distinctes | 3 533 | 2 362 | 455 |

Les comptes producteurs sont **très peu nombreux** (20, 13 et 7) et ce sont
presque tous des **enseignes** publiant leurs marques de distributeur, plus
Unilever :

| Compte | Beauty | Products | Pet Food |
|---|---|---|---|
| org-auchan-apaw | 660 | 1 292 | 378 |
| org-unilever-france-gms | 863 | 240 | — |
| org-carrefour | 372 | 204 | 361 |
| org-systeme-u | 163 | 598 | 154 |
| org-les-mousquetaires | 82 | 55 | 57 |
| autres (Casino, Scamark, Rue des Plantes, comptes de test…) | 95 | 52 | 51 |

## Rattachement à Sirene

| Société citée | Unités Sirene de ce nom (actives) | Résultat |
|---|---|---|
| carrefour | 4 (dont CARREFOUR, 652 014 051, 64.20Z, la société mère du groupe) | **une seule** dans les activités retenues (64.20Z) : reliée |
| les-mousquetaires | 41 (location immobilière, associations…), dont LES MOUSQUETAIRES 789 169 323 en 64.20Z | **une seule** en 64.20Z : reliée |
| unilever-france-gms | 0 (Sirene : UNILEVER FRANCE 552 119 216, UNILEVER FRANCE HPC INDUSTRIES 501 569 594…) | absente |
| auchan-apaw | 0 (Sirene : AUCHAN HYPERMARCHE, AUCHAN RETAIL FRANCE…) | absente |
| systeme-u | 0 | absente |
| scamark (Leclerc) | 1, en 10.89Z (hors activités des trois bases) | absente |
| intermarche, casino, kazidomi, rue-des-plantes… | 0 ou hors activités | absente |
| brand_owner étrangers (Drylock, Bolton, Essity, McBride…) | 0, ou plusieurs | absente ou homonymes |

Les activités ajoutées par base (cosmétiques 20.42Z, détergents 20.41Z,
commerce de gros de parfumerie 46.45Z, aliments pour animaux 10.92Z, etc.)
ne relient **aucune** marque à elles seules : tous les liens passent par les
sociétés holding (64.20Z), déjà retenues pour Open Food Facts.

Résultat de l'importeur (exports du 23/12/2026, règles d'Open Food Facts) :

| | Beauty | Products | Pet Food |
|---|---|---|---|
| produits vendus en France citant une société | 2 097 | 1 866 | 860 |
| marques créées (≥ 5 produits ou reliées) | 467 | 241 | 71 |
| **marques reliées à une société Sirene** | **35** | **13** | **8** |
| produits (code-barres) reliés | 135 | 80 | 52 |
| part des produits vendus en France rattachés | 0,6 % | 0,5 % | 1,0 % |
| marques citant une société sans lien (fait affiché) | 45 | 30 | 6 |
| dont plusieurs sociétés citées (désaccord) | 8 | 20 | 1 |
| noms de société écrits comme marque, écartés | 11 | 12 | 3 |

Marques reliées, par exemple : Labell, Pommette, Apta, Netto, Sélection
Intermarché → LES MOUSQUETAIRES ; Nectar of Beauty, Les Cosmétiques Design
Paris, Kera Science, Simpl, Companino, Grand Jury, Original Instinct →
CARREFOUR. 65 marques ou produits sont communs à au moins deux des trois
bases (Apta, Simpl, Netto…) : l'entité est la même, complétée par chaque base
(voir plus bas).

## Limites à garder en tête

- **Erreurs de saisie reliées comme le reste** : une marque dont un seul
  produit cite une société est reliée (règle d'Open Food Facts). Exemples
  vus : « Softsoap » (Colgate-Palmolive) → Carrefour, 1 produit sur 1 ; des
  fautes de frappe (« carffeure », « carefour ») et des mots trop généraux
  (« Science », « Soft », « Expert », « label ») deviennent des marques
  reliées à Carrefour ou aux Mousquetaires. La remarque de chaque lien donne
  le nombre de produits (« 1 produits sur 1 ») ; un seuil de produits par lien
  serait un réglage nouveau, non ajouté (à décider).
- **La chaîne s'arrête à la société mère de l'enseigne**, pas à la filiale
  qui fabrique ou achète : c'est le nom écrit dans le compte producteur.
- **Unilever, Auchan et Système U ne sont pas reliés** alors qu'ils publient
  la moitié des fiches : le nom de leur compte (« unilever-france-gms »,
  « auchan-apaw », « systeme-u ») n'est celui d'aucune société Sirene. Seule
  une table compte → SIREN **relue à la main** les relierait (elle servirait
  aussi à Open Food Facts, où « org-unilever-france-gms » et
  « org-intermarche » sont dans le même cas). Non faite : chaque choix de
  SIREN est à vérifier (laquelle des sociétés Auchan ? Unilever France ou
  Unilever France HPC Industries ?).
- **Comptes de test** : « org-eu-ecolabel-test » cite des sociétés pour de
  vraies marques (Le Chat, Mir, Sun) et crée des désaccords. Laissé tel quel
  (rien n'est deviné) ; l'écarter serait une règle à ajouter.
- **Même identifiant de marque dans plusieurs bases** (« marque:dove » :
  savon Unilever dans Open Beauty Facts, chocolat Mars dans Open Food Facts) :
  une seule entité, chaque base gardant ses attributs, ses liens et ses faits ;
  deux sociétés différentes peuvent donc apparaître pour un même nom, chacune
  avec sa source. C'est un désaccord affiché, pas tranché.

## Recommandation

Importer les trois bases (fait : `actif: true` dans config/sources.yaml,
options `--sans-obf`, `--sans-opf`, `--sans-opff`) : le coût est négligeable
et les liens obtenus (marques de distributeur de Carrefour et des
Mousquetaires) sont du même type et de la même qualité que ceux d'Open Food
Facts. Mais **l'apport est modeste** : 48 marques reliées en tout, deux
groupes seulement. Le vrai gain viendrait d'une table compte producteur →
SIREN relue à la main (Unilever, Auchan, Système U, Intermarché, Scamark),
commune à toutes les bases ; elle demande une décision et une vérification.
Si l'on juge le bruit ci-dessus (Softsoap, fautes de frappe) trop gênant,
mettre `actif: false` ou ajouter un seuil de produits par lien.

Non vérifié : le résultat avec Open Food Facts dans la même fusion (combien
de marques communes, export de 1,6 Go non téléchargé ici) ; le rapport du
premier import complet le dira.
