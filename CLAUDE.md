# Eticalsearch — consignes pour l'agent

Lire avant toute action :
1. `docs/BRIEF.md` — le cahier des charges d'origine (règles non négociables).
2. `docs/PLAN.md` — le plan validé, l'arborescence, les décisions prises
   (§5) et ce qui reste à vérifier (§6). Le plan prime sur le brief quand
   il le précise (ex. sources récentes ajoutées dès l'étape 1).

## Décisions prises (ne pas rediscuter)

- Code : AGPL-3.0. Données publiées : ODbL 1.0 (`DATA_LICENSE.md`).
- Index : Elasticsearch, sous sa licence AGPL-3.0.
- mdiplo (déc. 2024) = ossature ; Arcom (juil. 2025) et carte v21.1
  via data.gouv.fr (fév. 2026) importées dès l'étape 1. Aucune source
  n'en écrase une autre : les désaccords sont affichés.
- Pas d'étiquette « périmé » sèche : date de la source + message factuel.

## Façon de travailler

- Langue : français (code, commentaires, messages de commit, interface).
- Avancer étape par étape ; montrer le résultat de chaque étape et
  attendre la validation avant la suivante.
- Demander avant tout choix difficile à défaire (dépendance majeure,
  schéma d'index, publication, dépôt distant).
- Dire clairement ce qui n'a pas pu être vérifié.
- Aucune IA à l'exécution, aucune ressource tierce chargée par l'interface.

## Commandes

À compléter au fil de l'étape 1 (lancement Compose, imports, tests).
