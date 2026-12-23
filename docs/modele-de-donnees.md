# Modèle de données

Code : `eticalsearch/modele.py`. Index : `eticalsearch/index.py`.

## Les quatre objets

| Objet | Champs | Remarques |
|---|---|---|
| **Entite** | `id`, `nom`, `genre`, `alias`, `identifiants` (qid, siren, lei, ean), `attributs` (par source), `sources` | `id` = `<genre>:<slug du nom>`, ex. `media:le-monde` : stable d'un import à l'autre. `genre` ∈ media, organisation, personne, marque, produit. |
| **Lien** | `id`, `de`, `vers`, `nature`, `part_min`, `part_max`, `qualificatif`, `valeur_brute`, `date`, `source`, `ids_source`, `part_possible`, `remarque` | « `de` détient ou contrôle `vers` ». `nature` ∈ capital, controle, participation, marque. `part_possible` : part plausible sous une condition dite (ex. aucun titre cédé depuis), affichée hachurée, jamais utilisée dans les calculs ; `remarque` : écart ou réserve à afficher. |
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
- **Sirene** (Insee, 1er déc. 2026) : une entité `organisation:siren-<SIREN>`
  par société des secteurs retenus et des holdings (`config/sources.yaml`), active,
  diffusible, personne morale. Identité seulement (`attributs.sirene` :
  activité, forme, création, effectif, catégorie) : ni lien ni fait de
  détention. Pas encore rapprochée des entités mdiplo (ex. le média « BFM TV »
  et la société éditrice « BFM TV » sont deux entités).
- **BODACC** (DILA, extraction du 18/12/2026) : un **fait** par annonce et
  par société connue citée (thème « juridique », nature `bodacc_<famille>`),
  texte officiel mis en forme sans interprétation, lien `url` vers
  l'annonce. Les autres sociétés connues citées sont dans `references`.
- **Registre national des entreprises** (INPI, consulté à la demande) : quand
  une fiche de société est ouverte, l'API du registre est interrogée (au plus
  10 requêtes par minute pour tout le site) et un **résumé** est gardé dans
  l'index `registre`, que les imports ne touchent pas. Il est fusionné à la
  lecture, sans rien remplacer (l'entité de l'import garde son nom) :
  - dirigeants actifs : entités `personne:rne-<slug>-<empreinte>` (nom et
    premier prénom seulement ; l'empreinte, calculée sur nom, prénoms, mois
    et année de naissance, reconnaît la même personne d'une société à
    l'autre ; la date n'est pas gardée) et faits `rne_role`, `rne_dirigeants` ;
  - **lien** `capital` [100, 100] seulement si la société déclare un associé
    unique qui est aussi son dirigeant et qu'elle n'a qu'un dirigeant ; sinon
    fait `rne_associe_unique` ;
  - mentions du greffe (`rne_observation`), sauf celles qui peuvent viser
    une personne (liste dans `config/inpi.yaml`) ;
  - actes et comptes déposés (`rne_acte`, `rne_comptes`) : type et date,
    lien vers data.inpi.fr, contenu jamais recopié.
  - apports lus dans les actes (`rne_apport`, sur les deux sociétés) et
    **lien** « au moins » de la société déposante vers la société dont elle a
    reçu des titres (`capital` [N/total, 100], ou `participation` non
    chiffrée si le total manque) ; détail dans `eticalsearch/inpi/actes.py`.
  Les rôles n'ont un libellé que si son sens a été vérifié sur un document
  officiel (`config/inpi.yaml`) ; sinon le code est affiché.
