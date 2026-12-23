# Mesure : labels et reconnaissances supplémentaires (23/12/2026)

Suite de docs/mesure-engagements.md. But : rendre visibles les entreprises
engagées, petites et agricoles comprises, et leurs **différents labels**, à
partir de listes publiées en données ouvertes et rattachables par le SIRET ou
le SIREN. Mêmes règles : licence ouverte compatible ODbL, rattachement par le
SIREN seulement (jamais par le nom), aucune personne physique (les
entrepreneurs individuels ne sont pas importés par Sirene : aucun fait ne s'y
rattache ; ni nom ni adresse d'exploitant repris dans les textes), aucun
téléchargement de plus de 50 Mo, pas de note ni de classement.

Comptages faits le 23/12/2026 sur les fichiers publiés ce jour-là. Part des
personnes morales estimée sur 100 SIREN tirés au hasard (graine fixe),
classés par l'API Recherche d'entreprises (une requête toutes les 0,5 s).

## Résumé

| Source | Licence | Taille | Lignes | SIREN | Personnes morales (échantillon) | Importée |
|---|---|---|---|---|---|---|
| HVE (ministère de l'Agriculture) | Licence Ouverte 2.0 | 2,8 Mo | 20 942 | 20 801 | 62/100 (35 EI, 1 public, 1 cessée) | **oui** |
| Relations fournisseurs et achats responsables (Médiateur des entreprises) | Licence Ouverte 2.0 | 17 ko | 154 | 150 | toutes (dont ≈ 20 administrations) | **oui** |
| data·inclusion : SIAE, GEIQ (emplois de l'inclusion), ESAT (FINESS) | Licence Ouverte 2.0 | 21 Mo (xlsx) | 6 500 structures retenues | 3 744 | 100/100 (62 associations, 9 publics) | **oui** |
| INAO : opérateurs habilités AOP/AOC, IGP, Label Rouge, STG | — | — | — | — | — | **non** (pas publié) |
| Agrément ESUS (DG Trésor) | non vérifiée (HTTP 403) | — | ≈ 2 900 agréments | — | — | **non** (voir §5) |
| Signataires de la Charte achats responsables | contradictoire (voir §5) | 99 ko | 3 388 | ≈ 3 340 | — | **non**, proposé |
| Entreprises adaptées (liste nationale) | — | — | — | — | — | **non** (voir §5) |
| Tourisme & Handicap (DGE) | sans licence / jeu « To-Delete » | — | 3 664 | — | — | **non** |
| Labels privés (Demeter, commerce équitable, FSC, PEFC…) | voir §5 | — | — | — | — | **non** |

## 1. Haute Valeur Environnementale (HVE)

- data.gouv.fr, jeu `annuaire-des-exploitations-certifiees-haute-valeur-environnementale`,
  producteur ministère de l'Agriculture, **Licence Ouverte 2.0**
  (`lov2`), publication semestrielle. Ressource CSV
  `9ef9f190-ab5b-4994-854c-bfb4f9459390`, titre « Annuaire des exploitations
  agricoles HVE au 01/07/2026 (format .csv) », déposée le 03/09/2026,
  2 831 601 octets, séparateur `;`, UTF-8. SHA-256 `0498f6804b43…`.
- Champs : Nom ou Raison sociale, Siret (du siège), Cvi, Adresse, Code
  Postal, Région, Département, Commune, Site Internet, Activité animale,
  Activité végétale, Vente directe, Date début certification (JJ/MM/AAAA).
- 20 942 lignes, 65 sans SIRET valide (cellule vide, ou 13 chiffres : zéro de
  tête perdu ; non complétés, faute de clé de contrôle sur le SIRET des
  exploitations), 20 801 SIREN. Végétal : viticulture 13 771, grandes
  cultures 3 582, fruits 1 200… ; animal : bovins viande 1 941, bovins lait
  1 275… ; 7 121 lignes avec un numéro CVI ; vente directe « Oui » 5 683.
  Dates de début de certification de 2023 à 2026 (certification de trois
  ans : date de la certification en cours).
- L'annuaire ne contient que les exploitations **qui ont accepté d'y
  figurer** (description du jeu) : écrit dans chaque fait.
- Échantillon de 100 SIREN : 62 personnes morales (GAEC, EARL, SCEA…, presque
  toutes NAF 01), 35 entrepreneurs individuels (exclus), 1 public, 1 cessée.
  Soit ≈ 12 900 sociétés ajoutées par l'import des titulaires
  (`importer_titulaires: true`).
- Fait `certification_hve` (thème environnement, preuve officiel : liste du
  ministère, certification délivrée par des organismes certificateurs
  agréés), un par SIREN : nombre d'exploitations, date de la plus ancienne
  certification en cours, activités principales, vente directe. **Ni le nom,
  ni l'adresse, ni le site** (souvent ceux d'un exploitant). Date du fait :
  celle de l'annuaire, lue dans le titre de la ressource (1er juillet 2026).
  Lien : page du jeu de données (pas de fiche par exploitation). Non hérité.
- **Non vérifié** : si l'édition suivante remplacera le fichier dans la même
  ressource ou en créera une nouvelle (dans ce cas, mettre à jour l'adresse
  dans config/sources.yaml ; la date lue dans le titre le montrera).

## 2. Label « Relations fournisseurs et achats responsables »

- data.economie.gouv.fr (réexposé sur data.gouv.fr), jeu
  `liste-des-labellises-relations-fournisseurs-et-achats-responsables`,
  éditeur **Médiation des entreprises**, **Licence Ouverte v2.0 (Etalab)**,
  mise à jour du 02/12/2026. Export CSV de 16 945 octets, séparateur `;`.
- Champs : ORGANISATION, CATEGORIE (GE 82, PME 30, ETI 20, AP 20…),
  PERIMETRE, ACTIVITE, SIREN, DEPARTEMENT. Pas de date d'attribution.
- 154 lignes, 150 SIREN. Le SIREN est écrit avec des `?` à la place des
  espaces (« 431?476?001 ») ; 3 SIREN de 8 chiffres ont perdu leur zéro de
  tête (« 55?800?296 » = Fnac Darty, 055 800 296) : complétés seulement si la
  clé de Luhn est juste ; 1 SIREN de 10 chiffres (SPIE France) et 1 « NA »
  (filiale italienne) écartés.
- Fait `label_achats_responsables` (thème social, preuve officiel : liste
  publiée par le Médiateur des entreprises, service de l'État qui porte le
  label avec le Conseil national des achats), un par SIREN, avec le
  périmètre labellisé tel que publié (« COMPLET », « Achats indirects »,
  « TOUS ACHATS DU SITE DE CHARTRES »…). Non hérité : le label peut ne
  couvrir qu'une entité ou un périmètre d'un groupe. Titulaires importés.

## 3. Inclusion : SIAE, GEIQ, ESAT (data·inclusion)

- data.gouv.fr, jeu `referentiel-de-loffre-dinsertion-sociale-et-professionnelle-data-inclusion`,
  **GIP Plateforme de l'inclusion**, **Licence Ouverte 2.0**, mise à jour
  quotidienne. Fichier des structures : CSV 64 Mo (trop gros pour la règle
  des 50 Mo), **classeur xlsx 21 Mo** retenu (lu par imports/xlsx.py, sans
  dépendance), ressource `fad88958-c9a7-4914-a9b8-89d1285c210a`, version du
  21/12/2026, SHA-256 `9487aeaf0667…`. (Parquet 26 Mo : demanderait pyarrow.)
- Schéma data·inclusion v1 : `siret` (« un numéro SIRET associé à la
  structure »), `source`, `lien_source`, `reseaux_porteurs` (liste de
  108 valeurs, dont `aci`, `ai`, `ei`, `etti`, `eiti`, `geiq`, `esat`, `ea`,
  `eatt`).
- 85 755 structures, de 13 sources. Avec un type d'emploi inclusif :
  emplois-de-linclusion 5 026, dora 1 737, finess 1 474. **Retenues** :
  emplois de l'inclusion (SIAE conventionnées par l'État, GEIQ) et FINESS
  (ESAT autorisés) ; **écartée** : Dora (structures décrites par elles-mêmes
  ou par des partenaires). 6 500 structures, 428 sans SIRET, 3 744 SIREN :
  ACI seuls 1 709, EI 818, ESAT 572, GEIQ 220, ETTI 218, ACI et EI 152,
  EITI 18… Entreprises adaptées : 3 seulement (pas de liste nationale dans le
  référentiel), associations intermédiaires : 5.
- Échantillon de 100 SIREN : 62 associations, 29 sociétés ou autres
  personnes morales, 9 publics (CCAS, communes) ; NAF 88 (action sociale) 39.
  Titulaires importés (≈ 3 700 entités, dont ≈ 2 300 associations).
- Faits, un par SIREN et par nature (thème social, preuve officiel) :
  `insertion_activite_economique` (ACI, AI, EI, ETTI, EITI), `geiq`,
  `travail_protege` (ESAT, EA, EATT) ; le texte donne les types et leur
  nombre, et la source (« d'après les emplois de l'inclusion » ou « d'après
  FINESS »). Le nom des structures n'est pas repris. Lien : fiche de la
  structure sur les emplois de l'inclusion (`lien_source`, vérifiée :
  redirige vers plateforme.inclusion.gouv.fr) ; pour FINESS, page du jeu de
  données (la fiche FINESS publique n'a pas pu être vérifiée).
- GEIQ : appellation attribuée chaque année par une commission où siègent
  trois représentants de l'État et trois de la Fédération française des GEIQ
  (Observatoire des GEIQ 2023). Le texte réglementaire n'a **pas pu être
  relu** ; preuve « officiel » retenue parce que la liste vient d'un
  opérateur public.

## 4. INAO, Agence Bio, Tourisme & Handicap

- **INAO** : sept jeux publiés (référentiel des produits sous SIQO, aires
  géographiques, délimitation parcellaire des AOC viticoles…), **aucune
  liste des opérateurs habilités** (AOP/AOC, IGP, Label Rouge, STG). Une note
  méthodologique de l'INRAE (réseau ODR) dit que l'INAO tient ces listes et
  qu'elles ont été « sirétisées », mais elles ne sont pas publiées en
  données ouvertes. **Non importé.**
- **Agence Bio** (point 6 de la demande) : le fichier ne donne, en plus de
  ce qui est déjà repris, que la colonne ACTIVITES (production 61 813,
  préparation 42 050, distribution 21 436, stockage 7 153, importation 904,
  exportation 551, restauration 174, transport 4), **déjà écrite dans le
  texte** du fait `certification_bio`. Le détail des productions (catégories
  de produits) n'existe que dans l'API Professionnels BIO, par opérateur
  (85 000 requêtes) : non repris.
- **Tourisme & Handicap** (label de l'État, DGE) : jeu actuel
  `etablissements-labellises-tourisme-et-handicap` sans licence déclarée
  (`license: None`, « notspecified » sur data.gouv.fr) et **sans SIRET** ;
  l'ancien jeu sous Licence Ouverte avec SIRET est marqué « [To-Delete] »
  (février 2026, plus mis à jour). **Non importé** ; à revoir si la DGE
  republie avec une licence et le SIRET.
- **Qualiopi**, Qualité Tourisme : qualité de service, pas un engagement
  éthique : non retenus.

## 5. Labels privés et agréments sans liste ouverte

Vérifié le 23/12/2026 sur le site de chaque label (annuaire, mentions
légales, conditions d'utilisation) et sur data.gouv.fr. Aucun ne publie de
liste de titulaires sous licence ouverte ; la plupart réservent
expressément la reproduction ou l'extraction. **Aucun n'est importé.**

| Label | Liste ou annuaire | Conditions | SIRET | Raison |
|---|---|---|---|---|
| Commerce Équitable France | pas d'annuaire des titulaires (collectif) | « Tous les droits de reproduction sont réservés » | non | pas de liste, droits réservés |
| Biopartenaire | espace adhérent seulement | reproduction interdite sauf autorisation écrite | non | pas de liste ouverte |
| Agri-Éthique | liste de produits, pas d'entreprises | reproduction non autorisée à des fins commerciales | non | idem |
| Demeter | demeter.fr, carte des adhérents (≈ 330) | utilisation « à des fins autres que personnelles et non commerciales » interdite | non | non commerciale |
| Nature & Progrès | natureetprogres.org, annuaire (export PDF, YesWiki) | aucune licence affichée (droits réservés par défaut) | non | pas de licence ; à demander à l'association |
| Bio Cohérence | biocoherence.fr/annuaire | « droit d'usage privé », rediffusion interdite | non | droits réservés |
| Max Havelaar / Fairtrade | pas de liste française | copie pour usage personnel non commercial | non | non commerciale (annuaire FLOCERT non consulté) |
| Fair for Life | fairforlife.org, partenaires labellisés ; annuaire Ecocert | reproduction et exploitation interdites | non | droits réservés |
| Ecocert | certificat.ecocert.com (recherche unitaire) | reproduction interdite (CGU) | — | droits réservés |
| Bleu-Blanc-Cœur | pas d'annuaire d'entreprises | reproduction interdite sans accord écrit | non | idem |
| Lucie, label Numérique responsable | agence-lucie.com/fr/labellise | copie interdite sans autorisation écrite | non | idem |
| Engagé RSE (AFNOR) | vérification certificat par certificat | « toute extraction ou réutilisation des données » interdite | — | idem |
| Imprim'Vert | imprimvert.fr, annuaire (1 500 à 2 200 imprimeurs) | autorisation préalable pour toute reproduction | non | idem |
| PEFC | pefc.org/find-certified | API « sous licence, soumis à un abonnement annuel » | non | payant, non ouvert (conditions de data.pefc.org illisibles : domaine injoignable) |
| FSC | search.fsc.org | « Bulk downloads […] are not allowed under the terms of use » | non | extraction interdite |
| B Corp | — | — | — | déjà écarté (docs/mesure-engagements.md) |

Agréments et listes publiques examinés en plus :

- **Agrément ESUS** : la DG Trésor publie une « liste nationale des agréments
  ESUS » (fichier Excel, economie.gouv.fr/dgtresor), environ 2 900 agréments
  fin 2024 d'après une source tierce ; rien sur data.gouv.fr. La page et le
  fichier ont renvoyé **HTTP 403** aux requêtes automatiques le 23/12/2026 :
  licence et présence du SIRET **non vérifiées**. À ouvrir à la main ou à
  demander (esus-contact@dgtresor.gouv.fr) ; si la liste est sous Licence
  Ouverte avec SIREN, elle s'ajoute en quelques lignes à
  imports/engagements.py.
- **Entreprises adaptées** : pas de liste nationale publiée par le ministère
  du Travail ; 3 seulement dans data·inclusion. Le jeu « Données des
  entreprises utilisées dans l'Annuaire des Entreprises » (data.gouv.fr,
  Licence Ouverte 2.0) porte `est_siae` et `type_siae` (EA, EATT, ESAT,
  ACI…, source : le marché de l'inclusion), mais pèse 820 Mo (CSV
  compressé) : au-delà de la limite. L'API Recherche d'entreprises compte
  5 875 SIREN `est_siae` ; parcourir l'API par ce filtre (≈ 240 requêtes)
  serait possible : **proposé, non fait**.
- **Signataires de la Charte relations fournisseurs et achats responsables**
  (Médiation des entreprises) : 3 388 lignes (SIREN, ORGANISATION), 3 336
  SIREN de 9 chiffres, sans date de signature. Licence « lov2 » sur
  data.gouv.fr mais **aucune licence** dans les métadonnées de
  data.economie.gouv.fr (source du fichier) : contradiction à lever avant
  import. Une signature est un engagement déclaré par l'entreprise : nature
  à créer avec la preuve `reconnu`. **Proposé, non importé.**

## Ce qui n'a pas pu être vérifié

- Les volumes réels de faits rattachés : l'import complet n'a pas été lancé
  (règle : ne pas écrire l'index local) ; ils figureront au rapport d'import
  (`## Engagements et reconnaissances`).
- La stabilité de l'adresse de la ressource HVE d'une édition à l'autre.
- Le texte réglementaire de l'appellation GEIQ ; une fiche publique stable
  par établissement FINESS.
