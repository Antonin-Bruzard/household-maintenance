# Sécurité : Household Maintenance

Grille de sécurité du projet. Chaque règle a un numéro stable (`S1`, `S2`…), cité dans les briefs et les revues. Ne renumérote pas.

Les règles marquées « Décision du 2026-12-01 » ont été proposées par l'audit du 2026-12-01 puis validées par l'utilisateur (voir la section « Décisions du 2026-12-01 » de `docs/audit-2026-12-01.md`). Les autres citent leur source dans la doc ou le code.

Contexte : intégration Home Assistant locale, distribuée par HACS depuis un dépôt GitHub **public**. Elle n'ouvre aucun port, n'appelle aucun service externe et n'a aucune dépendance Python ni JavaScript tierce à l'exécution. Ses utilisateurs sont les comptes Home Assistant de l'installation (administrateurs et membres du foyer).

## Secrets

- **S1** : aucun secret (clé, token, mot de passe, certificat privé) dans le code, les tests, les fixtures, la config versionnée ou l'historique de la branche. Les secrets viennent de l'environnement ou d'un gestionnaire de secrets. Jetons en usage : le pipeline local de release utilise un jeton GitHub pour créer le tag et la release ; `scripts/verify_ha_runtime.py` crée à l'exécution des jetons Home Assistant pour le conteneur jetable des contrôles (`scripts/verify_ha_runtime.py:251-262`, `:449-455`), sans les afficher. Aucun de ces jetons n'est versionné, et les contrôles de validation ne reçoivent aucun jeton d'écriture.

## Entrées

- **S2** : toute entrée externe (commande WebSocket, action HA, configuration de carte, fichier du catalogue, `.storage` relu, événement HA `tag_scanned`) est validée au point d'entrée : type, taille, format, valeurs permises. Pour ce projet : les schémas voluptuous de `__init__.py` fixent les clés, `model.py` valide les valeurs (Source : `__init__.py:42-43`), `catalog.py` valide le catalogue strictement (Source : README « Schema »), la carte rejette une config invalide, y compris les clés inconnues et valeurs non booléennes de `show` (Source : README « Lovelace card »). Les tâches relues de `.storage` sont validées au conteneur (`store.py:47-53`) puis une par une par `model.validate_stored_task` (récurrence de chaque type, ancre `weekly`, `tags`), qui lève `ValueError` sur corruption (AUD-13). Les champs `tags` sont validés par `model.validate_tags` (liste d'identifiants de 1 à 128 caractères sans caractère de contrôle, dédoublonnée, ids connus du registre `tag` sauf tags déjà liés).

## Injections

