# Reproches établis par des institutions publiques : mesure du 23/12/2026

Les sources examinées : rappels de produits (RappelConso), sanctions de la CNIL,
sanctions de l'Autorité de la concurrence, sanctions nominatives de la DGCCRF.
Pour chacune, ce document donne la licence, la taille, les champs, et la part
qu'on peut rattacher à une société de notre base. Les comptages de rattachement
utilisent la base fusionnée locale du 23/12/2026 (`data/normalise/fusion.json` :
957 397 organisations, dont 954 956 de Sirene). Cette base ne contient pas encore
Open Food Facts : la part rattachable aux produits et aux marques n'a pas pu être
mesurée exactement.

Règles communes, codées dans `eticalsearch/imports/rattachement.py` :

- Les faits ne sont rattachés qu'à des entités déjà dans la base. Aucune entité
  n'est créée.
- Une société est rattachée par son SIREN, ou par son nom exact normalisé
  (`cle_societe`). Le nom doit n'être porté que par une seule société de la base,
  sans compter les sociétés créées après la date du fait.
- Les personnes physiques ne sont jamais rattachées : la base ne retient que des
  personnes morales (entrepreneurs individuels exclus).
- Les textes reprennent la source, datée, sans conditionnel, avec un lien vers la
  fiche ou la décision (champ `url`).

Natures ajoutées dans `config/faits.yaml` (rubrique « reproche », preuve « officiel ») :

| Nature | Héritée par les filiales et marques | Thème |
|---|---|---|
| `rappel_produit` | non | sanitaire |
| `sanction_cnil` | oui | juridique |
| `sanction_concurrence` | oui | juridique |

## 1. RappelConso : importé

- **Jeu de données** : « RappelConso V2 - Rappels de produits »
  (`rappelconso-v2-gtin-espaces`, data.economie.gouv.fr). Il est produit par la
  DGCCRF, la DGAL, la DGEC et la DGPR, et mis à jour plusieurs fois par jour.
- **Licence** : Licence Ouverte v2.0 (Etalab), compatible avec l'ODbL.
- **Taille** : 19 529 fiches, une ligne par fiche dans sa dernière version.
  L'export JSON Lines limité aux 14 champs utiles pèse 18,7 Mo (11 s de
  téléchargement).
- **Années** : 2018 : 63 · 2019 : 52 · 2020 : 123 · 2021 : 3 895 · 2022 : 3 130 ·
  2023 : 2 832 · 2024 : 2 881 · 2025 : 3 167 · 2026 : 3 386.
- **Nature juridique** : 15 113 rappels volontaires, 2 201 imposés par arrêté
  préfectoral. Les 2 215 autres sont des alertes européennes Safety Gate relayées
  (version 0, lien `/rapex`, sans nature juridique).
- **Catégories** : alimentation 14 281, automobiles et déplacement 1 948,
  bébés-enfants 1 221, maison 528, appareils électriques 392, hygiène-beauté 363,
  vêtements 330, autres 466.
- **Champs gardés** : numéro de fiche, date, nature juridique, catégorie,
  marque, libellé, modèles, codes-barres, motif, risques, lien vers la fiche.
- **Champs écartés** : images, distributeurs (ils nomment parfois un magasin
  ou un producteur en nom propre), numéro de contact, conduite à tenir.
- **Codes-barres** : 12 823 fiches en donnent au moins un, soit 16 647 GTIN
  distincts. Sur un échantillon de 60 GTIN alimentaires tirés au hasard, 18 sont
  connus d'Open Food Facts. Notre base n'en garde qu'une partie : les produits des
  marques reliées, au plus 100 000.
- **Marques** : 6 602 libellés distincts. 2 171 fiches n'ont pas de vraie marque
  (« sans marque » : 1 765, « / », « neutre », vide).
