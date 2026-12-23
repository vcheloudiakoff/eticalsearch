# Wikidata et les enseignes : mesure du 23/12/2026

Question : quand une recherche regroupe des centaines de magasins sous une
enseigne (« intermarche » : 808 sociétés Sirene dont un nom d'usage est
INTERMARCHE), Wikidata (CC0) permet-il de remonter à la tête du réseau ?

Méthode : API classique de Wikidata (`wbsearchentities`, `wbgetentities`,
recherche `haswbstatement`), une requête toutes les 2 à 3 s, User-Agent
générique « Eticalsearch/0.1 (logiciel libre, AGPL-3.0) », refus 429
respectés. Pour chaque élément : « organisation mère » (P749),
« propriétaire » (P127), « exploitant » (P137), meilleur rang, déclarations
non closes ; remontée sur 6 niveaux ; SIREN (P1616) de chaque élément
rencontré. Scripts et réponses gardés hors du dépôt (dossier de travail),
non publiés.

## 1. Trente-cinq enseignes et marques choisies à la main

L'élément est choisi à la main parmi les résultats de recherche (le bon
« Picard » est Picard Surgelés, le bon « Decathlon » est ambigu).

| Enseigne | Élément | P749/P127/P137 | Remonte à | SIREN |
|---|---|---|---|---|
| Intermarché | Q3153200 | P127 | Groupement Mousquetaires | tête 789169323 |
| Super U | aucun élément « Super U » ; Coopérative U (Q2529029) n'a pas cet alias | — | — | coopérative 304602956 |
| E.Leclerc | Q1273376 | aucune | — | aucun |
| Carrefour Market | Q2689639 | P749, P127 | Groupe Carrefour | tête 652014051 |
| Franprix | Q2420096 | P749, P127 | Plesio → Vesa Equity (EP) → Křetínský… | Plesio 554501171 |
| Monoprix | Q3321241 | P749, P127 | Plesio → … | soi 552018020, Plesio |
| Picard | Q3382454 (Picard Surgelés) | P127 | Lion Capital (étranger) | soi 784939688 |
| Decathlon | Q509349 (« à scinder ») et Q137753171 (magasins) | P749 / P137 | Association familiale Mulliez / Decathlon SE | Decathlon SE 306138900 |
| Intersport | Q666888 (international) | P127 | Gresvig, Kesko (étrangers) | aucun |
| Leroy Merlin | Q889624 | P749, P127 | Adeo ; Association familiale Mulliez | soi 408957363, Adeo 358200913 |
| Fnac | Q676585 | P749, P137 | Fnac Darty → Vesa Equity… | Fnac Darty 055800296 |
| Darty | Q2439098 | P749 | Fnac Darty | soi 542086616, Fnac Darty |
| Sephora | Q2408041 | P749, P127 | LVMH → Christian Dior, Agache | soi, LVMH 775670417 |
| Yves Rocher | Q1477321 | P749 | Groupe Rocher | soi 808529184, 876580077 |
| Aroma-Zone | Q56317220 | P127 | Partners Group (étranger) | soi 334806502 |
| Nature & Découvertes | Q3337111 | P749, P127 | Fnac Darty | soi 378702674, Fnac Darty |
| Biocoop | Q2904039 | aucune | — | soi 382891752 |
| Lidl | Q151954 (allemand) | P749, P127 | Schwarz Gruppe | aucun |
| Aldi | Q125054 | P127 | Karl Albrecht jr. | aucun |
| Action | Q2634111 (néerlandais) | P127 | 3i | aucun |
| Kiabi | Q3196299 | aucune | — | soi 344103270 |
| Jules | introuvable (homonymes : prénom, personnes) | — | — | — |
| Celio | Q2672003 | aucune | — | soi 313334856 |
| Gifi | Q3105439 | aucune | — | soi 347410011 |
| Boulanger | Q2921695 | P127 | Association familiale Mulliez | soi 347384570 |
| Castorama | Q966971 | P749, P127 | Kingfisher (étranger) | soi 451678973 |
| Bricomarché | Q2925147 | P749, P127 | Groupement Mousquetaires | tête 789169323 |
| McDonald's France | Q60766811 | P749 | McDonald's → BlackRock, Vanguard… | aucun |
| Burger King | Q177054 (international) | P749 | RBI, QSRP, groupe Bertrand | aucun |
| Lactalis | Q1799825 | P127 | Emmanuel Besnier | aucun (pas de SIREN sur Lactalis) |
| Danone | Q329426 | aucune | — | soi 552032534 |
| Cultura | Q3007154 | aucune | — | soi 519780795 |
| Auchan | Q758603 | P749, P127 | Association familiale Mulliez | aucun |
| Netto | Q2720988 | P749 | Groupement Mousquetaires | soi 722064102, tête |
| Géant | Q1380537 | P749, P127 | Plesio → … | Plesio |

