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

### Données plus récentes que mdiplo (vérifié le 18/12/2026)

La carte du Diplo est en **version 21.1 (décembre 2025)**, mais ses données
n'ont pas été republiées sur GitHub (demande ouverte depuis le 02/01/2026,
sans réponse). Personne n'a repris le travail. Décision du 18/12/2026 :
on garde mdiplo comme ossature et on ajoute **dès l'étape 1** deux sources
plus récentes (l'Arcom a ensuite été reportée, voir §6) :

| Source | Contenu | Date | Rôle |
|---|---|---|---|
| Arcom, base de transparence (préfiguration EMFA), XLSX | toutes les radios et télés hertziennes : propriétaires directs et indirects en texte libre, pourcentage dans moins de 3 % des lignes (voir §6) | 18/07/2025 | **reportée le 18/12/2026** : pas de licence ouverte |
| data.gouv.fr « Médias français : qui possède quoi ? » (jeu publié par une personne privée), CSV `media-fr.csv` | média → propriétaire final, recopié de la carte v21.1 | 24/02/2026 | contrôle : signale les changements de propriétaire depuis 2024 |

Règles :
- Aucune source n'en écrase une autre. Si le propriétaire final diffère
  entre mdiplo, l'Arcom et la carte 2025, la fiche affiche le désaccord
  avec les trois sources et leurs dates.
- Le rapprochement entre ces trois sources se fait sur le nom normalisé,
  faute d'identifiant commun : chaque rapprochement est listé dans un
  fichier `config/rapprochements.yaml` relu à la main, jamais deviné.
- Un lien ou propriétaire sans pourcentage est affiché « part non chiffrée ».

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
│   ├── peremption.yaml         # seuils et messages d'ancienneté par source
│   ├── rapprochements.yaml     # correspondances de noms entre sources, relues à la main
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
│   │   ├── mdiplo.py           # étape 1 : chaîne et pourcentages (déc. 2024)
│   │   ├── arcom.py            # étape 1 : radios et télés (juil. 2025)
│   │   ├── carte2025.py        # étape 1 : propriétaire final, carte v21.1 (data.gouv.fr)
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
1. Modèle de données, imports mdiplo, Arcom et carte 2025, index Elasticsearch.
2. Calcul des parts + tests (dont : cycle dans le graphe, « contrôle » sans
   pourcentage, chemins multiples).
3. Recherche tolérante + tests.
4. API et fiche : têtes de chaîne, chaîne maillon par maillon, même
   portefeuille, faits propres et hérités, ancienneté des maillons,
   désaccords entre sources.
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

### Après l'étape 1 : les entreprises hors médias (décidé le 18/12/2026)

Constat (test manuel « eyrolles ») : une maison d'édition est absente des
sources médias. Wikidata connaît Eyrolles (Q3062796) mais sans propriétaire
(ni P127 ni P749). Le registre public identifie GROUPE EYROLLES SA (SIREN
775 662 604) et ses dirigeants, mais pas ses actionnaires : la liste des
actionnaires d'une société non cotée n'est pas publique, et le registre
des bénéficiaires effectifs n'est plus ouvert depuis 2022.

Décisions :
- **Import Sirene par secteurs** (Insee, Licence Ouverte 2.0), à l'avance,
  jamais d'interrogation en direct : les recherches ne quittent pas le
  serveur. Premiers secteurs : édition, presse, radio, télévision ; liste
  dans `config/sources.yaml`.
- **Ordre** : registre d'abord (trouver et identifier l'entreprise), puis
  l'étape 3 (repli web ciblé sur « qui possède »), puis Wikidata.
- Les entrepreneurs individuels (personnes physiques) ne sont pas importés.
- **BODACC** (DILA, Licence Ouverte), décidé le 18/12/2026 : annonces
  légales des sociétés connues, en faits datés avec lien vers l'annonce.
  Dépôts de comptes exclus (sans contenu). Ne donne jamais les actionnaires.
- Dirigeants : **non importés pour l'instant** comme entités (ils
  apparaissent dans le texte des annonces BODACC, tels que publiés). Source et licence du champ
  « dirigeants » de l'API Recherche d'entreprises non vérifiées ; un
  dirigeant n'est de toute façon pas un propriétaire.

