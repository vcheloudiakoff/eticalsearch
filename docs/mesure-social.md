# Faits sociaux et d'influence par SIREN : mesure du 23/12/2026

But : rattacher aux sociétés de la base des faits officiels, ouverts, datés,
sur l'égalité femmes-hommes et sur la représentation d'intérêts (lobbying).
Chiffres mesurés sur les fichiers téléchargés le 23/12/2026 ; « dans la
base » = SIREN présents dans `data/normalise/fusion.json` du 23/12/2026
(955 543 sociétés : secteurs suivis, holdings, consommation, grandes
entreprises).

## 1. Index de l'égalité professionnelle femmes-hommes — importé

| | |
|---|---|
| Producteur | ministère du Travail (DGT, plateforme Egapro) |
| Page | data.gouv.fr, « Index Egalité Professionnelle F/H des entreprises de 50 salariés ou plus » |
| Licence | Licence Ouverte 2.0 (`lov2` dans l'API data.gouv.fr) |
| Fichier | `https://egapro.travail.gouv.fr/index-egalite-fh.xlsx`, 25 Mo (190 Mo décompressé), modifié le 16/12/2026 |
| Lignes | 214 460 (une par déclaration et par année des indicateurs) |
| Années | 2018 (6 824, entreprises de 1 000 salariés et plus) à 2025 (30 974) |
| Structures | entreprise 202 237, UES 12 223 |
| SIREN déclarants distincts | 41 331, dont 12 709 dans la base |
| SIREN membres d'une UES | 13 259, dont 4 855 dans la base |
| Sociétés couvertes | 53 491, dont **17 144 dans la base** |
| Note | « NC » (non calculable) 74 693 ; parmi les notes chiffrées : < 75 : 13 179, 75–84 : 32 247, ≥ 85 : 94 341 |

Champs : année, structure, tranche d'effectifs, SIREN, raison sociale, nom
de l'UES, sociétés de l'UES (« nom (SIREN) »), région, département, pays,
code NAF, note de chaque indicateur, note de l'index. « Année » est l'année
des indicateurs : les déclarations de 2025 sont publiées au plus tard le
1er mars 2026 (aucune ligne 2026 en décembre 2026, ce qui le confirme).

**Ce que le fichier ne contient pas** : ni la date de déclaration, ni les
mesures de correction ou objectifs de progression exigés sous 75 et
85 points, ni la liste des entreprises qui n'ont pas publié, ni les
sanctions (pénalités). **Aucun manquement ne peut donc en être tiré** : la
note est un fait chiffré, sans rubrique (« autres faits », thème social).

Import : un fait `egapro_index` par société, l'année la plus récente en
détail (note sur 100, note de chaque indicateur avec son maximum légal,
tranche d'effectifs), les années précédentes en bref. Une société membre
d'une UES reçoit la note de l'UES, avec le SIREN de la société déclarante
(relié à son entité si la base la connaît) ; sa déclaration propre, s'il y
en a une la même année, prime. Date du fait : 31/12 de l'année des
indicateurs (le fichier ne donne pas la date de déclaration). Lien : page de
recherche Egapro par SIREN. Aucun nom repris du fichier (raison sociale, nom
d'UES, noms des sociétés de l'UES) : la fiche porte le nom de l'entité.

## 2. Représentation des femmes et des hommes aux postes de direction — importé

Même producteur, même licence (Licence Ouverte 2.0) : data.gouv.fr,
« Représentation équilibrée F/H dans les postes de direction des grandes
entreprises » (loi du 24/12/2021, entreprises de 1 000 salariés ou plus).

| | |
|---|---|
| Fichier | `https://egapro.travail.gouv.fr/dgt-export-representation.xlsx`, 275 Ko |
| Lignes | 3 180 (années 2021 à 2025) |
| SIREN distincts | 949, dont **649 dans la base** |
| Champs | année, SIREN, nom, région, département, pays, NAF, % de femmes et d'hommes parmi les cadres dirigeants, puis parmi les membres des instances dirigeantes (« NC » possible) |

Import : un fait `egapro_representation` par société (dernière année en
détail, précédentes en bref), sans rubrique. Les seuils légaux (30 % en 2026,
40 % en 2029) ne sont pas appliqués par nous.

## 3. Répertoire des représentants d'intérêts (HATVP) — importé

| | |
|---|---|
| Producteur | Haute Autorité pour la transparence de la vie publique |
| Page | data.gouv.fr, « Répertoire des représentants d'intérêts (fichiers en vues séparées) » |
| Licence | Licence Ouverte 1.0 (`fr-lo`) ; hatvp.fr/open-data : « publiés sous la licence ouverte Etalab » |
| Fichier | `https://www.hatvp.fr/agora/opendata/csv/Vues_Separees_CSV.zip`, 14 Mo (117 Mo décompressé), mis à jour chaque nuit ; le JSON complet fait 140 Mo (non utilisé) |
| Représentants inscrits | 4 140 : SIREN 3 810, identifiant HATVP 205, RNA 125 ; inscriptions closes 416 |
| Exercices | 24 660 (2018 à 2026), dont 19 054 déclarés |
| SIREN inscrits dans la base | **702** (dont 608 « société commerciale et civile ») |
| Clients déclarés | 22 877 lignes, 15 679 SIREN distincts, dont **3 720 dans la base** |
| Déclarations incomplètes | 237 exercices (2025 : 195, 2026 : 42), **28** sociétés de la base |

Seules l'année en cours et les cinq précédentes sont publiques (description
du jeu de données).

Tables lues : informations générales (dénomination, SIREN, catégorie, date
de première publication, cessation), clients, affiliations, domaines
d'intervention (liste fermée de 148 domaines), activités (seulement le lien
activité → exercice), exercices (période, nombre d'activités, tranche de
dépenses, nombre de personnes employées, déclaration incomplète).