Couverture (35 enseignes) :

- élément trouvé sous ce nom : **33 / 35** (94 %) ; manquent Super U et Jules ;
- détention déclarée (P749, P127 ou P137) : **26 / 35** (74 %) ;
- remonte à un détenteur qui a un SIREN : **14 / 35** (40 %) ;
- un SIREN quelque part (l'élément lui-même ou un détenteur) : **24 / 35** (69 %) ;
- rien d'utile (ni détention ni SIREN) : 3 (E.Leclerc, Super U, Jules).

Erreurs ou manques relevés : Netto a pour alias « ITM ENTREPRISES SA » ;
Danone a pour pays l'Espagne (P17) ; Lactalis n'a pas de SIREN ; Kiabi,
Gifi, Celio, Boulanger ne disent pas (ou pas tous) leur lien avec la famille
Mulliez ; E.Leclerc ne dit rien du Galec ni de l'ACDLec (le Galec a pourtant
son élément, Q99609596). Les enseignes étrangères (Lidl, Aldi, Action,
Burger King) remontent à des groupes étrangers sans SIREN, ce qui est juste.

## 2. Les enseignes réelles de notre base

Les noms d'usage les plus portés dans l'index du 23/12/2026 (agrégation sur
`alias.exact`, hors grandes entreprises et ETI) : 1 054 noms portés par au
moins 5 sociétés, 278 par au moins 10, 79 par au moins 20. Parmi ces 79,
22 formes juridiques ou sigles (« sarl », « sas », « mc »…) ; restent 57
enseignes (3 658 sociétés).

Recherche par nom exact (libellé ou alias Wikidata, sans accents, casse,
espaces ni ponctuation), sans autre filtre :

- au moins un élément de ce nom : **45 / 57** (79 %) ;
- dont un élément qui a un SIREN ou une détention déclarée : **36 / 57** (63 %) ;
- dont une détention déclarée (P749/P127/P137) : **22 / 57** (39 %).

Le nom seul ne suffit pas : « NOZ » trouve Norwegian Air Shuttle (alias
NOZ, avec une société mère), « CHAMPION » une station de tramway américaine
qui a un propriétaire, « KRYS » un prénom. D'où les règles retenues pour
l'import (section 3) : élément français (P17) ou chaîne de magasins, pas une
personne, avec un SIREN ou une détention déclarée ; plusieurs éléments pour
un même nom : celui qui n'est pas le détenteur de l'autre (la marque Yves
Rocher et la société Yves Rocher), sinon le seul français, sinon aucun.

## 3. Essai de l'import, avec ses règles

Code de l'import (`extraire_enseignes`, eticalsearch/imports/wikidata.py)
lancé hors du dépôt, sans écrire l'index, sur les noms portés par au moins
10 sociétés (seuil de la config), formes juridiques et noms de moins de
4 caractères exclus : **140 noms** (4 742 sociétés), 250 requêtes, environ
25 minutes (beaucoup de refus 429 sur `wbsearchentities`, attendus puis
réessayés).

Un premier passage, sans filtre de classe et avec les sigles de 3
caractères, rattachait « CDM », « APC », « LCS » à des laboratoires,
« CENTRE LECLERC » à un centre de lutte contre le cancer, « UTILE » à un
navire, « ADP » au Groupe ADP : d'où l'exigence d'une classe de chaîne de
magasins, ou de société ou marque française, et l'exclusion des sigles.

Résultat avec les règles retenues :

