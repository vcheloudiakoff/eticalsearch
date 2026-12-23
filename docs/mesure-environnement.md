# Faits environnementaux : mesure préalable (23/12/2026)

Question : quelles données publiques, sous licence ouverte, disent ce que les
sociétés font à l'environnement, et peut-on les rattacher sans deviner à une
société de la base (SIREN) ?

Réponse courte : **trois sources sont importées** (installations classées de
Géorisques, registre des émissions polluantes, bilans GES de l'ADEME), toutes
sous Licence Ouverte 2.0 et rattachées par SIREN ou SIRET, sans
rapprochement par le nom. **Un seul reproche officiel** en sort : les
arrêtés préfectoraux de mise en demeure publiés sur Géorisques. Le reste est
neutre (activités, déclarations, bilans). Une quatrième source, la liste
ADEME des producteurs « qui ne sont plus en conformité » (filières REP), est
mesurée et **proposée, pas importée** (règle à valider, voir plus bas).

« Base » ci-dessous = les 955 543 SIREN de `data/normalise/fusion.json` du
23/12/2026 (mdiplo, Sirene par secteurs, holdings, consommation, grandes
entreprises). Les sociétés industrielles (chimie, énergie, déchets…) n'y
sont en général pas : d'où l'option `ajouter_societes` (voir la fin).

Accès : User-Agent « Eticalsearch/0.1 (logiciel libre, AGPL-3.0) », au plus
une requête par seconde, rien de plus de 10 Mo téléchargé ici.

## 1. Installations classées (ICPE), Géorisques

- **Accès** : API `https://georisques.gouv.fr/api/v1/installations_classees`
  (sans clé), par département, pages de 100 (une page de 1 000 a été coupée
  par le serveur). Aucun export national complet téléchargeable : la page
  « bases de données » de Géorisques affichait « Erreur de chargement des
  données » le 23/12/2026 ; l'ancien jeu de data.gouv.fr (C. Quest) date
  de 2021.
- **Licence** : « Sauf mention contraire, tous les contenus de ce site sont
  sous licence etalab-2.0 » (pied de page de georisques.gouv.fr) ; les
  mentions légales renvoient à la Licence Ouverte. Compatible ODbL.
- **Taille** : **136 035 installations** (somme des 101 départements,
  23/12/2026). Réponses compressées (gzip) : environ 34 Ko par page, soit
  **≈ 46 Mo et ≈ 1 400 requêtes** pour tout récolter (25 à 45 min). Réduites
  aux champs utiles, environ 5 Mo sur le disque.
- **Fermeture annoncée** par Géorisques : du 24 (soir) au 27/12/2026 et du
  31/12/2026 au 03/01/2027. La récolte est datée `2026-12-28` dans
  config/sources.yaml ; elle reprend là où elle s'est arrêtée.
- **Champs** : SIRET de l'exploitant, code de l'installation (AIOT),
  commune, régime (autorisation, enregistrement, autres régimes, non ICPE),
  statut Seveso, état d'activité, IED, liste des inspections (date, rapport
  PDF), documents hors inspection (type, date, titre, lien PDF).

Échantillon complet de deux départements industriels, Seine-Maritime (76) et
Bouches-du-Rhône (13) :

| | 76 | 13 |
|---|---|---|
| installations | 2 855 | 2 012 |
| avec un SIRET | 2 633 | 1 786 |
| SIREN distincts | 2 197 | 1 458 |
| dont dans la base | 373 (17 %) | 326 (22 %) |
| Seveso seuil haut / bas | 44 / 28 | 45 / 24 |
| autorisation / enregistrement | 618 / 502 | 440 / 482 |
| documents « AP mise en demeure » + « Arrêté de mise en demeure » | 367 | 586 |
| installations avec au moins une mise en demeure | 229 | 305 |
| « AP levée de mise en demeure » | 96 | 1 |
| inspections / rapports publiés | 5 211 / 3 194 | 3 760 / 2 608 |

**Sanctions** : aucun type de document « sanction ». Les amendes et
astreintes administratives sont rangées sous « AP mise en demeure » ; seul
leur titre les nomme (« AP amende et astreinte administrative… »,
« APMD + amende… ») : 13 titres sur les deux départements, dont 11 sous un type « mise en demeure » (les seuls comptés). Les titres sont
libres et peuvent nommer des personnes : ils ne sont jamais affichés, on y
cherche seulement les mots « amende » ou « astreinte ».

**Rapports d'inspection** : PDF seulement, sans constat structuré ; leurs
titres contiennent souvent le nom de l'inspecteur (« 20260504_JeanP…_ ») :
non importés, seul leur nombre est gardé.

