# Index maison d'articles : ce qu'on a le droit de faire

Vérifié le 22/12/2026. Ce n'est pas un avis juridique : à faire relire avant
l'ouverture au public.

## Le cadre

- **Liens et très courts extraits** : l'article L. 211-3-1 du code de la propriété
  intellectuelle empêche les éditeurs de presse d'interdire les liens, les mots
  isolés et les « très courts extraits ». Un extrait qui dispense de lire
  l'article n'est plus couvert. (Lu dans les travaux parlementaires, pas sur Légifrance.)
- **Lecture automatique** : la fouille de textes est permise sauf opposition de
  l'éditeur (L. 122-5-3), qui peut figurer dans ses conditions générales.
  Il n'est pas certain qu'un moteur de recherche entre dans cette exception.
- **Bases de données** : aspirer une part importante d'un site peut être interdit
  même si chaque titre est libre.

D'où la règle du projet : **on ne lit que les sites qui l'autorisent
clairement**. Pour les autres, on demande ; en attendant, la recherche
préréglée y mène sans rien copier.

## Site par site

| Site | Statut | Pourquoi |
|---|---|---|
| Actu-Environnement | lu | titres et résumés du RSS : reprise autorisée sans demande, avec « © Actu-Environnement » et lien ; robots.txt ne nous vise pas |
| Basta! | lu | CC BY-NC-ND ; demande de se limiter au titre et à l'introduction. Le flux RSS a été refusé à notre outil de vérification par robots.txt : on passe par le plan du site |
| Reporterre | à demander | une page autorise titre, chapô et trois paragraphes hors usage commercial ; conditions générales non lues en entier, apparemment plus strictes |
| Business & Human Rights Resource Centre | à demander | robots admis, RSS public, aucune licence trouvée |
| Disclose | à demander | robots admis, rien sur la réutilisation |
| foodwatch | à demander | conditions non trouvées |
| Que Choisir | non | autorisation préalable, même pour un lien vers un article |

Non étudiés : Mediapart, LSA, Le Monde et la presse payante.

**Attention :** Basta! compte la publicité comme un usage commercial. Si le site
devenait commercial, passer Basta! en `a_demander` (effacement au passage suivant).

## Modèle de demande

> Objet : demande d'autorisation, référencement de vos articles sur Eticalsearch
>
> Bonjour,
>
> Je développe Eticalsearch, un moteur de recherche libre, gratuit et sans
> publicité, qui montre à qui appartient une entreprise et ce que la presse en
> dit. Vos enquêtes y auraient toute leur place.
>
> M'autorisez-vous à lire automatiquement votre flux RSS ou votre plan de site,
> et à afficher le titre, le chapô et la date de vos articles, avec votre nom et
> un lien vers votre site ? Le texte des articles ne serait ni copié ni affiché.
> Le robot s'annonce sous le nom « EticalsearchBot », attend au moins cinq
> secondes entre deux pages et respecte robots.txt. Vous pouvez faire retirer
> vos contenus à tout moment.
>
> Si vous préférez d'autres conditions, je m'y adapterai.
>
> Merci pour votre travail,

Conserver la réponse, puis renseigner `autorisation` dans `config/articles.yaml`.

## Fonctionnement

```sh
docker compose run --rm articles sources     # qui est lu, et pourquoi
docker compose run --rm articles verifier    # essai : affiche 5 articles par site, n'écrit rien
docker compose run --rm articles collecter   # indexe les nouveautés
```

À lancer une fois par jour (cron du NAS). Le RSS ne donne que les derniers
articles ; pour Basta!, chaque passage lit jusqu'à 300 pages anciennes, soit
environ 25 minutes, en commençant par les adresses qui annoncent un reproche.

Un article est rattaché à une société quand son nom y est écrit en entier, avec
une majuscule. Les noms trop courants (`noms_ambigus`) ne sont jamais
rattachés. Des erreurs restent possibles : la fiche dit « articles qui citent ».