Comptes annuels (vérifié le 18/12/2026, via data.gouv.fr) :
- Jeu INPI « Documents et comptes des entreprises », **Licence Ouverte 2.0**,
  donnée de forte valeur (règlement d'exécution UE 2023/138). Contient les
  états financiers « y compris la liste des participations, des entreprises
  filiales et des entreprises associées […] et la fraction du capital
  détenue ». C'est la seule source ouverte qui donne des **parts de capital**
  d'une société non cotée, lues dans les comptes de la société qui détient.
- Accès par l'API de data.inpi.fr **après création d'un compte** (sans
  validation). La ressource CSV listée sur data.gouv.fr est vide (0 ligne).
- Les comptes déclarés confidentiels ne sont pas diffusés.
- Non vérifié (data.inpi.fr et Légifrance refusent les accès automatisés) :
  format exact (PDF seuls, ou données structurées ?), quotas, et si la loi
  impose à l'annexe de nommer la société mère consolidante.
- L'API « Actes et bilans » du bouquet API Entreprise est réservée aux
  administrations : non utilisable.

Registre national des entreprises (RNE, INPI), vérifié le 18/12/2026 sur
la « Licence de réutilisation des informations du RNE » (2024, homologuée) :
- Réutilisation gratuite, commerciale ou non, mondiale, illimitée ; copie,
  transformation, combinaison et publication autorisées (art. 2.1, 2.2).
- Obligations : citer la source et la date de dernière mise à jour ; ne pas
  suggérer de caution de l'INPI ; ne pas induire en erreur (art. 2.4, 4.4).
- Art. 2.5 → article A.123-69 du code de commerce (lu le 18/12/2026, en
  vigueur depuis le 21/01/2009) : ne peuvent être utilisés comme critères de
  recherche 1° la capacité des personnes ; 2° les sanctions personnelles ou
  patrimoniales des procédures collectives visant commerçants ou dirigeants ;
  3° les mesures d'incapacité ou d'interdiction de gérer ; 4° les poursuites
  et sanctions pénales. La recherche par nom reste permise. **Règle du
  projet** : aucune recherche ni aucun filtre sur ces informations, quelle que
  soit la source (BODACC compris) ; le texte des faits n'est pas indexé pour
  la recherche.
- Art. 3, RGPD : n'afficher que nom et rôle, jamais date de naissance ni
  commune. Le masquage des PDF par l'INPI est incomplet (essai : date de
  naissance et adresse non masquées dans un rapport d'apport) : ne jamais
  republier les PDF ni en recopier des extraits ; lien vers data.inpi.fr.
- API RNE testée le 18/12/2026 (accès demandé, accordé automatiquement) :
  connexion identifiant + mot de passe sans double authentification ;
  sociétés anciennes servies (pas seulement le flux) ; fiche JSON (dont
  indicateurAssocieUnique, pouvoirs), liste des actes typés (typeRdd :
  type d'acte et décision), comptes (C sociaux, K consolidés), comptes saisis
  en JSON, PDF téléchargeables. Aucun quota visible dans les en-têtes ; la
  documentation (v3.0, janv. 2024) cite un code 429 « quotas journaliers ».
  La recherche par dénomination (« contient ») est inutilisable pour nous :
  684 résultats en vrac pour « EYROLLES », dont des entrepreneurs individuels.
- **Décidé le 18/12/2026** : consultation **à la demande**. Ouvrir la fiche
  d'une société de la base déclenche sa consultation (file unique, 10
  requêtes/min ; **remplacé le 22/12/2026** : ouvrir une fiche n'interroge
  plus le registre, voir « Accès au registre » plus bas) ; le résumé est gardé sur le serveur pour tous (index
  `registre`, hors imports), redemandé après 90 jours. Rien de ce que tape ou
  ouvre une personne n'est enregistré. Lecture des PDF par règles fixes
  (pypdf, BSD) validée ; reconnaissance de texte (Tesseract) écartée pour
  l'instant, à revoir après mesure de la part de PDF scannés (adoptée le
  22/12/2026, branchée le 23/12/2026 : voir « Reconnaissance de texte des scans »).
- Codes de rôle (roleEntreprise) : aucune table officielle trouvée dans la
  documentation v3.0. Vérifiés en recoupant le registre et des annonces
  BODACC nommant les mêmes personnes ou sociétés : 51 Président du conseil
  d'administration, 65 Administrateur (libellé renvoyé par l'API), 70
  Directeur général délégué, 71 et 72 Commissaire aux comptes titulaire et
  suppléant, 73 Président. Les autres sont affichés avec leur code. Les
  commissaires aux comptes ne comptent pas comme dirigeants pour la règle de
  l'associé unique (`config/inpi.yaml`).
- Dépôts du guichet unique (depuis 2023) : type dans `libelle`, pas dans
  `typeRdd`.
- **Lecture des actes (18/12/2026)** : jusqu'à 5 actes par société (rapports
  d'apport, apports, augmentations de capital, statuts), lus en mémoire par
  pypdf, jamais écrits sur disque. Une règle : « apport de N titres de la
  société X (SIREN) » dans un acte déposé par B → lien B → X « au moins »
  N / total (total lu juste après le SIREN de X), ou part non chiffrée si le
  total manque. Nombre en lettres et en chiffres comparés ; en cas d'écart,
  la valeur la plus basse sert de borne et l'écart est affiché. Essai réel :
  F.E.H → Groupe Eyrolles (apports de 3 159 actions le 14/05/2024 et 3 915 le
  12/05/2026, sur 63 180). Actes scannés : signalés, non lus ; sur Éditions
  Eyrolles, les 4 actes lus (2014-2018) sont scannés.
- **Organisations de mdiplo rapprochées de leur SIREN (18/12/2026)** :
  table `mdiplo_sirene` de `config/rapprochements.yaml`, relue à la main.
  Candidats cherchés dans l'annuaire des entreprises
  (recherche-entreprises.api.gouv.fr, au moment de la préparation
  seulement, jamais par le site), chaque SIREN revérifié. 33 « surs »
  appliqués : la fiche mdiplo prend l'identifiant `organisation:siren-…`,
  garde son nom et reçoit les données Sirene et du registre. 14
  « a_confirmer » non appliqués (nom différent, plusieurs sociétés
  possibles), 31 « sans » (étrangères, États, introuvables), raison donnée.
  Conséquence : les adresses des fiches de ces organisations changent.
