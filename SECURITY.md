# Sécurité : Household Maintenance

Grille de sécurité du projet. Chaque règle a un numéro stable (`S1`, `S2`…), cité dans les briefs et les revues. Ne renumérote pas.

Les règles marquées `[à valider]` sont proposées par l'audit du 2026-12-01 (`docs/audit-2026-12-01.md`) sans être déjà établies par la doc ou le code. Les autres citent leur source.

Contexte : intégration Home Assistant locale, distribuée par HACS depuis un dépôt GitHub **public**. Elle n'ouvre aucun port, n'appelle aucun service externe et n'a aucune dépendance Python ni JavaScript tierce à l'exécution. Ses utilisateurs sont les comptes Home Assistant de l'installation (administrateurs et membres du foyer).

## Secrets

- **S1** : aucun secret (clé, token, mot de passe, certificat privé) dans le code, les tests, les fixtures, la config versionnée ou l'historique de la branche. Les secrets viennent de l'environnement ou d'un gestionnaire de secrets. Le seul token utilisé en CI est `github.token` (`release.yml`).

## Entrées

- **S2** : toute entrée externe (commande WebSocket, action HA, configuration de carte, fichier du catalogue, `.storage` relu) est validée au point d'entrée : type, taille, format, valeurs permises. Pour ce projet : les schémas voluptuous de `__init__.py` fixent les clés, `model.py` valide les valeurs (Source : `__init__.py:42-43`), `catalog.py` valide le catalogue strictement (Source : README « Schema »), la carte rejette une config invalide (Source : README « Lovelace card »).

## Injections