**Importé** (`eticalsearch/imports/icpe.py`), un fait par société au plus
pour chaque nature, jamais un par installation :

- `icpe_installations` (neutre) : installations en activité à autorisation
  ou enregistrement, ou Seveso ; nombre par catégorie, sites Seveso par
  commune (5 au plus). Sur l'échantillon : 332 faits.
- `icpe_mise_en_demeure` (**reproche, preuve officielle**, hérité par les
  filiales et marques) : nombre d'arrêtés, période, trois derniers (date,
  commune), titres mentionnant une amende ou une astreinte, levées publiées.
  Deux documents du même jour pour la même installation comptent pour un.
  Sur l'échantillon : 157 faits, 346 arrêtés, 3 avec amende ou astreinte
  dans le titre (sociétés de la base seulement).
- Réserve écrite dans chaque fait : les arrêtés sont rangés sous
  l'exploitant actuel ; un arrêté pris avant un changement d'exploitant peut
  viser l'exploitant précédent (vu : fiche de la Société Générale à Puteaux,
  arrêté de 2012 au nom de « NEXIMMO 46 »).
- Lien : fiche publique `georisques.gouv.fr/risques/installations/donnees/details/<AIOT>`
  (vérifié : la page donne le nom de l'exploitant pour un code valide).

Non mesuré nationalement : le nombre de faits pour toute la France (il faut
la récolte complète ; l'échantillon n'est pas représentatif, ce sont deux
départements très industriels).

## 2. Registre des émissions polluantes (IREP)

- **Accès** : une archive par année, `https://files.georisques.fr/irep/<année>.zip`
  (jeu data.gouv.fr 565c615fc751df0248aad371). **2025.zip : 7,8 Mo**,
  modifiée le 16/09/2026, SHA-256 `eb965b9c…c5ec` (figée dans
  config/sources.yaml).
- **Licence** : data.gouv.fr indique « Licence Ouverte » (fr-lo, v1.0) ; les
  fichiers sont servis par Géorisques (etalab-2.0). Compatible ODbL.
- **Champs** : `etablissements.csv` (identifiant = code AIOT de
  l'installation, **SIRET**, commune, APE), `emissions.csv` (milieu, polluant,
  quantité en kg/an ou « < seuil »), déchets produits et traités
  (dangereux, non dangereux, en t/an), prélèvements d'eau, rejets d'eau.

| Année 2025 | |
|---|---|
| établissements | 13 811, tous avec un SIRET |
| SIREN distincts | 9 434 |
| dont dans la base | 2 422 (26 %) |
| lignes d'émissions | 64 047, dont 57 062 « < seuil » (89 %) |
| établissements par société, au plus | 79 |

**Importé** (`eticalsearch/imports/irep.py`) : `irep_declaration`
(neutre), un fait par société et par année : établissements (communes),
rejets au-dessus du seuil de déclaration par milieu (8 au plus, les plus
grandes quantités d'abord ; les deux parts du CO2 ne sont pas répétées quand
le total est donné), nombre de déclarations « sous le seuil », déchets
produits. Chaque fait rappelle qu'un rejet au-dessus du seuil de déclaration
n'est pas un dépassement de valeur limite. Lien : fiche Géorisques de
l'établissement aux plus fortes émissions (pas de page IREP par
établissement trouvée : les adresses essayées répondent 404).

## 3. Bilans GES publiés (ADEME)

- **Accès** : jeu « Bilan GES » de data.ademe.fr (`bilan-ges`), API
  data-fair, mis à jour deux fois par mois. Le jeu de data.gouv.fr
  5db60fb28b4c412aa82e1447 est une recopie par un particulier, arrêtée en
  2023 : non utilisé.
- **Licence** : Licence Ouverte 2.0 (métadonnées du jeu).
- **Taille** : 12 362 bilans ; export complet 63 Mo, mais **0,9 Mo** (gzip)
  avec les seules colonnes utiles, demandées à l'API.
- **Données personnelles** : le jeu publie le nom, la fonction, le
  téléphone et le courriel du responsable du suivi. **Ces colonnes ne sont
  jamais téléchargées** (`bilans_ges.COLONNES`, test dédié).

| | |
|---|---|
| bilans par type | entreprise 8 702, établissement public 2 078, collectivité 802, État 426, association 354 |
| entreprises et associations lues | 9 056 bilans, 6 218 SIREN principaux |
| dont dans la base | 2 275 (37 %) |
| bilans consolidés (liste de SIREN couverts) | 758 bilans d'entreprise ; 4 287 SIREN cités, 2 061 dans la base |
| années de reporting | 2010 à 2026, surtout 2021 à 2024 |
| méthode | v5 : 5 436 ; v4 : 3 266 (entreprises) |
| lien vers le rapport complet | 432 bilans seulement |