- **Recherche par ISBN (étape 3, 18/12/2026)** : un ISBN tapé ou scanné
  (détecteur de code-barres du navigateur, `BarcodeDetector`, aucune
  bibliothèque tierce ; absent de Firefox et Safari : saisie seule) →
  éditeur par le plus long préfixe d'éditeur connu de Wikidata (P3035, 660
  éditeurs français) ; préfixe partagé (ex. 978-2-07, 5 éditeurs du groupe
  Gallimard) départagé par le nom d'éditeur de la notice BnF, sinon par
  celui qui détient les autres, sinon liste sans choix. Notice du catalogue
  général de la BnF (SRU, Licence Ouverte, conditions lues : source et date
  de récupération mentionnées) lue par le serveur à la demande, une requête
  par seconde au plus, rien de gardé. Essai sur 13 éditeurs : 8 retrouvés
  directement, 3 avec une liste à vérifier, 2 non retrouvés (Bayard
  jeunesse, Éditions du Rocher : pas de préfixe dans Wikidata).
- **Wikidata (étape 2, commencée le 18/12/2026)** : licence CC0 lue
  (Wikidata:Licensing). Graines : maisons d'édition (Q2085381, Q1320047) de
  pays France (2 054), puis leurs « organisation mère » (P749) et
  « propriétaire » (P127) en remontant (6 niveaux), meilleur rang seulement,
  déclarations closes écartées, part (P1107) et date (P585) gardées.
  Extraction par l'API classique (recherche, wbgetentities), une requête
  toutes les 2 s : le service SPARQL était saturé (délai dépassé même sur
  deux éléments) ; `maxlag` non utilisé (il suit aussi ce service). Gardée 7
  jours dans data/raw/wikidata. Règles : un élément avec SIREN rejoint
  `organisation:siren-…` ; sans SIREN, seulement par la section `wikidata`
  de rapprochements.yaml (noms identiques proposés, relus) ; les détenteurs
  d'une société déjà décrite par une autre source sont donnés à côté (fait
  `detenteurs_wikidata`), pas ajoutés à la chaîne. 263 liens ajoutés, 10 à
  côté ; 6 SIREN « à confirmer » de mdiplo confirmés (même SIREN, nom
  concordant). Non fait : les marques et produits hors édition.
- **Recherche visible pas à pas et compteur de requêtes (18/12/2026)** : la
  fiche montre en direct chaque société consultée, pourquoi (société
  ouverte, dirigeante, citée dans une mention, holding de même nom), l'étape
  en cours (fiche, documents, acte n sur 5) et ce qu'on y a trouvé. Déroulé
  gardé en mémoire seulement (SIREN et noms de sociétés), perdu au
  redémarrage. Les sociétés citées dans les mentions ne sont suivies que
  pour la société ouverte (plus haut, ce sont surtout des filiales
  absorbées). Compteur : au plus 10 requêtes sur toute minute glissante, en
  plus de l'espacement de 6 s ; heures de la dernière minute, compte du jour
  et refus de l'INPI gardés dans l'index `registre-compteur`, donc un
  redémarrage ne remet pas le compteur à zéro ; affiché sur la fiche.
- **Remontée de la chaîne (18/12/2026)** : après chaque consultation, les
  sociétés qui pourraient détenir celle-ci sont mises dans une file de fond,
  traitée après les demandes des visiteurs : sociétés dirigeantes (hors
  commissaires aux comptes), sociétés dont le SIREN est cité dans une
  mention d'apport, de cession ou de fusion, holdings de notre base
  (64.20Z, 66.30Z, 70.10Z) dont le nom contient les mots distinctifs du sien
  (au plus 3, sinon le nom est jugé trop courant). Profondeur 2, 5 pistes par
  société. Ce sont des pistes : seul ce que leur registre ou leurs actes
  prouvent est affiché. Essai réel : en ouvrant seulement Éditions Eyrolles,
  Groupe Eyrolles (dirigeante) et F.E.H (même nom) consultés en 2 min, chaîne
  complète jusqu'à Paul-Antoine Eyrolles.
- **Holdings dans Sirene (18/12/2026)** : 64.20Z, 66.30Z, 70.10Z ajoutés
  (≈ 385 000 sociétés, base à 404 691 entités) pour que les sociétés de tête
  soient trouvables et consultables. BODACC téléchargé pour les secteurs
  suivis seulement. L'API lit désormais les entités à la demande (cache) au
  lieu de tout garder en mémoire.
- Le registre indique « associé unique dirigeant personne physique » : pour
  une SASU ou une EURL, l'actionnaire est connu sans lire de PDF (essai :
  F.E.H, 985385574, détenue par son président).
