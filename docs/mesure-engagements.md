# Mesure : engagements et reconnaissances des sociétés (23/12/2026)

But : montrer, au même niveau que les reproches, ce qu'une société a fait
d'éthique et qui est **vérifiable** : statut inscrit dans un registre public,
label ou certification attribués par un organisme agréé ou par l'État. Pas de
note ni de classement : un fait daté, sourcé, avec un lien.

Règles appliquées à chaque source : licence ouverte compatible ODbL,
rattachement par le SIREN seulement (jamais par le nom), aucune personne
physique (les entrepreneurs individuels ne sont pas dans la base : aucun fait
ne peut s'y rattacher), téléchargements de moins de 50 Mo.

Comptages faits le 23/12/2026 sur les fichiers publiés ce jour-là ; part
rattachable estimée sur des échantillons tirés au hasard (graine fixe),
classés par l'API Recherche d'entreprises (api.gouv.fr, une requête toutes
les 0,5 s) selon les règles d'import de Sirene (config/sources.yaml :
secteurs, holdings, consommation, grandes entreprises). La règle « un
établissement dans un secteur suivi » n'a pas pu être appliquée à
l'échantillon (stock des établissements non téléchargé) : les parts
rattachables sont donc des minimums.

## Résumé

| Source | Licence | Taille | Lignes | SIREN distincts | Rattachables (estimation) | Importée |
|---|---|---|---|---|---|---|
| Sirene : société à mission | Licence Ouverte 2.0 | (stock déjà lu) | — | ≈ 2 760 actives | toutes (import étendu) | oui |
| Sirene : ESS | Licence Ouverte 2.0 | (stock déjà lu) | — | — | celles déjà retenues | oui (faits), import étendu proposé |
| Agence Bio | Licence Ouverte 2.0 | 8,3 Mo | 87 908 | 85 252 | ≈ 29 % (44/150) | oui |
| Entreprises du patrimoine vivant | Licence Ouverte 2.0 | 0,8 Mo | 1 266 | 1 239 | ≈ 44 % (35/80), toutes avec l'import étendu | oui |
| Écolabel européen (ADEME) | Licence Ouverte 2.0 | 1,4 Mo | 4 717 | 492 | 28 % des fabricants (25/88), toutes avec l'import étendu | oui |
| B Corp (B Lab) | aucune licence ouverte trouvée | — | — | — | — | **non** |
| Origine France Garantie | aucune donnée ouverte | — | — | — | — | **non** |
| RGE (ADEME) | Licence Ouverte | 155 606 lignes | — | — | bâtiment, hors secteurs | non (proposé plus tard) |

## 1. Sirene : société à mission, économie sociale et solidaire

- Dessin du fichier StockUniteLegale (version 3.11, data.gouv.fr,
  `stockunitelegale-311-dessin-de-fichier.csv`, lu le 23/12/2026) :
  - `economieSocialeSolidaireUniteLegale` : « Appartenance au champ de
    l'économie sociale et solidaire », 1 caractère, liste de codes ;
  - `societeMissionUniteLegale` : « Appartenance au champ des sociétés à
    mission », 1 caractère, liste de codes.
  Valeurs vues dans le stock : `O`, `N` ou vide ; seule `O` crée un fait.
  La description détaillée des valeurs renvoie à la documentation de l'API
  Sirene (sirene.fr inaccessible le 23/12/2026 : **non vérifié** au-delà du
  dessin de fichier).
- Aucune date d'inscription dans le stock : la date du fait est celle des
  données Sirene (1er décembre 2026), écrite dans le texte.