**Importé** (`eticalsearch/imports/bilans_ges.py`) :

- `bilan_ges` (neutre) : le dernier bilan de la société (année, date de
  publication, méthode, total en tCO2e et par catégorie : 1 = directes,
  scope 1 ; 2 = énergie, scope 2 ; 3 à 6 = autres indirectes, scope 3),
  avec les années et totaux des bilans précédents et la réserve « totaux pas
  toujours comparables ». 2 275 faits avec la base du 23/12/2026.
- `bilan_ges_consolide` (neutre) : société comprise dans le bilan consolidé
  d'une autre, avec renvoi vers celle-ci. 1 647 faits.
- Lien : `bilans-ges.ademe.fr/bilans/consultation/<id>/fiche-identite`
  (route lue dans le code de l'application ; l'identifiant du jeu est bien
  celui de l'API de la plateforme. Le rendu de la page, en JavaScript, n'a
  pas été vu).

**Liste des sociétés soumises qui n'ont pas publié** : cherchée (ADEME,
ministère, data.gouv.fr, data.ademe.fr), **non trouvée**. Le préfet peut
infliger une amende, mais aucune liste n'est publiée. Aucun reproche n'est
donc tiré de l'absence d'un bilan, et la note de la source le dit.

## 4. Autres sources mesurées

**REP, producteurs « qui ne sont plus en conformité »** (ADEME,
`x8bwzk12ss7s0ffmtdprwv1e`, Licence Ouverte 2.0, mis à jour chaque jour,
17,5 Mo) : 118 314 lignes, dont 18 443 de sociétés françaises (identifiant =
SIRET), 16 126 SIREN, **4 494 dans la base**. Motifs : signalement
(58 004 lignes en tout ; 3 045 pour la base), « autre » (54 003 ; 938),
changement d'éco-organisme (2 335 ; 966), fin de contrat (3 576 ; 134), fin
de délégation (340 ; 12). L'ADEME précise que la perte de conformité est
« à l'appréciation et à la seule initiative de l'éco-organisme ».
**Non importé** : un changement d'éco-organisme ou une fin de contrat n'est
pas un manquement, et la société peut s'être réinscrite depuis. Proposition
à valider : reproche (preuve officielle) seulement pour le motif
« signalement », et seulement si la société n'a plus d'identifiant unique
valide dans la même filière (jeu `rep-producteurs-idu`, 307 753 lignes,
33 Mo). La liste des adhérents des éco-organismes (`7xrfi2s5qbywcv7ac-o6yf8z`)
pourrait donner un fait neutre « adhérente de tel éco-organisme ».

**Non mesurés** (pistes, rien vérifié au-delà) :

- ASN(R), sûreté nucléaire : seul un flux RSS est publié sur data.gouv.fr ;
  pas de décisions structurées par SIREN trouvées.
- Agences de l'eau : rien trouvé sur data.gouv.fr (« redevances »).
- Registre européen des quotas d'émission (EUTL) : émissions vérifiées par
  installation, sans SIREN ; rattachement à faire par le code de
  l'installation, non étudié.
- Sites et sols pollués (InfoSols, ex-BASOL) : jeux régionaux, SIRET non
  vérifié.

## Sociétés ajoutées depuis Sirene (`ajouter_societes`)

Sans ajout, seules 18 à 37 % des sociétés citées sont dans la base. Avec
`ajouter_societes: true` (config/sources.yaml), les sociétés citées sont
importées de Sirene quelle que soit leur activité, avec les mêmes filtres
(actives, diffusibles, personnes morales), comme pour Open Food Facts.
Mesuré sur le stock Sirene du 01/12/2026 :

| Source | citées, absentes de la base | retenues | écartées : personne physique / cessée / autre |
|---|---|---|---|
| bilans GES | 3 943 | 3 724 | 8 / 198 / 3 |
| IREP 2025 | 7 012 | 6 405 | 285 / 218 / 4 |
| ICPE (76 et 13 seulement) | 325 | 277 | 8 / 37 / 3 |

Pour les installations classées, seules les sociétés qui ont un site Seveso
en activité ou une mise en demeure publiée sont ajoutées (toutes les
exploitantes feraient plusieurs dizaines de milliers de sociétés, surtout
des élevages et des carrières). Environ 10 400 sociétés ajoutées en tout
hors ICPE ; le nombre pour l'ICPE nationale n'est pas mesuré.
