# Dossiers : ce qui est reproché à une entreprise

Un dossier répond à quatre questions : que reproche-t-on, à qui exactement,
avec quelle preuve, et que répond l'entreprise ? Il ne donne ni note ni verdict.

## Ajouter un dossier

1. Copier `config/dossiers/carrefour-israel.yaml`.
2. Lancer `.venv/bin/pytest tests/test_dossiers.py` : un dossier incomplet est refusé.
3. Le faire relire par une autre personne, liens ouverts, avant publication.
4. Redémarrer l'API (`docker compose restart api`). Aucun import n'est nécessaire.

## Règles

- **Un point = une affirmation vérifiable**, datée et sourcée. Au conditionnel
  quand elle n'est que dénoncée.
- **`vise`** dit qui a agi : `groupe`, `partenaire` ou `actionnaire_partenaire`.
  Ne jamais attribuer au groupe l'acte d'un franchisé.
- **`preuve`** dépend du type de source, et le programme le vérifie :

| Preuve | Exige au moins une source |
|---|---|
| `reconnu` | de l'entreprise elle-même |
| `officiel` | d'une institution publique |
| `presse` | d'un média |
| `denonce` | d'une association, ONG ou syndicat |

- **`reponses`** : chercher la réponse de l'entreprise pour chaque point.
  « Contesté » s'affiche dès qu'une réponse conteste.
- **`reserve`** : écarts entre sources, limites.
- **`non_etabli`** : ce que le lecteur pourrait croire et que rien n'établit.
- **`lecture`** : dire si la source a été lue en entier, en partie, ou par
  l'intermédiaire d'un autre média.
- Pas de personnes privées. Citations très courtes ; sinon reformuler.

## Fonctionnement

Les dossiers sont lus au démarrage de l'API, à côté de l'index (schéma
inchangé). Ils apparaissent aussi sur les fiches des entités dont le sujet du
dossier est un détenteur connu.

## Trouver la matière : la recherche préréglée

`config/requetes/controverses.yaml` prépare la recherche « Que reproche-t-on
à… ? ». Sur la fiche, elle est proposée pour l'entité puis pour ses trois
détenteurs les plus proches (sociétés, jamais des personnes).

Essai du 22/12/2026, avec un autre moteur que ceux du site et une requête plus
courte (« nom boycott OR scandale OR accusé OR enquête ONG ») :

| Entité | Résultat | Sites utiles |
|---|---|---|
| Carrefour | pertinent | business-humanrights.org, reporterre.net, fnh.ma |
| Decathlon | pertinent | business-humanrights.org ; enquête de Disclose reprise par la presse |
| TotalEnergies | pertinent | business-humanrights.org, reporterre.net |
| Lactalis | pertinent | foodwatch.org, quechoisir.org, lsa-conso.fr, reporterre.net |
| Nestlé | pertinent | ethicalconsumer.org, Wikipédia, babymilkaction.org |
| Saupiquet | un rappel de produit, sinon hors sujet | d'où la recherche chez les détenteurs |