- Compte : portail unique INPI Connect. CGU de data.inpi.fr (« Portail V 3 »,
  janvier 2023) lues le 18/12/2026 sur une copie enregistrée par l'utilisateur
  (le lien du formulaire est cassé, la page refuse les robots). Points utiles :
  - art. 6.1 : interdit l'extraction d'une partie « substantielle » des bases,
    soit plus de 10 % du flux annuel par an et/ou **plus de 10 requêtes par
    minute**. Non tranché : si cette limite vise aussi l'API (l'art. 6.4
    renvoie à la licence open data). **Règle du projet** : au plus 10
    requêtes par minute vers l'API, cache local, aucune requête répétée ;
  - art. 9.1 : informations ni altérées ni dénaturées, source et date de
    dernière mise à jour mentionnées (comme la licence) ;
  - art. 8.1 : lien profond permis si la source est mentionnée, ouverture
    dans une nouvelle fenêtre, pas de cadre (iframe) ;
  - art. 5.1 : la date de naissance diffusée est tronquée du jour et la
    commune de résidence peut figurer ; on n'importe ni l'une ni l'autre ;
  - art. 3 : usage « personnel pour ses besoins propres » du service de
    recherche ; la réutilisation relève de la licence (art. 4.4, 6.4).

### Entreprises de consommation dans Sirene (23/12/2026)

Le bilan du 23/12/2026 a montré que Biocoop, Decathlon ou Le Slip Français
étaient introuvables : seuls l'édition, l'audiovisuel et les holdings étaient
importés. Ajouté (`config/sources.yaml`, `consommation`), par groupes de la
NAF : industries alimentaires, boissons, tabac, textile, habillement, cuir,
cosmétiques, pharmacie, électroménager, meubles, jouets et articles de sport ;
commerce de gros de biens de consommation ; commerce de détail (vente à
distance seulement avec salariés) ; centrales d'achat (46.17A, 46.19A : Biocoop,
Galec, Coopérative U) ; détenteurs de marques (77.40Z : ITM Entreprises) ; et
les grandes entreprises (catégorie GE) de toute activité (Decathlon SE est en
68.20B). Base locale : 957 680 entités (contre 406 743), index de 320 Mo,
import en 4 min avec 4,3 Gio de mémoire au plus (conteneur d'import), sans
annonces BODACC pour ces sociétés.

Reste : une **enseigne** n'est pas le nom de sa tête de réseau. « Intermarché »
donne 922 magasins indépendants (nom d'usage « INTERMARCHE ») et pas ITM
Entreprises ; idem Leclerc (Galec), Super U (Coopérative U), Cultura
(Socultur). À traiter avec les marques (étape 2).

### Accès au registre (décidé le 22/12/2026)

Constat : la limite de 10 requêtes par minute était respectée, mais n'importe
quel visiteur déclenchait des consultations en ouvrant une fiche (jusqu'à 217
requêtes, environ 22 minutes du quota de tout le site, pour une seule fiche),
et la file n'avait pas de taille maximale. Décisions :

- **Visiteur** : ouvrir une fiche n'appelle jamais le registre ; il lit ce qui
  est en base. Bouton « Demander cette société » : le SIREN entre dans une
  liste d'attente plafonnée (`liste_max`, 200), sans doublon, sans rien
  enregistrer sur qui demande. Liste pleine : message clair, rien n'est
  ajouté.
- **Compteur visible par tous** (demandé le 22/12/2026) : nombre de demandes
  de la société, place dans la liste, remplissage de la liste, requêtes du
  jour face au plafond. Bouton « Je la demande aussi » ; un onglet ne compte
  qu'une fois (souvenir gardé dans l'onglet, jamais envoyé). L'ordre de
  traitement reste celui d'arrivée : cliquer beaucoup ne fait pas passer devant.
- **Liste d'attente** : index `registre-attente` (un document par SIREN :
  priorité, date de la demande, profondeur, société d'origine, nombre de
  demandes). Survit au redémarrage. Les pistes de remontée de la chaîne y
  vont aussi, après les demandes des visiteurs.
- **Tâche de fond** : traite la liste à 10 requêtes par minute au plus, dans la
  limite de `requetes_par_jour` (400, jour UTC ; une société n'est pas commencée
  si elle risque de dépasser le plafond). Prudent tant que l'INPI n'a pas
  répondu (voir le courrier prévu).
- **Administrateur** (Vincent seul) : mot de passe distinct de celui du site,
  dont seule l'empreinte (scrypt) est dans `.env` (`ADMIN_EMPREINTE`, générée
  par `python -m eticalsearch.admin`). Sans elle, administration fermée. Page
  `admin.html` : consultation immédiate (en tête de liste, hors plafond du jour,
  jamais au-delà de 10 par minute), y compris d'une société déjà consultée ;
  retrait d'une société ; suspension de la liste (gardée au redémarrage).
  Contrôle côté serveur sur chaque route `/api/admin/…` ; cookie de session
  HttpOnly, Secure, SameSite=Strict, sessions en mémoire (12 h) ; origine
  vérifiée ; après 5 mauvais mots de passe en 15 min, connexion refusée 15
  min pour tous (aucune adresse enregistrée).
- Particuliers actionnaires (à faire relire, RGPD) : ne nommer que les
  dirigeants déclarés et les personnes déjà connues publiquement ; sinon
  « 3 particuliers, 40 % ».