- **S3** : SQL : requêtes paramétrées ; aucune concaténation de données externes. (Le projet n'a pas de SQL : `N-A` tant que cela reste vrai.)
- **S4** : shell : aucune donnée externe interprétée par un shell (arguments en liste, pas de `eval`, variables entre guillemets). S'applique à `scripts/`, `verify.sh` et `.github/workflows/`.
- **S5** : XSS : toute donnée affichée est échappée selon son contexte ; aucun HTML brut non assaini.

## Authentification et autorisations

- **S6** : chaque action protégée vérifie l'identité côté serveur. Pour ce projet : tout passe par la connexion WebSocket authentifiée de Home Assistant ou par `hass.services` ; pas d'accès anonyme. (Source : README « Permissions ».)
- **S7** : chaque accès à une ressource vérifie que cet utilisateur a le droit d'y accéder ; refus par défaut. Pour ce projet : les mutations sont réservées aux administrateurs par défaut (`admin_only=True`, `__init__.py:218`) ; seules la lecture, `subscribe`, `catalog` et `complete` sont ouvertes à tout utilisateur authentifié. (Source : README « Permissions ».)

## Dépendances

- **S8** : chaque dépendance ajoutée est justifiée (besoin, maintenance, licence), avec une version fixée par le lockfile et sans vulnérabilité connue non traitée. Pour ce projet : `manifest.json` n'a pas de `requirements` et le frontend n'a aucune bibliothèque ; ajouter une dépendance d'exécution est une décision d'architecture.

## Logs et erreurs

- **S9** : aucun secret, token ou donnée sensible dans les logs ; les erreurs renvoyées à l'utilisateur n'exposent pas de détails internes. Pour ce projet : les erreurs client sont `invalid_task` / `not_found` / `unauthorized` / `not_loaded` avec un message de validation. (Source : README « WebSocket API ».)

## Données personnelles

- **S10** : les données personnelles sont limitées au besoin, protégées, absentes des tests et fixtures (données factices), et ne partent vers aucun service externe non prévu. Pour ce projet : ids d'utilisateurs HA dans `assignees` et `history[].user_id`, textes libres des tâches ; aucune statistique de retard par personne. (Source : README « Data model ».)

## Règles propres au projet

### Exposition réseau

- **S11** : l'intégration n'ouvre aucun port et ne fait aucun appel réseau sortant ; le frontend ne charge rien depuis le réseau (pas de CDN, pas de `fetch` externe, pas d'`import()` distant). (Source : README introduction et « loads nothing from the network ».)
- **S12** : les seules routes HTTP ajoutées sont les deux fichiers statiques `/household_maintenance/panel.js` et `/household_maintenance/household-maintenance-card.js` ; aucune route API HTTP propre. (Source : `__init__.py:280-283`.)

### Authentification et autorisations

- **S13** : chaque nouvelle commande WebSocket de mutation appelle `_mutate` avec `admin_only=True` sauf décision explicite documentée dans le README. (Source : `__init__.py:213-229`, README « Permissions ».)
- **S14** : l'utilisateur inscrit dans l'historique vient de `connection.user.id` ou de `call.context.user_id`, jamais d'un champ fourni par le client. (Source : README « The user recorded in a completion's history is always the authenticated user ».)
- **S15** : l'action `household_maintenance.trigger` est refusée à un utilisateur non administrateur et permise sans utilisateur (automatisations) ; toute nouvelle action suit la même règle sauf si elle est aussi ouverte que la commande WebSocket correspondante. (Source : `__init__.py:310-323`, README « Actions ».)
- **S16** : masquer un contrôle dans le panneau n'est jamais un contrôle d'accès ; chaque refus existe côté serveur. (Source : README « they are not shown to other users (see Permissions) » + contrôle serveur.)

### Entrées non fiables

- **S17** : chaque champ numérique, date ou texte accepté par `model.py` a une borne haute (ex. `days`, `advance_notice_days`, plage d'années de `due_at`, longueur de `title` et `description`), et toute exception de validation sort en `ValueError`. `[à valider]`
- **S18** : la taille des listes qui grossissent avec l'usage (`history` d'une tâche, nombre de tâches) est bornée ou paginée. `[à valider]`
- **S19** : les données stockées et le catalogue sont traités comme non fiables à l'affichage (voir S20), même s'ils viennent d'un administrateur.

### Frontend (XSS)

- **S20** : le panneau et la carte construisent le DOM avec le helper `h()` (`createElement`, `textContent`, `setAttribute`) ; interdits : `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval`, `new Function`, et toute URL `href` / `src` construite à partir d'une donnée de tâche ou du catalogue. Vérification : `grep -rnE "innerHTML|outerHTML|insertAdjacentHTML|document.write|eval\(|new Function" custom_components/household_maintenance/frontend/` doit être vide. (Observé dans le code ; `[à valider]` comme règle écrite.)
- **S21** : les `sources` du catalogue (URL externes) ne sont jamais envoyées aux clients. (Source : README « Sources justify the content; they are never sent to Home Assistant clients », `catalog.py:383-385`.)

### Données personnelles

- **S22** : toute donnée de tâche reste dans `.storage` de Home Assistant ; elle n'est ni journalisée en entier, ni envoyée hors de l'instance. Les attributs du capteur `sensor.household_maintenance_due` (titres des 3 premières tâches) sont enregistrés par le recorder de HA : n'y ajouter ni `assignees` ni `history`. `[à valider]`
- **S23** : les tests et fixtures n'utilisent que des données factices (titres génériques, UUID générés). (Source : `tests/fixtures/`.)

### CI, scripts et livraison

- **S24** : les identifiants de `scripts/verify_ha_runtime.py` sont jetables, servent uniquement au conteneur HA de CI lancé pour le job, et ne sont réutilisés nulle part. Aucun test ne vise une instance Home Assistant de production. (Source : `scripts/verify_ha_runtime.py:37-38`, README « Do not test against a production Home Assistant instance ».)
- **S25** : chaque workflow déclare `permissions` au plus juste ; seul `release.yml` a `contents: write`, au niveau du job. (Source : `release.yml:7-14` ; `[à valider]` pour `validate.yml`, qui n'a pas de bloc `permissions`.)
- **S26** : les actions GitHub tierces sont épinglées par SHA de commit, et les outils installés en CI ont une version fixée. `[à valider]`
- **S27** : les scripts (`scripts/*.py`, `verify.sh`, workflows) passent les arguments en liste à `subprocess` et ne construisent pas de commande shell avec une donnée externe. (Source : `scripts/verify_ha_runtime.py:423-424`, `scripts/bump_version.py:48` ; `[à valider]` comme règle écrite.)
- **S28** : seul `custom_components/household_maintenance/` est livré par HACS ; `prototype/` et `demo.py` n'y sont pas copiés, et `demo.py` n'écoute que sur `127.0.0.1`. (Source : README « Development and verification », `prototype/household_maintenance/local_demo.py:24`.)