- **Open Food Facts** (export CSV figé par date et empreinte, ODbL 1.0) :
  produits vendus en France, lus en flux (`eticalsearch/imports/openfoodfacts.py`,
  mesure préalable dans `docs/mesure-open-food-facts.md`).
  - entités `marque:<slug>` (au moins `produits_min_par_marque` produits, ou
    reliées) ;
  - sociétés citées (`brand_owner`, propriétaire déclaré, rare ; `owner`,
    compte producteur qui publie la fiche) comparées par nom exact sans forme
    juridique (`cle_societe`) aux unités Sirene actives des activités
    `activites_proprietaires` (lues pendant le passage Sirene, ajoutées à la
    base si absentes) ;
  - **lien** `marque` société → marque, part non chiffrée, seulement si tous
    les produits qui citent une société citent la même et si une seule unité
    Sirene porte ce nom ; sinon **fait** `societes_open_food_facts` (thème
    capital) avec les sociétés citées et leur nombre de produits ;
  - produits `produit:ean-<code>` (code GS1 valide, `identifiants.ean`) d'une
    marque reliée et citant eux-mêmes la société, au plus 200 par marque et
    100 000 en tout ; lien `marque` marque → produit et fait
    `fiche_open_food_facts` (thème origine : lieu de fabrication, code
    emballeur tels qu'écrits, lien vers la fiche). Aucune image importée.
- **Open Beauty Facts, Open Products Facts, Open Pet Food Facts** (bases
  sœurs, même format, ODbL 1.0) : même importeur, paramétré par la section de
  chaque base dans config/sources.yaml (`id` = identifiant de source, `site`,
  `colonnes` : `brands_en` au lieu de `brands`, activités NAF des sociétés
  rattachables) ; mesure dans `docs/mesure-open-beauty-facts.md`. Faits
  `societes_open_beauty_facts`, `fiche_open_beauty_facts`, etc. Une marque ou
  un produit de même identifiant dans plusieurs bases est une seule entité,
  complétée par chaque base (ses attributs, liens et faits restent ceux de sa
  source).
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

## Calcul des parts et des chaînes

Code : `eticalsearch/graphe.py` ; tests : `tests/test_parts.py`.

- **Chemin** : suite de liens de l'entité jusqu'à une **tête de chaîne**
  (entité sans détenteur recensé). Tous les liens sont parcourus, quelle que
  soit leur nature ou leur source ; chaque maillon garde sa source et sa date.
- **Part indirecte d'un chemin** : produit des parts, borne par borne, chaque
  maillon plafonné à 100 %. Un seul maillon non chiffré (« contrôle »,
  « participation ») et la part du chemin est « non chiffrée ».
- **Plusieurs chemins vers une même tête** : rendus séparément, jamais
  additionnés.
- **Boucle** (A détient B qui détient A, ou A se détient) : le chemin
  s'arrête, la boucle est rendue à part. Elle n'a pas de tête de chaîne.
- **Incohérence** : si les parts minimales des détenteurs directs d'une
  entité dépassent 100 %, c'est signalé, rien n'est corrigé. Cas réel : Les
  éditions Croque Futur, détenues à 100 % par Claude Perdriel *et* à 100 %
  par le Groupe Perdriel.
- **Limites** : 50 maillons par chemin, 1 000 chemins par entité ; au-delà,
  le résultat est marqué « tronqué » (aucun cas dans les données actuelles :
  au plus 5 chemins et 5 maillons).
- Une part « 0 % » écrite par la source reste 0 % : deux liens mdiplo sont
  « égal à 0.00% » (Renault → Groupe Perdriel, Ayant droit de Bernard Tapie →
  Groupe La Provence).
- Une part manquante dans la source n'est pas complétée : Le Monde libre est
  détenu à 27 % + 53 % d'après mdiplo, les 20 % restants n'y ont pas de
  détenteur.

Les liens de nature « marque » (étape 2) passeront par le même calcul : sans
pourcentage, ils rendront la part « non chiffrée ». À revoir à l'étape 2.

## Recherche

Code : `eticalsearch/recherche.py` ; tests : `tests/test_recherche.py`.

Une requête Elasticsearch faite de règles nommées et pondérées, de la plus
sûre à la plus approximative (voir l'en-tête du module pour les poids) :
identifiant exact (QID, SIREN, LEI, code-barres, espaces tolérés), nom exact,
alias exact, nom collé (« lemonde », « bfmtv »), expression complète, tous les
mots, même racine, fautes tolérées (1 faute de 3 à 5 lettres, 2 au-delà ;
la première lettre doit être juste), début de mot (saisie en cours).

Chaque résultat dit par quelles règles il a été trouvé ; `approximatif` est
vrai quand aucune règle sûre n'a joué, pour que l'interface l'indique.
Filtre facultatif par genre (media, organisation, personne, marque, produit).

Une recherche sans résultat ne dit rien du propriétaire : l'interface devra
le dire (« Aucune entité trouvée ne veut pas dire… »).

## Wikidata

- Identifiants : `organisation:siren-<SIREN>` si Wikidata donne un SIREN,
  sinon `organisation:wikidata-<Q>` ou `personne:wikidata-<Q>` ;
  `identifiants.qid` toujours renseigné ; `attributs.wikidata` : `qid`,
  `pays`, `description`, `maison_edition`.
- Liens : `wikidata:<Q détenu>:<P749|P127>:<Q détenteur>` ; part chiffrée
  (P1107) → nature `capital`, sinon `controle` avec le qualificatif
  « société mère » ou « propriétaire ».
- Fait `detenteurs_wikidata` (thème capital) : détenteurs selon Wikidata
  d'une société dont une autre source donne déjà les détenteurs.