- PDF scannés : reconnaissance de texte (Tesseract) acceptée à la collecte,
  puisque le public ne l'utilise pas.
- Publication : essai en local d'abord, avant de pousser sur GitHub.

### Mesure sur 30 sociétés (décidée le 22/12/2026)

Première étape de l'enrichissement de l'actionnariat : savoir, chiffres à
l'appui, ce que le registre et les documents déposés permettent d'apprendre,
avant d'ajouter des règles à la remontée de la chaîne.

- **Échantillon** (choisi par Vincent, `config/mesure.yaml`) : médias (CNews,
  BFM TV, Quotidien/Bangumi, Slash/France Télévisions), médias indépendants
  (Vakita/Impact Infos Action Entraide, Vert), commerce (Carrefour, Intermarché,
  Super U, E.Leclerc, Action, Fnac Darty, Boulanger, Jardiland), librairies
  (Cultura, Gibert Joseph, Decitre, Furet du Nord), alimentaire bio et non bio,
  marques diverses ; plus Les Mousquetaires et Carrefour France (ajoutés pour
  arriver à 30). SIREN vérifiés dans l'annuaire des entreprises et, pour Vakita
  et Vert, dans leurs mentions légales.
- **Ce qui est lu**, par règles fixes (aucune IA) : fiche et liste des
  documents (dont le nombre d'actes et de comptes **confidentiels**, comptés et
  non lus), jusqu'à 5 actes (texte ou scan, règle « apport de titres »), et les
  derniers comptes sociaux et consolidés publics (`eticalsearch/inpi/comptes.py`) :
  société consolidante, filiales et participations, dispense de consolidation,
  demande de confidentialité, SIREN valides (clé de Luhn) cités près de ces
  passages. Seuls des nombres et des SIREN de sociétés sont gardés (index
  `registre-mesures`) ; ni extrait, ni nom de personne.
- **Scans** : signalés, pas lus pendant la mesure. **Décidé le 22/12/2026,
  après la mesure** (73 % des actes lus sont scannés) : Tesseract, version
  récente (réseau de neurones), pour la collecte en amont. Règle précisée par
  Vincent : l'IA est permise pour récupérer les données en amont ; elle est
  exclue de la recherche et de tout ce qui répond en direct au public.
- **Déroulé** : lancé depuis la page d'administration, comme une consultation
  de l'administrateur (10 requêtes par minute, hors plafond du jour), **sans
  remontée de la chaîne** (`remontee: false`), pour une mesure courte et
  limitée à l'échantillon. Au plus 270 requêtes, environ 30 minutes. Rapport en
  Markdown téléchargeable depuis l'administration.