- **54 / 140 enseignes rattachées** (39 %), **2 779 / 4 742 sociétés**
  (59 %) : les plus grandes enseignes sont les mieux décrites ;
- 50 des 54 ont un SIREN quelque part (l'élément ou un détenteur) ;
- aucun cas de doute restant (plusieurs éléments) ; 88 entités et 46 liens
  ajoutés à l'index, dont 45 entités avec SIREN (rejoignent leur fiche Sirene).

Exemples (enseigne, sociétés, ce que la ligne « Réseau » afficherait) :

| Enseigne | Sociétés | Réseau selon Wikidata |
|---|---|---|
| INTERMARCHE | 808 | Intermarché → Groupement Mousquetaires |
| BRICOMARCHE | 211 | Bricomarché → Groupement Mousquetaires |
| OPTIC 2000 | 183 | Optic 2000 (SIREN, pas de détenteur déclaré) |
| ALAIN AFFLELOU | 96 | Alain Afflelou → Lion Capital LLP |
| SHOPI, 8 A HUIT, MARCHE PLUS, PROXI | 89, 86, 59, 33 | … → Groupe Carrefour |
| NETTO | 85 | Netto → Groupement Mousquetaires |
| YVES ROCHER | 77 | Yves Rocher (marque) → Yves Rocher → Groupe Rocher |
| INTERSPORT | 68 | Intersport → Gresvig, Kesko (pas Intersport France) |
| SPORT 2000 | 52 | Céraclès Coopérative |
| VIVAL, FRANPRIX | 52, 51 | … → Plesio → Vesa Equity Investment, Fimalac… |
| UNICO | 28 | Coopérative U |
| WELDOM | 27 | Weldom → Adeo → Association familiale Mulliez |

Manquent, entre autres : SUPER U (202 sociétés) et MARCHE U (pas
d'élément de ce nom), ECOMARCHE (139), MAISON DE LA PRESSE, CENTRE LECLERC
et E.LECLERC (rien sur les détenteurs), MR BRICOLAGE et JEFF DE BRUGES
(élément sans détention ni SIREN), CHAMPION (homonymes), NOZ (sigle de 3
caractères, et l'élément trouvé était une compagnie aérienne).

## 4. Verdict

Utile, avec des limites franches. Pour les réseaux intégrés ou de
franchise (Intermarché, Bricomarché, Netto, Carrefour Market, Franprix,
Monoprix, Fnac, Sephora…), Wikidata mène à la tête du réseau, souvent avec
son SIREN. Pour les deux principaux groupements d'indépendants, rien :
Super U n'a pas d'élément, E.Leclerc ne dit rien de ses détenteurs. Les
enseignes étrangères remontent à des groupes étrangers. Une ligne
« Réseau : … (Wikidata) » ne s'affiche que si un élément porte exactement le
nom de l'enseigne et passe les règles ; sinon, rien.

## 5. Ce qui est branché

- Import (`config/sources.yaml`, `wikidata.enseignes`) : extraction à part,
  `data/raw/wikidata/<date>/enseignes.json`, reprise pendant
  `reutiliser_jours` si elle couvre tous les noms demandés ; import sans
  Sirene : la dernière reprise telle quelle. Les éléments retenus portent
  `attributs.wikidata.enseigne_de` (formes de comparaison) ; « exploitant »
  (P137) devient un lien de contrôle de qualificatif « exploitant ».
  Aucun changement du schéma de l'index (`attributs` est déjà `flattened`).
- Recherche (`eticalsearch/reseau.py`) : pour les formes d'une enseigne
  regroupée, éléments dont `enseigne_de` est exactement l'une d'elles (au
  plus 3, sinon rien), puis leurs détenteurs selon Wikidata, en remontant
  tant qu'il n'y en a qu'un. Réponse de `/api/recherche` :
  `enseigne.reseau = [{enseigne: {id, nom, qid, forme}, chaine: [[{id, nom,
  qualificatif}…]…], source: "wikidata"}]`. Interface : ligne « Réseau :
  Intermarché → Groupement Mousquetaires (Wikidata, Q3153200) », chaque nom
  menant à sa fiche. Plusieurs éléments : tous donnés, avec une note.