- **SIREN ou fabricant** : aucun champ. La source ne nomme que la marque.
- **Marque comparée aux noms de sociétés** : 912 libellés de marque sont le nom
  d'une seule société de la base, pour 2 740 rappels. La mesure montre des
  rapprochements faux : « neutre » → société NEUTRE, « jeep » → JEEP (créée en
  2022), « kia », « triumph », « tempe ». Cette règle n'est donc **pas appliquée**.
  Une marque n'est rattachée à une société que par `config/rapprochements.yaml`
  (section `rappelconso_marques`, vide pour l'instant, à remplir après relecture).

Rattachement à l'import (`eticalsearch/imports/rappelconso.py`) :

- au produit dont `identifiants.ean` est l'un des codes-barres de la fiche, sans
  tenir compte des zéros de tête ;
- à la marque `marque:<identifiant>` si elle existe déjà (Open Food Facts) ;
- à la société seulement par `rappelconso_marques`.

Un fait est créé par fiche et par entité. Il est daté de la publication et pointe
vers la fiche sur rappel.conso.gouv.fr. Une fiche « rapex » est présentée comme
« Alerte européenne (Safety Gate) relayée par RappelConso ».

## 2. CNIL : importé (peu de sanctions nominatives)

- **Jeu de données agrégé** : « Sanctions prononcées par la CNIL » (data.gouv.fr).
  Il ne donne que des nombres et des montants par année, aucun organisme.
  Inutilisable ici.
- **Jeu de données retenu** : « Les délibérations de la CNIL » (data.gouv.fr).
  Il s'agit du fonds CNIL de Légifrance, publié par la DILA sur
  echanges.dila.gouv.fr/OPENDATA/CNIL/ : une archive complète (19,5 Mo, datée du
  08/11/2026) et des archives quotidiennes (quelques Ko).
- **Licence** : « fr-lo » selon data.gouv.fr, c'est-à-dire la Licence Ouverte
  (version 1.0), compatible avec l'ODbL.
- **Taille** : 26 884 délibérations, dont 249 de nature « Sanction » (de 1984 à
  2026), 122 mises en demeure et 60 clôtures. Seules les sanctions sont lues.
- **Noms des organismes** : après application des archives quotidiennes
  jusqu'au 18/12/2026, 234 sanctions sur 249 sont anonymes (« société X »,
  « […] ») ou ne visent pas une société (personne, commune, hôpital public,
  « Monsieur […] »). Ces délibérations sont écartées. Il reste 15 délibérations
  qui nomment une ou des sociétés, toutes postérieures à novembre 2024.
- **Durée de la publication nominative** : la CNIL décide de ne plus nommer la
  société deux ans après la délibération (« qui ne permettra plus d'identifier
  nommément la société à l'issue d'une durée de deux ans »). La DILA l'applique :
  ORANGE SA (SAN-2024-019) et KASPR (SAN-2024-020) étaient nommées dans l'archive
  du 08/11/2026 et sont rendues anonymes par les archives de décembre. L'import
  applique la même règle : passé ce délai, aucun fait n'est créé. La date limite
  est écrite dans le texte du fait.
- **SIREN dans le texte** : 3 délibérations seulement. Le SIREN sert à départager
  deux sociétés homonymes.
- **Rattachées à la base actuelle** : 5 sanctions.

| Délibération | Société | Amende |
|---|---|---|
| SAN-2025-008 | SAMARITAINE SAS | 100 000 € |
| SAN-2025-010 | LES PUBLICATIONS CONDE NAST | 750 000 € |
| SAN-2026-001 | FREE MOBILE | 27 000 000 € |
| SAN-2026-009 | HOPITAL PRIVE DE LA LOIRE | 500 000 € |
| SAN-2026-015 | FNAC DARTY PARTICIPATIONS ET SERVICES | 6 000 000 € |

- **Nommées mais non rattachées** : 12 sociétés.
  - Absentes de la base, souvent étrangères ou d'activités non importées :
    Google LLC, Google Ireland, Infinite Styles (Shein), American Express Carte
    France, Solocal Marketing Services, Caloga, Mobius Solutions, Nexpublica
    France, IQVIA Operations France, Extia, Fnac Direct.
  - Nom porté par deux sociétés de la base, sans SIREN dans le texte : FREE.

Les manquements et le montant sont recopiés du dispositif (« PAR CES MOTIFS »),
tels qu'écrits. Le lien pointe vers la délibération sur Légifrance.

## 3. Autorité de la concurrence : importé en partie

- **Jeu de données** : « Décisions publiées par l'Autorité de la concurrence
  depuis 1988 » (data.gouv.fr, mis à jour chaque semaine).