- Sur le NAS, monté comme en production.
- **Résultat du 22/12/2026** (30/30 mesurées, 239 requêtes) : 26 sociétés
  publient leurs comptes, 3 comptes sur 304 sont confidentiels, 17 % des
  comptes lus sont scannés contre 73 % des actes ; la règle « apport de
  titres » ne trouve rien ; 6 sociétés ont un associé unique seul dirigeant.
  Les formules larges « consolidante » (86 %) et les SIREN « près du passage »
  se sont révélées trompeuses (3 justes sur 7, vérifiés dans l'annuaire) :
  elles prenaient aussi les filiales et des nombres au hasard.
- **Règle « société mère »** (`comptes.meres`, mise au point le 22/12/2026 sur
  les annexes de 12 sociétés, lues en mémoire puis effacées) : bloc normalisé
  ANC 2022-06 de l'entité qui consolide, « inclus dans les comptes consolidés
  de », « périmètre de consolidation du groupe », tête d'intégration fiscale
  (au moins 95 %, CGI art. 223 A), « capital détenu à N % par ». La mère est
  trouvée pour 9 des 12, sans fausse prise ; les 3 autres sont elles-mêmes
  têtes de groupe ou ne nomment personne. Le SIREN n'est écrit à côté que
  pour 4 des 9 : les autres seront rapprochées par le nom. Deuxième passage
  de la mesure sur les comptes seulement (`actes: false`, environ 120
  requêtes) ; la règle n'entre dans la remontée qu'après validation.
- Commissaires aux comptes retirés du décompte « société parmi les
  dirigeants » ; lecture des comptes portée à 400 pages.
- **Mère dans la remontée** (23/12/2026, après la mesure du 22/12 : 10 mères
  justes sur 30, aucune fausse) : chaque consultation lit les derniers comptes
  sociaux (`comptes_lus_max: 1` dans inpi.yaml, une requête de plus). La mère
  nommée devient un fait daté (« selon ses comptes de l'exercice clos le… »),
  une piste de remontée, et un lien : « contrôle » pour la consolidation,
  « au moins 95 % » pour l'intégration fiscale, « N % » pour « capital détenu
  à N % ». Sans SIREN écrit, il est repris de la seule société de la base qui
  porte exactement ce nom, forme juridique ôtée, et c'est dit dans la remarque.
  Plusieurs homonymes (« Les Mousquetaires ») : aucun lien. Forme étrangère
  (BV, GmbH, Ltd…) : fin de chaîne dite. Sur les mères de la mesure, retrouvés
  par le nom : Danone, Teract, Financière Palidis, Carrefour, Vivendi, CMA CGM.
- **Reconnaissance de texte des scans** (23/12/2026, `eticalsearch/inpi/ocr.py`) :
  Tesseract 5.5.0 de Debian trixie (`tesseract-ocr`, `tesseract-ocr-fra`) et
  `pdftoppm` (poppler-utils, 25.03) installés par le Dockerfile, appelés en
  sous-processus ; aucune dépendance Python ajoutée. Chaque page d'un acte ou
  de comptes sans texte (moins de 20 caractères) est rendue à 300 points par
  pouce puis lue en français ; les mêmes règles fixes s'appliquent ensuite.
  Bornes dans `config/inpi.yaml` : `ocr_pages_max: 40` pages par document,
  `ocr_delai_page: 60` s par page, `ocr_duree_max: 600` s par document. Le PDF
  et l'image de la page passent par un dossier temporaire (en mémoire vive,
  /dev/shm, quand il existe) effacé aussitôt ; rien n'est gardé que les
  constats. Le résultat porte `ocr` (pages reconnues) ; la mesure compte les
  actes et comptes « lus par OCR ». Sans Tesseract : comportement inchangé
  (« scanné, non lu »). SIREN : « O » pour « 0 », « l » ou « I » pour « 1 »
  corrigés seulement dans un groupe de 9 caractères dont au moins 7 vrais
  chiffres, et si la clé de Luhn passe ; la règle « apport de titres » écarte
  désormais tout SIREN dont la clé ne passe pas. Mesuré dans le conteneur
  (2 processeurs) : environ 3,3 s pour une page A4 pleine, donc 2 min environ
  pour 40 pages. Non vérifié : la qualité sur de vrais actes scannés du
  greffe (tampons, écriture manuscrite, pages de travers).

### Reproches et engagements (23/12/2026)

- Décidé par Vincent le 23/12/2026 : les employeurs de l'ESS hors
  associations (≈ 16 700, beaucoup de banques mutualistes) ne sont pas
  ajoutés à la base ; les sociétés engagées en bio (Agence Bio, ≈ 29 000,
  surtout agricoles) le sont, personnes morales seulement. Objectif : rendre
  visibles les entreprises engagées et leurs différents labels.
- **Labels ajoutés le 23/12/2026** (docs/mesure-labels.md), titulaires
  importés (personnes morales) : Haute Valeur Environnementale (annuaire du
  ministère de l'Agriculture, ≈ 20 800 SIREN, environ six sur dix de
  personnes morales), label « Relations fournisseurs et achats responsables »
  (Médiateur des entreprises, 150 SIREN), structures d'insertion par
  l'activité économique, GEIQ et ESAT (data·inclusion, d'après les emplois
  de l'inclusion et FINESS, ≈ 3 700 SIREN, six sur dix des associations).
  Écartés faute de liste ouverte avec SIRET : opérateurs habilités de
  l'INAO (AOP, IGP, Label Rouge), labels privés (Demeter, commerce
  équitable, FSC, PEFC…), agrément ESUS (liste du Trésor illisible :
  HTTP 403), Tourisme & Handicap. Proposés : signataires de la Charte
  achats responsables (licence à clarifier), entreprises adaptées par l'API
  Recherche d'entreprises.

### Enseignes, marques et pages scannées (23/12/2026)

- **Wikidata, enseignes → tête de réseau** (docs/mesure-wikidata-enseignes.md) :
  noms d'usage portés par au moins 10 sociétés Sirene, cherchés par nom exact ;
  54 enseignes sur 140 rattachées (2 779 sociétés sur 4 742). Intermarché,
  Bricomarché, Netto → Groupement Mousquetaires ; Shopi, 8 à Huit, Proxi →
  Carrefour ; Weldom → Adeo. Sans réseau : Super U, E.Leclerc, Écomarché,
  Champion. Affiché « Réseau : … (Wikidata) » dans le bloc d'enseigne.
- **Open Food Facts** (docs/mesure-open-food-facts.md) : marques reliées à une
  société Sirene seulement par le compte producteur et un nom exact unique ;
  38 produits populaires sur 150, presque rien au-delà. Le compte peut être le
  distributeur en France : c'est dit sur chaque lien.
- **Tesseract** pour les pages scannées des actes et des comptes (40 pages au
  plus par document) : voir plus haut.

### File de nuit et mères étrangères (23/12/2026)