**Personnes physiques** : jamais lues — `2_dirigeants`, `3_collaborateurs`
(noms, prénoms, fonctions), `11_beneficiaires`, `13_ministeres_aai_api`,
`14_observations` (texte libre), objet des activités (texte libre, peut
citer un responsable public). Les représentants inscrits comme
« travailleur indépendant », « consultant indépendant » ou « avocat
indépendant » (66 + 9 + 1) sont écartés, comme représentants et comme
cabinets cités chez un client (155 lignes) : leur dénomination est souvent
un nom de personne. Reste un risque : un cabinet constitué en société peut
porter le nom de son fondateur ; c'est alors une dénomination de personne
morale, publiée comme telle par la HATVP.

Faits créés (thème « juridique » : la représentation d'intérêts vise des
décisions publiques — lois, règlements — et l'inscription est une
obligation légale ; le thème « social » est réservé aux salariés) :

- `hatvp_representant` (sans rubrique) : inscription et date, catégorie,
  dernier exercice déclaré (période, nombre d'activités, tranche de dépenses
  telle qu'écrite par la HATVP, personnes employées au plus), exercices
  précédents en bref, huit domaines les plus déclarés (nombre d'activités),
  organisations d'appartenance. Date : fin du dernier exercice déclaré.
  Lien : `https://www.hatvp.fr/fiche-organisation/?organisation=<SIREN>`
  (vérifié : la page porte le nom de la société).
- `hatvp_client` (sans rubrique) : la société est déclarée cliente par des
  représentants inscrits (cabinets, mais aussi fédérations qui déclarent
  leurs membres comme clients) ; actuels avec date d'ajout, anciens avec
  date de fin. Un fait par société cliente ; références vers les cabinets ;
  lien : fiche HATVP du premier cabinet cité. Date : date des données.
- `hatvp_declaration_incomplete` (**reproche, officiel**, non hérité) : la
  documentation de la source définit le champ `declaration_incomplete`
  ainsi : « L'organisation apparaît, ou non, dans la liste des représentants
  d'intérêts n'ayant pas communiqué à la haute autorité tout ou partie des
  informations exigibles par la loi ». C'est un manquement dit explicitement
  par l'institution. Un fait par exercice concerné, daté du jour des données
  (« situation au … ») : la liste change quand la déclaration arrive.

## 4. Autres sources mesurées — non importées

| Source | Constat | Proposition |
|---|---|---|
| Accords d'entreprise (DILA, base ACCO, Légifrance) | Licence Ouverte (`fr-lo`) ; stock complet `Freemium_acco_global` **59 Go**, mises à jour hebdomadaires de 167 à 308 Mo (`echanges.dila.gouv.fr/OPENDATA/ACCO`) ; chaque accord porte SIRET et thèmes (égalité professionnelle, télétravail, intéressement…) | Trop lourd pour la connexion actuelle. Faisable par l'API Légifrance (PISTE, compte et clé requis) pour les seules sociétés de la base. Un accord signé est un acte de l'entreprise : nature possible `accord_entreprise_<thème>`, rubrique engagement, preuve « reconnu ». À décider ; vérifier que les métadonnées n'exposent pas de signataires nommés. |
| Entreprises condamnées pour travail illégal | Pas de liste ouverte trouvée : data.gouv.fr ne publie que des bilans statistiques anciens (ministère de l'Intérieur, 2012–2013). La diffusion des condamnations (peine complémentaire) se fait au cas par cas, sur le site du ministère, pour une durée limitée. | Rien à importer. |
| Sanctions pour retards de paiement (DGCCRF) | Non trouvé en données ouvertes sur data.gouv.fr (seuls des délais de paiement des collectivités) | À rechercher sur economie.gouv.fr ; hors champ social. |
| Charte de la diversité, « entreprises inclusives » | Aucune liste ouverte trouvée sur data.gouv.fr | Non importable sans licence. |

## 5. Non vérifié

- L'année Egapro est lue comme l'année des indicateurs (déduit de
  l'absence de lignes 2026 en décembre 2026) ; la date des faits (31/12 de
  cette année) est une convention, pas une date de déclaration.
- Le sens exact de `declaration_incomplete` au-delà de la documentation (à
  quelle date la HATVP l'actualise, s'il reste après régularisation).
- Le rattachement des sociétés d'une UES repose sur les SIREN écrits entre
  parenthèses dans le fichier.
- La page Egapro par SIREN est une recherche affichée par le navigateur :
  le lien est correct, son contenu n'a pas été lu.
- Compatibilité Licence Ouverte 1.0 / ODbL : la Licence Ouverte (1.0 comme
  2.0) n'exige que l'attribution ; reprise dans `config/sources.yaml`.
