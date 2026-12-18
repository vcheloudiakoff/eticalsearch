# Prompt de mise en place d'Eticalsearch

À donner à un agent de code. Version du 18 décembre 2026.

---

Tu vas construire Eticalsearch : un moteur de recherche qui répond à « à qui appartient… ? » pour un média, une entreprise, une marque ou un produit, et qui montre la chaîne de détention avec ses sources.

## Règles non négociables

- Aucune IA à l'exécution : ni pour chercher, ni pour classer, ni pour résumer. Uniquement comparaison de texte, parcours de graphe et règles lisibles.
- Aucun pistage, aucune publicité, aucune ressource chargée depuis un tiers.
- Chaque information affichée porte sa source et sa date. Pas de note ni de jugement : des faits.
- Code libre, données ouvertes, licences des sources respectées (attribution, partage à l'identique).
- « Aucun fait recensé » ne doit jamais se lire comme « rien à signaler ».

## Modèle de données

- entite : id, nom, genre (media, organisation, personne, marque, produit), alias, identifiants (QID Wikidata, SIREN, LEI, code-barres)
- lien : de, vers, nature (capital, contrôle, participation, marque), pourcentage, date, source
- fait : entite, thème (capital, origine, social, environnement, sanitaire, juridique), date, texte, source
- source : nom, url, licence, date de consultation

## Étape 1 : le socle

- Importer la base « Médias français : qui possède quoi ? » (github.com/mdiplo/Medias_francais, fichiers TSV, licence ODC-By).
- Recherche tolérante (accents, fautes de frappe, alias) sur les trois niveaux : entreprise, marque, produit.
- Fiche : têtes de chaîne avec part indirecte calculée (produit des pourcentages, plafonné à 100 % à chaque étage), chaîne maillon par maillon, entités du même portefeuille, faits propres et faits hérités des niveaux au-dessus.
- Signaler les maillons périmés.

## Étape 2 : élargir les données

- Wikidata (propriétés P127 et P749) par SPARQL, Open Food Facts (marque, fabricant, code emballeur), RappelConso (par code-barres).
- Imports planifiés et rejouables. Rapprochement par identifiants uniquement.
- Tout conflit entre sources est affiché, jamais tranché en silence.

## Étape 3 : la recherche web de repli (chantier prioritaire)

But : quand la base ne sait pas, proposer des liens web qui répondent d'abord à « qui possède ? », ensuite à « d'où ça vient ? », et seulement ensuite aux pratiques de l'entreprise.

- Les modèles de requête vivent dans un fichier de configuration, pas dans le code : un modèle par intention (propriété, origine et fabrication, sanctions, social, environnement).
- Chaque modèle précise ses termes, ses opérateurs, les sites à exclure (dont le site de l'entité elle-même) et les sites à privilégier.
- Les moteurs sont interchangeables (Qwant, Mojeek, Brave, DuckDuckGo).
- Construire un banc d'essai : un fichier de 20 entités avec, pour chacune, ce qu'on veut montrer (le propriétaire attendu et une page de référence). Pour chaque couple moteur × modèle, mesurer si la bonne information figure dans les 5 premiers résultats. Sans clé d'API, générer une page de comparaison à remplir à la main.
- Livrer le tableau de résultats et une recommandation de modèle et de moteur par défaut.
- Noter, pour chaque bonne réponse trouvée, le site qui l'a fournie : cette liste servira de point de départ au moteur maison.

## Plus tard : un moteur maison

Le projet n'exclut pas de construire son propre moteur, limité à cette seule recherche (propriété, origine, pratiques). Ne pas le construire maintenant, mais ne rien faire qui l'empêche :

- Le moteur web est une pièce interchangeable derrière une interface unique : un moteur maison doit pouvoir s'ajouter comme un choix de plus, sans toucher au reste.
- Sa liste de sites à indexer viendra du banc d'essai (les sites qui ont réellement fourni les bonnes réponses), pas d'une exploration du web entier.
- Commencer le moment venu par les flux RSS et les sitemaps de ces sites, avec un robot identifié qui respecte robots.txt.

## Technique

Python pour les imports, Elasticsearch pour l'index, une API minimale, une interface statique pensée pour le téléphone, le tout lancé par Docker Compose. Tests automatiques sur le calcul des parts et sur la recherche.

## Façon de travailler

Commence par me proposer un plan et l'arborescence, puis avance étape par étape. Montre-moi le résultat de chaque étape avant de passer à la suivante. Demande-moi avant tout choix difficile à défaire. Dis-moi clairement ce que tu n'as pas pu vérifier.