- **File de nuit du registre** (`eticalsearch/inpi/nuit.py`, section `nuit`
  de `config/inpi.yaml`) : une société n'avait de détenteurs prouvés que si
  quelqu'un l'avait demandée. Nouvelle file, de priorité la plus basse (après
  l'administrateur, les visiteurs et la remontée de la chaîne), remplie
  automatiquement (au plus `file_max: 50` sociétés à la fois, de nouveau une
  demi-heure après qu'elle s'est vidée) avec les sociétés jamais consultées ou
  consultées il y a plus de `redemander_apres_jours`, dans cet ordre :
  1. têtes de réseau d'enseignes : pour chaque élément Wikidata d'enseigne
     (ordre alphabétique), les sociétés avec SIREN de sa chaîne de détenteurs
     Wikidata, la plus haute d'abord ;
  2. sociétés reliées à des marques par Open Food Facts (liens « marque »),
     le plus de marques d'abord ;
  3. grandes entreprises, puis ETI (Sirene, `categorie_entreprise`), par
     tranche d'effectif de la société décroissante, puis par SIREN.
  Elle n'avance que pendant la plage `01:00`–`06:00`, heure de Paris (aucune
  société commencée hors plage), et seulement si une société de plus (8
  requêtes au plus) laisse le compte du jour (UTC) sous `requetes_par_jour -
  reserve` = 400 − 200 : la réserve reste aux visiteurs du matin ; environ
  25 sociétés par nuit. Même limiteur que le reste du site : jamais plus de
  10 requêtes par minute. Les pistes de remontée d'une société de nuit
  restent dans la file de nuit (en tête). Un visiteur qui demande une société
  de la file de nuit la fait passer dans la sienne. Administration : nombre
  en file, motifs, prochaine plage, budget restant, interrupteur « Suspendre
  la file de nuit » (gardé au redémarrage), « Remplir maintenant » (aucune
  requête au registre), « Vider ». Non vérifié en conditions réelles : une
  vraie nuit sur le NAS (le fuseau vient de la base tzdata de l'image ; sans
  elle, UTC).
- **Mères étrangères continuées par Wikidata** (`imports/wikidata.py`,
  `meres_etrangeres: true` dans `config/sources.yaml`) : à l'import (jamais en
  direct), l'import lit l'index `registre` (sans l'écrire) et relève les
  sociétés où la chaîne s'arrête : mère de forme étrangère (BV, GmbH, Ltd…)
  nommée dans les comptes sans SIREN, société dirigeante sans SIREN (hors
  commissaires aux comptes). Chaque nom est cherché dans Wikidata (deux
  recherches, en français et en anglais, 2 s au moins entre deux appels),
  comparé aux libellés et alias par sa forme exacte, forme juridique ôtée
  (« Action Holding B.V. » = « ACTION HOLDING BV ») ; plusieurs éléments :
  aucun (avertissement au rapport) ; un élément sans « organisation mère »
  ni « propriétaire » : rien. Ses détenteurs sont remontés comme pour les
  éditeurs (P749, P127). L'élément est marqué `mere_etrangere_de` (champ
  `attributs`, déjà `flattened` : mapping inchangé). Le site relie la société
  française à cet élément (lien de source INPI, prouvé par ses comptes ou
  son registre, remarque « rattachée à son élément Wikidata par son nom
  exact »), puis les liens Wikidata, affichés « (Wikidata) », continuent la
  chaîne. Le nom n'est relu qu'au prochain import. Non vérifié : combien de
  mères de la mesure sont ainsi retrouvées (l'import n'a pas été lancé).

### Étape 3 : moteurs web (vérifié le 18/12/2026)

| Moteur | API de résultats web | Conditions |
|---|---|---|
| Brave | oui | clé + carte bancaire ; 5 $ / 1 000 requêtes, petit crédit gratuit mensuel (5 $ ou 20 $ selon la page) |
| Mojeek | oui | carte bancaire ; 2 £ / 1 000 requêtes ; stockage interdit sans offre dédiée ; pas d'attribution |
| Qwant | non trouvée | centre d'aide inaccessible aux robots |
| DuckDuckGo | non trouvée | conditions : interdit d'afficher ses résultats dans un autre service |

Conséquence : le repli fonctionne d'abord en **mode « lien »** (le serveur
n'interroge aucun moteur ; l'utilisateur ouvre la recherche préparée). Le
mode API (Brave, Mojeek) s'ajoutera derrière la même interface si une clé est
fournie. Modèles : `config/requetes/*.yaml` ; moteurs : `config/moteurs.yaml`.
Sites privilégiés provisoires, à corriger d'après le banc d'essai.

### Banc d'essai (23/12/2026)

- 20 entités dans `config/banc.yaml` (7 médias, 3 éditeurs, 6 marques
  alimentaires, 4 enseignes), chacune avec son propriétaire attendu et une
  page de référence (article Wikipédia). Propriétaires écrits d'après des
  faits publics bien établis, **à relire par Vincent**.
- Sans clé d'API : grille à remplir à la main sur `banc.html` (réservée à
  l'administrateur), 7 couples par entité (requêtes générale et sources
  choisies × Brave, Qwant, Mojeek ; requête simplifiée × DuckDuckGo), soit
  140 cases. Chaque clic est gardé dans l'index `banc` (un document par
  entité, non interrogé).
- Synthèse : `python -m eticalsearch.banc` ou le lien de la page →
  `docs/banc-essai/resultats.md` : taux par couple, recommandation (meilleur
  taux parmi les couples notés pour au moins 15 entités ; à égalité, ordre de
  `config/moteurs.yaml`), sites qui ont fourni les bonnes réponses.