- **Licence** : Licence Ouverte v2.0.
- **Fichiers** :
  - les métadonnées (`metadata-publications-adlc.csv`, 2,4 Mo) : numéro, objet,
    date, secteurs, entreprises concernées, lien, montant de sanction ;
  - le texte intégral (JSON, 223 Mo), qui ajoute un champ `dispositifs` par
    décision (« Sanction pécuniaire », « Non-lieu »…). Il n'est pas téléchargé.
- **Taille** : 6 757 décisions : 4 121 de contrôle des concentrations, 1 754
  contentieuses, 676 avis, 173 mesures conservatoires, 28 autres.
- **Décisions avec un montant de sanction** : 189, toutes contentieuses.
- **Le montant est le total de la décision**, pas celui de chaque entreprise.
- **« Entreprises concernées »** : cette liste comprend aussi des plaignants et
  des sociétés mises hors de cause. Exemple : 25-D-02, où figurent le GESTE et
  l'IAB France à côté d'Apple. Elle ne dit donc pas qui est sanctionné.
- **Montant par entreprise** : il n'est écrit que dans le dispositif, en texte
  libre et sous des formes très variées. Exemples : « Il est infligé à la société
  Kontiki SAS une sanction de 1,34 million d'euros », ou « 207 000 000 euros à
  Schneider Electric France SAS, solidairement aux sociétés … ». Les noms y
  diffèrent souvent de ceux de la liste. Le lire serait le « scraping fragile »
  à éviter : **non fait**.
- **Règle retenue** : une décision contentieuse avec un montant et **une seule**
  entreprise concernée. C'est le cas de 54 décisions sur 189 (127 en citent
  plusieurs, 8 aucune). 12 sont rattachées à la base actuelle, dont ENGIE SA
  (17-D-06, 100 M€), Janssen-Cilag (17-D-25, 25 M€), Fnac Darty SA (18-D-16,
  20 M€), Kontiki, Groupe Bigard, Tereos Océan Indien, La Boule Obut, Dammann
  Frères, Cattier. Le texte du fait dit « seule entreprise concernée selon les
  métadonnées publiées par l'Autorité ».
- **Homonymes plus récents** : avant la règle sur la date de création,
  « Sanofi Aventis » (13-D-11, 2013) était rattaché à une société SANOFI-AVENTIS
  créée après 2013. Ce rattachement faux a conduit à la règle.

Pour aller plus loin, il faudrait télécharger le texte intégral sur le NAS. On ne
garderait alors que les décisions dont les montants lus par entreprise ont pour
somme le total publié. C'est à décider : le contrôle reste difficile.

## 4. DGCCRF, sanctions nominatives : aucune source ouverte

Les jeux de la DGCCRF sur data.economie.gouv.fr et data.gouv.fr ne donnent que
des statistiques agrégées, sans nom d'entreprise :

- « Pratiques commerciales restrictives de concurrence : suites contentieuses
  pénales depuis 2012 » : année, motif, type de suite, nombre ;
- « Montant total des transactions et amendes » ;
- baromètre des réclamations ; indicateurs de gestion.

Les sanctions administratives nominatives (« name and shame », retards de
paiement…) ne sont publiées que sur des pages web. Aucune licence de
réutilisation n'est donnée pour ces pages, et rien n'y est structuré.
**Non importé**, et aucun moissonnage de pages n'a été écrit.

## Commandes

```sh
docker compose run --rm imports tout --sans-rappelconso   # ou --sans-cnil, --sans-concurrence
```

Le rapport d'import (`data/normalise/rapport.md`, section « Reproches établis
par des institutions publiques ») donne, pour chaque source, les fiches lues, les
faits créés et les sociétés nommées mais non rattachées.

## Non vérifié

- La part réelle des rappels rattachés aux produits et aux marques : la base
  locale ne contient pas encore Open Food Facts.
- La version exacte de la Licence Ouverte du fonds CNIL de la DILA :
  data.gouv.fr indique « fr-lo », la page de la DILA n'a pas été lue.
- La présence de listes de suppression dans les archives quotidiennes de la
  DILA : aucune dans les archives de novembre et décembre 2026. Le code les
  applique si elles apparaissent, sur le modèle des autres fonds de la DILA.
- Les 12 rattachements à l'Autorité de la concurrence reposent sur le nom exact.
  Ils n'ont pas été relus un par un : à relire sur la fiche avant publication.
