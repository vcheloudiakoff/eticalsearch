# Open Food Facts : mesure préalable (23/12/2026)

Question : Open Food Facts permet-il de remonter d'une marque ou d'un
code-barres à la société qui la possède, et de rattacher cette société à
notre base (SIREN Sirene) sans ambiguïté ?

Réponse courte : **oui pour une partie des produits les plus scannés
(environ un quart), presque jamais pour le reste**. Le propriétaire déclaré
de la marque (`brand_owner`) est presque vide en France ; l'information utile
est le compte producteur (`owner`), qui désigne la société qui publie les
fiches, souvent la filiale française ou le distributeur plutôt que la
titulaire de la marque. L'importeur est fait (étape 2), avec cette réserve
écrite sur chaque lien.

## Licence et attribution (vérifié le 23/12/2026)

D'après les conditions d'utilisation
(<https://world.openfoodfacts.org/terms-of-use>) :

- base : **Open Database License (ODbL) 1.0** ;
- contenus de la base : **Database Contents License (DbCL) 1.0** ;
- images des produits : CC BY-SA 3.0 (non importées, jamais chargées par
  l'interface) ;
- attribution exigée : indiquer la licence et citer Open Food Facts comme
  auteur avec un lien vers <https://openfoodfacts.org> (ou la version
  locale), **ou vers la fiche du produit** quand la donnée porte sur un
  produit ; partage à l'identique des œuvres dérivées.

Compatible avec nos données publiées sous ODbL 1.0 (`DATA_LICENSE.md`).
Texte d'attribution retenu (config/sources.yaml) : « Open Food Facts
(https://world.openfoodfacts.org), contributeurs d'Open Food Facts, base
ODbL 1.0, contenus DbCL 1.0 » ; chaque produit garde le lien vers sa fiche.

## Méthode

- Échantillon de **297 produits** dont `countries_tags` contient
  `en:france` (300 codes demandés, 3 fiches introuvables) :
  - **150 « populaires »** : les plus scannés (`unique_scans_n`
    décroissant) ;
  - **147 « ordre de l'index »** : pages 7, 67 et 137 du moteur de recherche
    sans tri. **Ce n'est pas un tirage au hasard** : ces pages donnent des
    codes qui commencent par « 0000… » (101 codes à 13 chiffres, 46 à 8),
    souvent des produits de petits producteurs ou des codes internes de
    magasin. Ce groupe donne une idée de la « longue traîne », sans plus.
- Liste des codes : moteur `search.openfoodfacts.org` (10 requêtes) ;
  champs de chaque produit : API `world.openfoodfacts.org/api/v2/product/`,
  une requête toutes les 6 à 8 secondes, User-Agent « Eticalsearch/0.1
  (logiciel libre, AGPL-3.0) », aucune information personnelle.
- Constats sur l'accès : la recherche classique (`/api/v2/search`) renvoie
  par moments une page « réservée aux comptes Open Food Facts » (« en raison
  d'abus importants par des LLM et des robots ») ; l'API produit répond
  `429 Too Many Requests` au-delà d'environ une requête par seconde.
  Open Food Facts demande d'utiliser les exports pour toute lecture en masse :
  l'importeur ne fait donc **aucun appel à l'API**, il lit l'export.
- Rapprochement : nom de société comparé par `cle_societe`
  (eticalsearch/normalisation.py : identifiant en minuscules sans accents
  ni ponctuation, forme juridique retirée en tête ou en fin, rien d'autre)
  au nom (`denominationUniteLegale`) des 30 397 333 unités légales du stock
  Sirene du 01/12/2026, retenues si actives, diffusibles, personnes morales.
  Aucun rapprochement flou.

## Chiffres

Champs remplis :

| Champ | Populaires (150) | Ordre de l'index (147) | Total (297) |
|---|---|---|---|
| `brands` (marque) | 148 (99 %) | 93 (63 %) | 241 (81 %) |
| `brand_owner` (propriétaire de la marque) | 2 (1 %) | 3 (2 %) | 5 (2 %) |
| `owner` (compte producteur « org-… ») | 49 (33 %) | 3 (2 %) | 52 (18 %) |
| `brand_owner` ou `owner` | 49 (33 %) | 6 (4 %) | 55 (19 %) |
| `manufacturing_places` (lieu de fabrication) | 93 (62 %) | 16 (11 %) | 109 (37 %) |
| `emb_codes` (code emballeur, tout texte) | 37 (25 %) | 6 (4 %) | 43 (14 %) |
| dont code emballeur français (« EMB … », « FR xx.xxx.xxx CE ») | 15 (10 %) | 3 (2 %) | 18 (6 %) |

Le champ `emb_codes` mélange les codes emballeurs avec d'autres codes
(certificats FSC « FSC-C014047 », organismes bio « IT-BIO-007 »).

Sociétés citées : 26 noms distincts (22 comptes producteurs, 4 textes
`brand_owner` ; « Laïta » et « org-laita-s-a-s » donnent le même nom).

| Rattachement à Sirene | Noms | Exemples |
|---|---|---|
| une seule unité active dans les activités retenues | **12** | BARILLA FRANCE (433 225 356, 10.71A), FERRERO FRANCE COMMERCIALE (803 769 827, 46.36Z), LA BOULANGERE & CO (429 081 565, 10.71A), NESTLE FRANCE (542 014 428, 10.83Z), PEPSICO FRANCE (381 511 039, 46.34Z), HERTA (311 043 194, 10.13A), LAITA (380 656 439, 10.51A), BONDUELLE EUROPE LONG LIFE, ETHIQUABLE, JACQUET BROSSARD DISTRIBUTION, NESTLE WATERS, DANONE GMBH |
| nom porté seulement hors des activités retenues | 1 | « org-menguy-s » → une seule unité MENGUY'S, en 68.20B (location immobilière) : écartée |
| aucune unité de ce nom | 13 | org-sodebo, org-lea-nature, org-gie-sources-alma (Cristaline), org-kellogg-s, org-unilever-france-gms, org-intermarche, org-lustucru-premium-groupe-pim (Sirene : « LUSTUCRU PREMIUM GROUPE »), org-kazidomi (boutique en ligne), org-ecoscore-fr-non-bio (compte d'import de données), Middle East Bakery, Thai World Import & Export Co… |

Le filtre d'activité est indispensable : **« LAITA » est le nom de
10 unités actives** (conseil, location immobilière…), une seule dans
l'industrie alimentaire (10.51A).

Au niveau des produits et des marques, avec la règle de l'importeur
(une seule société citée pour toute la marque, un seul SIREN) :

| | Populaires | Ordre de l'index | Total |
|---|---|---|---|
| produits citant une société | 49 / 150 | 6 / 147 | 55 / 297 |
| produits rattachables à un SIREN sans doute | **38 / 150 (25 %)** | **0 / 147** | 38 / 297 (13 %) |
| marques (143 dans l'échantillon) citant une société | | | 45 |
| marques reliables à un SIREN | | | **26** (ex. Nutella et Ferrero → Ferrero France Commerciale ; La Boulangère → La Boulangère & Co ; Paysan Breton → Laïta ; Quaker, Alvalle → PepsiCo France ; San Pellegrino → Nestlé Waters ; Cassegrain → Bonduelle Europe Long Life ; Alpro → Danone GmbH) |
| marques citant deux sociétés (désaccord, non relié) | | | 2 (Harrys, Wasa : « org-barilla-france-sa » et « org-barilla ») |

Limites à garder en tête :

- le compte producteur n'est pas forcément la société titulaire de la
  marque : Nutella appartient au groupe Ferrero, la fiche est publiée par sa
  filiale de distribution française ; Alpro est publiée par Danone GmbH. La
  chaîne s'arrête donc souvent à la filiale française, sauf si une autre
  source (Wikidata, registre) en donne les détenteurs ;
- le champ `brands` contient parfois la société (« Nutella, FERRERO FRANCE
  COMMERCIALE », « wasa, Barilla Sverige AB ») : l'importeur écarte une
  « marque » dont le nom est celui d'une société citée pour elle ;
- sur 297 produits, les chiffres sont des ordres de grandeur (pour 6 / 147,
  l'intervalle de confiance à 95 % va d'environ 2 % à 9 %).

## Exports (vérifié le 23/12/2026, en-têtes HTTP seulement)

| Export | Taille | Lecture en flux |
|---|---|---|
| CSV `en.openfoodfacts.org.products.csv.gz` (tabulations, UTF-8, 211 colonnes) | **1,58 Go** compressé (11,1 Go décompressé) | **oui** : gzip + `csv` ligne à ligne, sans décompresser sur le disque |
| JSONL `openfoodfacts-products.jsonl.gz` | 14,3 Go | oui (une ligne par produit), mais 9 fois plus gros |
| Parquet (Hugging Face, `food.parquet`) | 7,9 Go | par groupes de lignes, avec pyarrow (nouvelle dépendance) |
| Dump MongoDB | 17,5 Go | non |
| Deltas quotidiens (14 derniers jours) | petits | oui, mais ne signalent pas les produits supprimés |

**Choix : le CSV compressé.** Il contient toutes les colonnes utiles
(`code`, `product_name`, `brands`, `brand_owner`, `owner`,
`manufacturing_places`, `emb_codes`, `countries_tags`, `unique_scans_n`),
il est le plus petit et se lit en flux avec la bibliothèque standard. Les
exports sont refaits chaque nuit : l'import fige une date et une empreinte
(depuis le 23/12/2026 : l'import prend l'export le plus récent, gardé 7 jours ; date et empreinte dans le rapport).

## Volume proposé

- **Marques** : une entité par marque reliée, plus les marques d'au moins
  5 produits vendus en France (`produits_min_par_marque`), pour qu'une
  recherche « nom de marque » trouve au moins la fiche et les sociétés citées.
  Nombre non mesuré (dépend du dump complet) ; ordre de grandeur attendu :
  quelques dizaines de milliers.
- **Produits (code-barres)** : pas tous les produits (environ 1,3 million
  en France d'après le moteur de recherche, soit plus de 1 Go d'index en
  ajoutant les liens et les faits). Seulement ceux d'une **marque reliée** qui
  **citent eux-mêmes la société**, code GS1 valide, au plus 200 par marque et
  **100 000 en tout**, les plus scannés d'abord. D'après l'échantillon (25 %
  des produits populaires, aucun dans le second groupe), le plafond
  ne devrait pas être atteint : estimation très incertaine, de quelques
  milliers à quelques dizaines de milliers de produits (au plus 100 à
  150 Mo de plus dans `fusion.json` au plafond, pour une entité, un lien et
  un fait d'environ 1 à 1,5 ko par produit) ; le nombre réel sera dans le
  rapport d'import.
- Un code-barres absent de l’index ne mène à rien : la marque, elle, reste cherchable par son nom.

## Pistes non suivies

- **Codes emballeurs** (« FR 22.049.001 CE ») : ils désignent un
  établissement agréé, pas le propriétaire de la marque. Les listes
  officielles des établissements agréés (ministère de l'Agriculture)
  semblent donner un SIRET ; ni leur licence ni leur format n'ont été
  vérifiés. Ils sont gardés tels quels dans le fait « origine » du produit.
- **Propriétaire réel d'une marque** (Nutella → Ferrero) : plutôt Wikidata
  (P127 « propriétaire », P749 « organisation mère » sur les éléments de
  marque), à mesurer séparément.