- Volumes (API Recherche d'entreprises, unités actives) : 2 757 sociétés à
  mission ; ESS hors associations et fondations, avec salariés : ≈ 16 700,
  par catégorie juridique : 5710 (SAS) 5 258, 5499 (SARL) 3 173, 5458 1 140,
  6317 1 132, 6596 1 033, 5460 997, 6316 897, 5560 565, 8210 (mutuelles)
  410, 5558 231, 5195 208, 6595 198… (comptage par code, 75 codes
  interrogés ; les libellés exacts des codes coopératifs n'ont pas été
  relus).
- Faits : `societe_a_mission` (thème juridique) et
  `economie_sociale_solidaire` (thème social), rubrique engagement, preuve
  officiel, pour **toute** entité de la base qui a des données Sirene, lien
  vers la fiche de l'Annuaire des entreprises.
- **Import étendu** :
  - sociétés à mission de toute activité, **activé**
    (`toutes_activites_societes_a_mission: true`) : ≈ 2 760 sociétés de plus
    (0,3 % de la base), toutes intéressantes pour « qui possède quoi » ;
  - ESS employeuses hors associations (coopératives, SCOP, SCIC, mutuelles) :
    ≈ 16 700 sociétés, **proposé, non activé** : une part notable relève de
    la banque mutualiste et de la coopération agricole (codes 63xx, 65xx),
    hors des secteurs choisis jusqu'ici (banques écartées le 23/12/2026).
    À décider ; il suffirait d'une règle de plus dans sirene.py.
  - associations ESS : non (plusieurs centaines de milliers).
- `heritee` : voir config/faits.yaml. Société à mission : **vrai** (la
  mission est souvent celle du groupe ; montrée chez les filiales avec la
  mention « chez le détenteur », comme un reproche fait au détenteur ; une
  filiale n'est jamais dite « à mission » elle-même). ESS : **faux** (tient
  aux statuts de la société elle-même).

## 2. Agence Bio : « Professionnels engagés en BIO »

- data.gouv.fr, jeu `professionnels-engages-en-bio`, producteur Agence Bio,
  **Licence Ouverte 2.0**, mise à jour quotidienne. Fichier
  `operateursbio.csv` (8,3 Mo, séparateur `;`), adresse stable
  `https://www.data.gouv.fr/api/1/datasets/r/657789db-d349-4554-aef6-eabde4bd1c57`.
  Version lue : mise à jour du 22/12/2026, SHA-256 `59e96b530167…`.
- Champs : SIRET, NUMERO BIO, DENOMINATION, CODE POSTAL SIEGE SOCIAL,
  DATEENGAGEMENT, ACTIVITES (production, préparation, distribution,
  stockage…), ORGANISME CERTIFICATEUR.
- 87 908 lignes (une par établissement), 712 sans SIRET valide, 85 252 SIREN.
  Organismes : Ecocert 48 755, Bureau Veritas 18 745, Certipaq 8 414… ;
  1 303 lignes « Dispense de certification » (sans date d'engagement) : dites
  telles quelles dans le texte, jamais « certifié ». 44 dates d'engagement
  en 2027 (dans le futur) : écrites telles quelles.
- Échantillon de 150 SIREN : 54 entrepreneurs individuels (36 %, exclus),
  51 personnes morales hors secteurs (presque toutes agricoles, NAF 01),
  44 retenues par les règles actuelles (29 %), 1 cessée. Soit environ
  25 000 sociétés de la base qui recevront un fait.
- Fait `certification_bio` (thème environnement), un par SIREN : nombre
  d'établissements notifiés, date du plus ancien engagement, activités,
  organismes certificateurs ; lien vers la page du jeu de données
  (l'annuaire de l'Agence Bio est une application sans adresse stable par
  opérateur : **non vérifié**). Non hérité.
- Import étendu (sociétés agricoles bio) : **non activé**, environ
  29 000 sociétés de plus ; à décider.
- Le champ DENOMINATION n'est pas repris (souvent le nom d'une personne pour
  un entrepreneur individuel).

## 3. B Corp (B Lab)

- Le jeu « B Corp Impact Data » publié par B Lab sur data.world a été
  **retiré le 13/07/2026** (page lue le 23/12/2026 : « no longer accessible or
  available for download »). Une copie sur Kaggle se dit sous CC BY-SA 4.0,
  mais rien sur une page de B Lab ne le confirme.
- L'annuaire bcorporation.net : conditions d'utilisation inaccessibles
  (HTTP 403 le 23/12/2026) ; aucune licence ouverte affichée.
- **Non importé.** À reconsidérer si B Lab publie une liste sous licence
  ouverte. Aucun SIREN dans ces données de toute façon (rattachement par le
  nom exclu).

## 4. Écolabel européen

- La base de la Commission européenne (ECAT) ne donne pas de SIREN. L'ADEME
  publie trois listes françaises, **Licence Ouverte 2.0**, mise à jour du
  07/12/2026 (data.ademe.fr, export CSV de l'API data-fair) :
  - `ecolabel-europeen-produits-certifies-en-france` : 4 282 produits,
    SIRET du **fabricant**, 128 licences, 88 SIREN (peintures 1 492, hygiène
    1 265, détergence 1 111, papier 326…) ;
  - `ecolabel-hebergement-touristique` : 427 hébergements, SIRET de
    l'établissement, 396 SIREN ;
  - `ecolabel-service-nettoyage` : 8 services, 8 SIREN.
  12 lignes sans SIRET valide (« N/A (Suisse) », cellule mal exportée…).
- Pas de date d'attribution des licences dans ces listes : la date du fait
  est celle de la mise à jour.
- Rattachables avec les règles actuelles : 25 des 88 fabricants (peintures
  20.30Z et papier 17.xx ne sont pas des secteurs importés), 1 hébergement
  sur 50. **Import étendu activé** pour les titulaires (≈ 490 sociétés).
- Fait `ecolabel_europeen` (thème environnement), un par SIREN et par
  liste : produits (types, marques, licences, organisme) ou hébergements
  (type, nom de l'établissement, licence). Non hérité.

## 5. Autres sources

- **Entreprises du patrimoine vivant** (label de l'État, DGE) :
  data.economie.gouv.fr, jeu `entreprises-du-patrimoine-vivant-epv`,
  **Licence Ouverte 2.0**, mise à jour du 26/10/2026, 1 266 lignes, SIRET,
  dates de labellisation et de fin (cinq ans), univers. 122 labels dont la
  date de fin est passée au 23/12/2026 : le texte le dit (« date dépassée à
  la mise à jour de la liste ») ; un label échu puis renouvelé n'est donné
  qu'une fois. Échantillon : 7 entrepreneurs individuels sur 80, 35 retenues.
  **Importé**, import étendu des titulaires activé (≈ 1 240 sociétés).
  Fait `entreprise_patrimoine_vivant` (thème origine), non hérité.
- **Origine France Garantie** (association Pro France) : aucune donnée
  ouverte trouvée sur data.gouv.fr ; **non importé**.
- **RGE** (Reconnu garant de l'environnement, ADEME, Licence Ouverte) :
  155 606 qualifications, surtout des artisans du bâtiment, hors des secteurs
  importés. Non importé ; à proposer si le bâtiment entre dans la base.
- Repérés sans mesure détaillée, à examiner : structures d'insertion par
  l'activité économique (≈ 5 500, liste du ministère du Travail), label
  « Relations fournisseurs et achats responsables ». L'index de l'égalité
  professionnelle est une **note** : exclu par principe.

## Ce qui n'a pas pu être vérifié

- Les valeurs possibles des deux variables Sirene au-delà du dessin de
  fichier (documentation de l'API Sirene injoignable).
- Une adresse stable par opérateur dans l'annuaire de l'Agence Bio.
- Les conditions d'utilisation de bcorporation.net.
- Les volumes réels de faits rattachés : l'import complet n'a pas été lancé
  (règle : ne pas écrire l'index local) ; ils figureront au rapport d'import
  (`## Engagements et reconnaissances`).
