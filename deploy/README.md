# Mise en ligne sur le NAS

Site privé (mot de passe Caddy) : https://ethicalsearch.brickself.eu

Chemin : visiteur → Caddy du NAS (TLS, mot de passe) → API sur 127.0.0.1:8000
→ Elasticsearch sur 127.0.0.1:9200. Rien d'autre n'est exposé.

## Une seule fois

1. **DNS** (manager Infomaniak, zone brickself.eu) : CNAME
   `ethicalsearch` → `nas.brickself.eu.` (comme `morrowless`).
2. **Code** : `git clone https://github.com/vcheloudiakoff/eticalsearch ~/eticalsearch`
3. **Identifiants du registre** : copier le `.env` du poste dans `~/eticalsearch/.env`
   (`chmod 600`). Jamais dans le dépôt.
   **Administration** : `.env` doit aussi contenir `ADMIN_EMPREINTE=…`, ligne
   donnée par `python -m eticalsearch.admin` (le mot de passe est demandé et
   jamais affiché ; seule son empreinte est gardée). Sans cette ligne, la page
   `admin.html` est fermée.
4. **Lancer** :
   ```sh
   cd ~/eticalsearch
   docker compose -f compose.yaml -f deploy/compose.nas.yaml up -d --build
   docker compose run --rm imports tout
   ```
5. **Caddy** (sudo) : sauvegarder `/etc/caddy/Caddyfile`, y ajouter
   `deploy/Caddyfile.eticalsearch` en remplaçant `HASH_A_REMPLACER` par la sortie
   de `caddy hash-password`, puis `sudo caddy validate --config /etc/caddy/Caddyfile`
   et `sudo systemctl reload caddy`.

## Mettre à jour

```sh
cd ~/eticalsearch && git pull
docker compose -f compose.yaml -f deploy/compose.nas.yaml up -d --build
docker compose run --rm imports tout     # si les imports ont changé
```