- Mesure automatique (23/12/2026, la vérification à la main étant trop
  longue) : Brave par son API officielle (`BRAVE_API_CLE`, secret de
  private-nas recopié dans le `.env` du NAS), bouton sur `banc.html` ou
  `python -m eticalsearch.banc --brave`. Règle lisible, sans IA : « oui » si
  un nom attendu figure (mot entier, sans accents ni casse) dans le titre,
  l'extrait ou le texte de la page d'un des 5 premiers résultats. Une note à
  la main ou dictée l'emporte. Qwant, DuckDuckGo et Mojeek n'ont pas d'API
  ouverte et leurs conditions interdisent l'interrogation par programme :
  ils restent mesurés à la main (relevés dictés dans `config/banc.yaml`).
- Les fichiers prévus `banc/entites.yaml`, `executer.py` et
  `grille_manuelle.py` (§3) sont remplacés par `config/banc.yaml`,
  `eticalsearch/banc.py` et la page ; `executer.py` (mesure automatique)
  attend une clé d'API.

## 5. Décisions à prendre avant de coder (difficiles à défaire)

1. ~~Licence du code~~ — **décidé le 18/12/2026 : AGPL-3.0** (`LICENSE`),
   la même que celle qu'Elasticsearch propose.
2. ~~Licence des données~~ — **décidé le 18/12/2026 : ODbL 1.0**
   (`DATA_LICENSE.md`), imposée par Open Food Facts.
3. ~~Elasticsearch ou OpenSearch~~ — **décidé le 18/12/2026 : Elasticsearch**,
   utilisé sous sa licence AGPL-3.0.
4. ~~Maillons périmés~~ — **décidé le 18/12/2026** : pas d'étiquette
   « périmé » sèche. Chaque maillon affiche la date de sa source ; au-delà
   d'un seuil réglable (`config/peremption.yaml`, 12 mois par défaut), un
   message factuel s'ajoute, ex. « Données de décembre 2024. Une version
   plus récente de la carte existe (décembre 2025) mais ses données ne sont
   pas publiées. » Les sources plus récentes (§1) sont importées dès l'étape 1.
5. **Dépôt distant.** Je n'ai créé que le dépôt local. GitHub ? public dès
   maintenant ?

## 6. Ce que je n'ai pas vérifié

- ~~La licence de la base Arcom~~ — **vérifié le 18/12/2026** : la page de la
  base n'indique aucune licence, la base n'est pas publiée sur data.gouv.fr
  (l'Arcom y publie 22 autres jeux, sous Licence Ouverte ou ODbL), et les
  mentions légales d'arcom.fr soumettent toute reproduction électronique à
  « l'accord express de l'Arcom », avec la mention « © Arcom - Droits
  réservés » et sans altération. Incompatible avec une republication sous
  ODbL. **Décision : Arcom reportée** jusqu'à une réponse écrite de l'Arcom
  (base-emfa@arcom.fr). Le courriel sera écrit une fois un prototype
  fonctionnel disponible (décision du 18/12/2026). Non vérifié : si le droit de réutilisation des
  informations publiques (CRPA, art. L321-1) l'emporte sur ces mentions.
- ~~Pourcentages dans la base Arcom~~ — **vérifié le 18/12/2026** (fichier du
  18/07/2025, 1 244 services, 15 colonnes dont 4 vides) : pas de colonne
  pourcentage. Propriétaires directs et indirects en **texte libre** ; un
  pourcentage apparaît dans le texte de 25 lignes seulement (groupe Espace,
  chaînes TF1, L'Équipe, TNTV), parfois avec un SIREN. Environ 845 services
  sont des associations dont le « propriétaire » indiqué est une personne
  physique (président·e).
- ~~Image Docker d'Elasticsearch~~ — **vérifié le 18/12/2026** : l'AGPL-3.0
  ne couvre que le **code source** d'Elasticsearch. Les binaires et l'image
  officielle `docker.elastic.co/elasticsearch/elasticsearch` sont distribués
  sous **Elastic License 2.0** (« This default distribution is governed by
  the Elastic License », elastic.co/downloads/elasticsearch). `compose.yaml`
  utilise l'image officielle 9.5.8. **Décidé le 18/12/2026 : on garde
  l'image officielle** (ELv2, sans conséquence sur la licence de notre code). Non vérifié : ce que
  contient une construction AGPL depuis les sources (le code `x-pack` est
  sous ELv2 seule).
- Rapprochements carte 2025 ↔ mdiplo (`config/rapprochements.yaml`) :
  validés tels quels le 18/12/2026, cas « INCERTAIN » compris.
- Données mdiplo, lues en entier le 18/12/2026 : « Le Un Hebdo » est cité
  dans un lien mais absent de `medias.tsv` (entité créée et signalée) ; deux
  lignes en double exact dans `personne-organisation.tsv` (fusionnées) ;
  aucun nom en double.

- Le contenu complet des TSV (j'ai lu les en-têtes et compté les qualificatifs,
  pas inspecté chaque ligne ni les noms en double).
- L'état actuel des API de Qwant, Mojeek, Brave, DuckDuckGo (accès, quotas,
  conditions d'utilisation) : à vérifier au début de l'étape 3.
- La date exacte du passage d'Elasticsearch sous AGPL et les conditions de
  l'image Docker : à revérifier avant de figer `compose.yaml`.