- **S3** : SQL : requêtes paramétrées ; aucune concaténation de données externes. (Le projet n'a pas de SQL : `N-A` tant que cela reste vrai.)
- **S4** : shell : aucune donnée externe interprétée par un shell (arguments en liste, pas de `eval`, variables entre guillemets). S'applique à `scripts/`, `verify.sh` et au pipeline local.
- **S5** : XSS : toute donnée affichée est échappée selon son contexte ; aucun HTML brut non assaini.

## Authentification et autorisations

- **S6** : chaque action protégée vérifie l'identité côté serveur. Pour ce projet : tout passe par la connexion WebSocket authentifiée de Home Assistant ou par `hass.services` ; pas d'accès anonyme. (Source : README « Permissions ».)
- **S7** : chaque accès à une ressource vérifie que cet utilisateur a le droit d'y accéder ; refus par défaut. Pour ce projet : les mutations sont réservées aux administrateurs par défaut (`admin_only=True`, `__init__.py:218`) ; seules la lecture, `subscribe`, `catalog` et `complete` sont ouvertes à tout utilisateur authentifié. (Source : README « Permissions ».)

## Dépendances

- **S8** : chaque dépendance ajoutée est justifiée (besoin, maintenance, licence), avec une version fixée par le lockfile et sans vulnérabilité connue non traitée. Pour ce projet : `manifest.json` n'a pas de `requirements` et le frontend n'a aucune bibliothèque ; ajouter une dépendance d'exécution est une décision d'architecture.

## Logs et erreurs

- **S9** : aucun secret, token ou donnée sensible dans les logs ; les erreurs renvoyées à l'utilisateur n'exposent pas de détails internes. Pour ce projet : les erreurs client sont `invalid_task` / `not_found` / `unauthorized` / `not_loaded` / `invalid_format` (README « Errors », `README.md:190`). Les messages diffèrent selon le chemin : `unauthorized` et `not_loaded` ont un message fixe (`__init__.py:88-99`) ; `not_found` vient d'un `KeyError` et son message est l'id de tâche demandé ; `invalid_task` porte le texte de la `ValueError`, qui peut reprendre la valeur refusée (ex. un `area_id` inconnu, `model.py:150-157`), les deux étant envoyés par `__init__.py:102-104` ; `invalid_format` porte le détail de l'erreur de schéma WebSocket. Le journal d'erreur du catalogue reprend le détail de la validation, y compris l'id fautif (`catalog.py:338-339`, `catalog.py:438-440`). Risque à surveiller, sans fuite constatée : un message ou un journal qui reprend une valeur refusée peut répéter une donnée sensible si un client en envoie une par erreur ; aucun secret ne doit être passé dans ces champs, et un nouveau message d'erreur ne doit pas reprendre plus que la valeur nécessaire au diagnostic.

## Données personnelles

- **S10** : les données personnelles sont limitées au besoin, protégées, absentes des tests et fixtures (données factices), et ne partent vers aucun service externe non prévu. Pour ce projet : ids d'utilisateurs HA dans `assignees` et `history[].user_id`, textes libres des tâches ; aucune statistique de retard par personne. (Source : README « Data model ».)

## Règles propres au projet

### Exposition réseau

- **S11** : l'intégration n'ouvre aucun port et ne fait aucun appel réseau sortant ; le frontend ne charge rien depuis le réseau (pas de CDN, pas de `fetch` externe, pas d'`import()` distant). (Source : README introduction et « loads nothing from the network ».) Les notifications (S32–S35) passent par un appel de service interne à Home Assistant ; l'envoi vers le téléphone relève de l'intégration `mobile_app`.
- **S12** : les seules routes HTTP ajoutées sont les deux fichiers statiques `/household_maintenance/panel.js` et `/household_maintenance/household-maintenance-card.js` ; aucune route API HTTP propre. (Source : `__init__.py:280-283`.)

### Authentification et autorisations

- **S13** : chaque nouvelle commande WebSocket de mutation appelle `_mutate` avec `admin_only=True` sauf décision explicite documentée dans le README. (Source : `__init__.py:213-229`, README « Permissions ».)
- **S14** : le compte Home Assistant inscrit dans l'historique (`user_id`) vient toujours de `connection.user.id` (commandes WebSocket) ou de `call.context.user_id` (actions), jamais d'un champ fourni par le client. Le `member_id` (membre du foyer choisi dans la popup) est, lui, déclaratif : le client le fournit, mais le serveur le valide contre les membres actifs du store (`model.resolve_member_id`) et ne le confond jamais avec le compte HA. Un client ne peut donc pas falsifier le compte qui a saisi une action. (Source : README « The user recorded in a completion's history is always the authenticated user », `__init__.py:338-342`, décision U1.)
- **S15** : l'action `household_maintenance.trigger` est refusée à un utilisateur non administrateur et permise sans utilisateur (automatisations) ; toute nouvelle action suit la même règle sauf si elle est aussi ouverte que la commande WebSocket correspondante. (Source : `__init__.py:310-323`, README « Actions ».)
- **S16** : masquer un contrôle dans le panneau n'est jamais un contrôle d'accès ; chaque refus existe côté serveur. (Source : README « they are not shown to other users (see Permissions) » + contrôle serveur.)

### Entrées non fiables

- **S17** : `model.py` refuse en `ValueError` (donc `invalid_task` côté client et `ServiceValidationError` côté action) toute valeur hors de ces bornes :
  - intervalle `recurrence.days` et `recurrence_days` d'activation : entier de 1 à 3650 jours ;
  - `advance_notice_days` : entier de 0 à 365 ;
  - `grace_days` (fourchette idéale, U8) : entier de 0 à 365 ;
  - `due_at` et `last_done_at` : année de 2000 à 2100, après conversion en UTC ;
  - `weekly.weekdays` : liste de 1 à 7 entiers distincts de 0 à 6 (0 = lundi … 6 = dimanche) ;
  - `weekly.every_weeks` : entier de 1 à 4 ;
  - `weekly.time` : `HH:MM` sur 24 heures ;
  - `weekly.anchor` : date ISO dont l'année est de 2000 à 2100 ;
  - `title` : 1 à 200 caractères après `strip()` ;
  - `description` : au plus 4000 caractères après `strip()`, ou null ;
  - `sidebar_title` (nom de l'entrée du menu latéral, option) : 1 à 40 caractères après `strip()`.
  - `trigger.entity_id` : chaîne `domaine.objet` valide (minuscules, chiffres et `_` de part et d'autre du point), 255 caractères au plus ; l'entité doit exister au moment de la validation dans `__init__.py`, sinon `invalid_task` ;
  - `trigger.to` (déclencheur `state`) : chaîne de 1 à 64 caractères ;
  - `trigger.start_above_w` et `trigger.end_below_w` (`cycle_end`) : nombre fini de 0 à 100 000, avec `end_below_w < start_above_w` ;
  - `trigger.start_for_min` et `trigger.end_for_min` (`cycle_end`) : entiers de 0 à 240 ;
  - `trigger.end_count` : entier de 1 à 10 ; `trigger.max_minutes` : entier de 0 à 1440 (`cycle_end`) ;
  - notification (`notify` et options) : titre ≤ 100 caractères, message ≤ 500, channel ≤ 64, au plus 10 appareils, identifiants `[A-Za-z0-9_-]{1,64}` d'appareils `mobile_app` existants à la validation (un appareil déjà enregistré sur la tâche reste accepté), heures `HH:MM` (dont `notify_reminder_time`, défaut `20:00`) ;
  - `tags` : liste d'identifiants de tags d'au plus 128 caractères, non vides, sans caractère de contrôle, sans doublon, ids connus du registre `tag` de Home Assistant à la validation (un tag déjà lié reste accepté et retirable même s'il a été supprimé de HA) ;
  - `trigger_hint` du catalogue : mêmes bornes que `trigger` sans `entity_id`, et refusé hors d'un modèle `triggered`.
  - membre du foyer (`members`) : `name` de 1 à 40 caractères après `strip()`, unique sans tenir compte de la casse parmi les membres non archivés ; au plus 20 membres non archivés ; `icon` facultatif `mdi:[a-z0-9-]+` de 64 caractères au plus ; `color` facultative `#RRGGBB` ; `person_entity_id` facultatif, `person.*`, existant au moment de la validation dans `__init__.py`.
  - icône de tâche (`icon`) : même borne que l'icône de membre ; icône de catalogue : même forme, valeur identique en fr et en en.
  - report (`postpone.until`) : strictement après maintenant et au plus 365 jours plus tard ; pour une tâche `weekly`, au plus à l'occurrence suivant l'échéance actuelle.
  Les abonnements et minuteries créés pour un déclencheur sont annulés au déchargement (A16). Une entité `unavailable`/`unknown` fige l'état sans déclencher ni annuler : aucune donnée n'est interprétée tant qu'une valeur valide ne revient pas (E2).
  (Décision du 2026-12-01, complétée le 2026-12-02 pour `weekly`, `sidebar_title` et le déclencheur d'entité, et le 2026-12-02 pour les membres, les icônes, le report et `grace_days`.)
- **S18** : l'historique **stocké** d'une tâche est plafonné (décision du 2026-12-01). Valeur proposée par l'audit : **N = 100** entrées. À chaque ajout (complétion ou date déclarée), les entrées les plus anciennes par `completed_at` sont supprimées au-delà de N, déclarées comprises. L'entrée la plus récente reste, donc `last_completed_at` ne change pas ; cette valeur peut être une date déclarée (`model.py:370-375`, `model.py:510`). Ce plafond est par tâche ; le nombre total de tâches relève de S29. Choix de N : 100 entrées couvrent environ 3 mois pour une tâche quotidienne, 2 ans pour une tâche hebdomadaire et 8 ans pour une tâche mensuelle, pour environ 13 Ko par tâche dans `.storage` et dans chaque réponse `list`. (Décision du 2026-12-01 pour le principe du plafond ; la valeur N reste une proposition.)
- **S29** : le nombre de tâches stockées est borné à 1000, pour que `list` et la réécriture complète de `.storage` restent rapides. (Décision du 2026-12-01.)
- **S19** : les données stockées et le catalogue sont traités comme non fiables à l'affichage (voir S20), même s'ils viennent d'un administrateur.

### Frontend (XSS)

- **S20** : le panneau et la carte construisent le DOM avec le helper `h()` (`createElement`, `textContent`, `setAttribute`) ; interdits : `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval`, `new Function`, et toute URL `href` / `src` construite à partir d'une donnée de tâche ou du catalogue. Vérification : `grep -rnE "innerHTML|outerHTML|insertAdjacentHTML|document.write|eval\(|new Function" custom_components/household_maintenance/frontend/` doit être vide. (Observé dans le code. (Décision du 2026-12-01.))
- **S21** : les `sources` du catalogue (URL externes) ne sont jamais envoyées aux clients. (Source : README « Sources justify the content; they are never sent to Home Assistant clients », `catalog.py:383-385`.)

### Données personnelles

- **S22** : tout compte Home Assistant du foyer, invités compris, voit toutes les tâches, leurs descriptions et leur historique avec `user_id`. C'est voulu : ne pas filtrer la projection `list` par rôle. Ces données restent dans `.storage` de Home Assistant ; elles ne sont ni journalisées en entier, ni envoyées hors de l'instance. (Décision du 2026-12-01.)
- **S30** : les attributs du capteur `sensor.household_maintenance_due`, enregistrés par le recorder de HA, ne contiennent ni `assignees`, ni `history`, ni `description`. (Décision du 2026-12-01.)
- **S23** : les tests et fixtures n'utilisent que des données factices (titres génériques, UUID générés). (Source : `tests/fixtures/`.)

### Notifications

- **S32** : un titre ou un message de notification n'est jamais interprété comme template Jinja. Les services `notify` historiques de HA rendent ces champs : `model.plain_text` insère un espace de largeur nulle dans `{{`, `{%` et `{#`, y compris pour le titre de tâche utilisé par défaut. Vérifié par `scripts/verify_ha_runtime.py`. (Décision du 2026-12-09.)
- **S33** : les seuls services appelés sont `notify.mobile_app_*`, construits à partir du registre des appareils, jamais à partir d'un nom de service fourni par un client. Aucun appel réseau direct (S11). (Décision du 2026-12-09.)
- **S34** : un message qui est une commande de l'application compagnon (`clear_notification`, `remove_channel`, `request_location_update`, `update_widgets`, `update_sensors`, `tts`, `command_*`) est refusé ; les clés de `data` sont fixées par le serveur. (Décision du 2026-12-09.)
- **S35** : les logs d'échec de notification contiennent seulement l'id de tâche (et le type d'exception pour un appel en échec), jamais l'id de l'appareil, ni le nom du service `notify.mobile_app_*` (dérivé du nom du téléphone), ni le titre, ni le message, ni le texte de l'exception. (Décision du 2026-12-09, révisée le 2026-12-16 après revue.)
- **S36** : événement externe `tag_scanned` : `tag_id` et `device_id` sont traités comme non fiables — types et longueurs vérifiés (`tag_id` ≤ 128 caractères, `device_id` ≤ 64), ignorés sinon. L'identité (utilisateur HA du téléphone, membre du foyer) vient de la config entry `mobile_app` et des entités `person.*` de Home Assistant, jamais d'un champ fourni par l'événement. Un scan ne peut valider que des tâches existantes liées au tag, avec `actual_minutes` toujours `null` et sans exiger de membre ; le garde anti-double-scan (60 s par tag) et le délai de liaison (60 s) sont en mémoire, sans écriture arbitraire. Seuls les événements `tag_scanned` sont écoutés, et l'abonnement est retiré au déchargement. (Décision 1.8.0, issue #53.)

### CI, scripts et livraison

- **S24** : les identifiants de `scripts/verify_ha_runtime.py` sont jetables, servent uniquement au conteneur HA jetable lancé par les contrôles, et ne sont réutilisés nulle part. Aucun test ne vise une instance Home Assistant de production. (Source : `scripts/verify_ha_runtime.py:37-38`, README « Do not test against a production Home Assistant instance ».)
- **S25** : les contrôles s'exécutent avec des droits minimaux. Les contrôles de validation (contrat local, Hassfest, contrôle HACS local partiel, runtime HA) n'écrivent rien sur GitHub : les statuses de commit sont écrits par l'outil d'orchestration, jamais par les contrôles eux-mêmes. Seule l'étape de release du pipeline local dispose d'un droit d'écriture (`contents: write`) pour créer le tag et la release. (Décision du 2026-12-01, révisée le 2026-12-11 pour les pipelines locales.)
- **S26** : le pipeline local n'exécute aucune action GitHub tierce ; les outils qu'il installe ou exécute sont épinglés par version exacte ou digest (S31). (Décision du 2026-12-01, révisée le 2026-12-11 pour les pipelines locales.)
- **S27** : les scripts (`scripts/*.py`, `verify.sh`, pipeline local) passent les arguments en liste à `subprocess` et ne construisent pas de commande shell avec une donnée externe. (Source : `scripts/verify_ha_runtime.py:423-424`, `scripts/bump_version.py:48`. (Décision du 2026-12-01.))
- **S28** : seul `custom_components/household_maintenance/` est livré par HACS ; `prototype/` et `demo.py` n'y sont pas copiés, et `demo.py` n'écoute que sur `127.0.0.1`. (Source : README « Development and verification », `prototype/household_maintenance/local_demo.py:24`.)
- **S31** : les outils installés par les contrôles et le pipeline local ont une version fixée : paquets Python par `pip install <paquet>==<version>`, images Docker par `@sha256:`, et versions d'interpréteur fixées (Python 3.13, Node 22.13.0). (Décision du 2026-12-01, révisée le 2026-12-11 pour les pipelines locales.)
