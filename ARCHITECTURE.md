# Architecture : Household Maintenance

Grille d'architecture du projet. Chaque règle a un numéro stable (`A1`, `A2`…), cité dans les briefs et les revues. Ne renumérote pas : une règle supprimée laisse son numéro vide, une nouvelle prend le suivant.

Les règles marquées « Décision du 2026-12-01 » ont été proposées par l'audit du 2026-12-01 puis validées par l'utilisateur (voir la section « Décisions du 2026-12-01 » de `docs/audit-2026-12-01.md`). Les autres citent leur source dans la doc ou le code.

Périmètre livré : `custom_components/household_maintenance/` (seul dossier installé par HACS). `prototype/` et `demo.py` restent dans le dépôt mais ne sont pas livrés.

## Couches

| Couche | Dossier / fichier | Responsabilité |
|---|---|---|
| Interface Home Assistant | `custom_components/household_maintenance/__init__.py` | Cycle de vie de l'entrée de config, commandes WebSocket `household_maintenance/*`, actions `trigger` / `complete`, contrôle des permissions, enregistrement du panneau et des fichiers statiques, événement `household_maintenance_updated`, écoute de l'événement externe `tag_scanned`, rappel quotidien NFC. |
| Interface Home Assistant | `config_flow.py` | Flux de configuration UI, une seule instance (`unique_id = DOMAIN`). |
| Interface Home Assistant | `sensor.py` | Entité `sensor.household_maintenance_due` : projection lue dans le store, rafraîchie sur événement, à minuit et toutes les 15 min. |
| Interface Home Assistant | `notifications.py` | `NotificationManager` : lit les registres d'appareils, appelle les services internes `notify.mobile_app_*` en arrière-plan, envoie les rappels quotidiens des tâches à tag et les confirmations de scan. Toute décision (quoi, quand, quel texte) est dans `model.py`. |
| Persistance | `store.py` | `MaintenanceStore` : seul écrivain des tâches et des membres (verrou `asyncio.Lock`), `homeassistant.helpers.storage.Store` (clé `household_maintenance.tasks`, version 8) et migrations au chargement. Garde en mémoire les instantanés d'annulation (60 s, non persistés). |
| Domaine (pur) | `model.py` | Validation des champs, construction et mutations de tâches, statuts, tri, projection API et capteur, fonctions pures du déclencheur d’entité, migrations v1→…→v8, règles pures des notifications, du scan NFC et du rappel quotidien. Aucun import Home Assistant, aucune I/O. |
| Domaine (sans HA) | `catalog.py` | Chargement et validation stricte du catalogue de modèles (`catalog/*.json`, `ids.lock`), choix de langue, projection client sans `sources`. Aucun import Home Assistant, mais lecture disque bloquante (`catalog.py:406-429`), appelée seulement dans l'executor (A11). |
| Interface Home Assistant | `tags.py` | Lecture seule du registre des tags NFC de Home Assistant (`hass.data` du composant `tag`, noms dans le registre d'entités) : liste `{"id", "name"}` et ids connus pour la validation. |
| Constantes | `const.py` | Domaine, clés de stockage, URL, noms d'actions et d'attributs. |
| Frontend | `frontend/panel.js`, `frontend/household-maintenance-card.js` | Panneau latéral et carte Lovelace en JavaScript natif, sans build ni dépendance. Parlent au backend uniquement par WebSocket. |
| Outillage (non livré) | `tests/`, `scripts/`, `verify.sh`, pipeline local (hors dépôt) | Tests unitaires sans HA, test runtime HA en conteneur jetable, bump de version, CI et release. |
| Prototype (non livré) | `prototype/`, `demo.py` | Prototype isolé historique, servi en local sur `127.0.0.1`. |

- **A1** : chaque module appartient à une seule couche du tableau et ne fait que la responsabilité de cette couche. (Source : structure du code.)

## Sens des dépendances

```
frontend/*.js ──WebSocket──▶ __init__.py ──▶ store.py ──▶ model.py
                                  │              └──────▶ catalog.py
sensor.py ──────────────────────▶ store.py
__init__.py ──▶ notifications.py ──▶ store.py, model.py
__init__.py ──▶ tags.py ──▶ entity_registry (HA)
__init__.py ──▶ model.py, catalog.py (constantes de schéma, langue, projection publique)
__init__.py, store.py, sensor.py, config_flow.py ──▶ const.py
```

`model.py` et `catalog.py` n'importent pas `const.py` (A3) : ils n'importent que la bibliothèque standard (`model.py:17-22`, `catalog.py:18-26`). `const.py` est importé par `__init__.py:19-34`, `store.py:15`, `sensor.py:14-21` et `config_flow.py:6`.

- **A2** : `model.py` et `catalog.py` n'importent rien de `homeassistant` ; tout ce qui dépend du temps reçoit `now` en paramètre. (Source : `model.py:3-6`, README « The unit tests need no Home Assistant ».)
- **A3** : pas de dépendance circulaire. `model.py` et `catalog.py` n'importent aucun autre module du paquet ; `store.py` n'importe ni `__init__.py` ni `sensor.py`. (Source : imports observés, `model.py:17-22`, `catalog.py:18-26`, `store.py:9-15`. Décision du 2026-12-01.)
- **A4** : le frontend ne lit et n'écrit les tâches que par les commandes WebSocket `household_maintenance/*` ; il ne lit pas `.storage` ni le bus d'événements brut. (Source : README « WebSocket API », `__init__.py:113-131`.)

## Conventions de nommage

- **A5** : fichiers Python en `snake_case.py` ; fichiers JS du frontend en `kebab-case.js` ; commandes WebSocket `household_maintenance/<verbe>` ; constantes partagées dans `const.py`. (Source : code observé.)
- **A6** : convention Home Assistant pour les fonctions : coroutine ou callback de boucle préfixé `async_`, helper privé préfixé `_`. (Décision du 2026-12-01.) Le code audité ne l'applique pas partout. Écarts actuels : les handlers WebSocket `websocket_*` (`__init__.py:116`, `:138`, `:156` et suivants), la coroutine `_known_references` (`__init__.py:107`), la coroutine `_mutate` (`__init__.py:212`) et le callback `forward` (`__init__.py:127`). Le nouveau code suit A6 ; les écarts existants se corrigent quand on touche ces fonctions.

## Où va quoi

| Je veux ajouter | Il va dans |
|---|---|
| Un champ de tâche ou une règle de validation | `model.py` (`_FIELD_ORDER`, `_normalise_fields`, `_validate_*`) |
| Une règle de statut, de tri ou de projection | `model.py` |
| Une opération sur les tâches | méthode `async_*` de `store.py` + branche de `_async_apply` dans `__init__.py` |
| Une commande WebSocket | `__init__.py` (schéma voluptuous qui fixe les clés + handler + `async_register_command`) |
| Une action Home Assistant | `__init__.py` (`_async_register_services`) + `services.yaml` + `strings.json` / `translations/` |
| Une entité | nouvelle plateforme (`sensor.py`, …) ajoutée à `PLATFORMS` |
| Un modèle de tâche du catalogue | `catalog/fr.json`, `catalog/en.json`, `catalog/ids.lock` |
| Un écran ou un libellé du panneau | `frontend/panel.js` (dictionnaire `I18N` fr/en) |
| Un élément de la carte Lovelace | `frontend/household-maintenance-card.js` |
| Un test unitaire | `tests/test_*.py` (sans HA) ; fixtures dans `tests/fixtures/` |
| Un test du frontend | `tests/js/*.test.mjs` (node --test, DOM simulé, sans dépendance npm) |
| Un test du contrat runtime | `scripts/verify_ha_runtime.py` |

- **A7** : tout nouveau code est placé selon ce tableau.

## Interdits et invariants

- **A8** : les valeurs métier des tâches (champs de tâche, `changes`, éléments d'activation, `actual_minutes` de la commande `complete`) sont validées dans `model.py` et refusées en `invalid_task`. Les schémas voluptuous de `__init__.py` fixent les clés acceptées et quelques contraintes de forme : types (`task_id: str`, `accept: bool`), énumérations de `list` (`status`, `sort`), taille du lot d'activation (1 à 50), conversion et plage d'`actual_minutes` pour l'action `complete`. Une violation d'un schéma de commande WebSocket (`__init__.py:45-70`) donne `invalid_format` ; une violation d'un schéma d'action (`__init__.py:73-81`, appliqués à l'enregistrement des actions, `__init__.py:358-359`) est refusée par Home Assistant avant le handler, sans `invalid_format`. (Source : `__init__.py:42-81`, README « Errors » `README.md:190`.)
- **A9** : toute mutation passe par `_async_apply` (partagé par les commandes WebSocket et les actions) et émet `household_maintenance_updated`. (Source : `__init__.py:180-185`.)
- **A10** : les permissions sont vérifiées côté serveur dans `__init__.py` avant `_async_apply` ; masquer un bouton dans le frontend n'est pas un contrôle. Pour les actions, un appel sans utilisateur (automatisation, script lancé par HA, tag NFC, bouton physique) est permis, y compris pour `trigger`, comme le fixe S15. (Source : README « Permissions » `README.md:168` et « Actions » `README.md:338-342`, `__init__.py:95-99`, `__init__.py:310-323`.)
- **A11** : aucune I/O bloquante dans la boucle d'événements : lecture de fichiers via `hass.async_add_executor_job`, persistance via `Store`. (Source : `__init__.py:290-294`, README « Files ».)
- **A12** : changer le format stocké impose d'incrémenter `STORAGE_VERSION`, d'ajouter une fonction `migrate_vN_to_vN+1` dans `model.py`, de la brancher dans `_MaintenanceStorage._async_migrate_func`, et de la tester. (Source : `const.py:3-7`, `store.py:21-31`, README « Migration ».)
- **A13** : un id de modèle du catalogue n'est jamais renommé, réutilisé ni retiré ; `ids.lock` ne fait que grandir ; un modèle se retire par `retired: true`. (Source : README « Identifiers ».)
- **A14** : le frontend est en JavaScript natif servi par l'intégration, sans étape de build et sans chargement réseau. (Source : README « loads nothing from the network ».)
- **A15** : `prototype/` et `demo.py` ne sont ni importés par `custom_components/` ni livrés. (Source : README « Development and verification » ; `grep -rn prototype custom_components/` ne trouve qu'une docstring.)
- **A16** : tout ce que `async_setup_entry` enregistre (panneau, URL JS extra, actions, données `hass.data`) est retiré dans `async_unload_entry`, pour qu'un rechargement de l'entrée fonctionne sans redémarrer Home Assistant. (Décision du 2026-12-01.) Précision d'application : ce que Home Assistant ne sait pas retirer (routes HTTP statiques, commandes WebSocket) est enregistré une seule fois pour la durée de vie du domaine, hors de `async_setup_entry` ou derrière un garde qui survit au déchargement. Aujourd'hui, `__init__.py:276-307` enregistre routes, URL extra, panneau et commandes dans le setup d'entrée, et `__init__.py:375-382` ne retire que les plateformes, les actions et `hass.data` (AUD-02). Les abonnements `async_track_state_change_event` et les minuteries du déclencheur d’entité sont eux aussi annulés dans `async_unload_entry` (E1, E2).
- **A17** : toute valeur numérique, date ou texte acceptée par `model.py` a une borne explicite, pour que `timedelta` et les conversions de fuseau ne puissent pas déborder. Bornes fixées : intervalle `recurrence.days` (et `recurrence_days` d'activation) de 1 à 3650 jours ; `advance_notice_days` de 0 à 365 ; années de `due_at` et `last_done_at` de 2000 à 2100 ; `title` ≤ 200 caractères ; `description` ≤ 4000 caractères ; `end_count` 1 à 10, `max_minutes` 0 à 1440 ; notification : titre ≤ 100, message ≤ 500, channel ≤ 64, au plus 10 appareils. Pour la récurrence `weekly` : `weekdays` est une liste de 1 à 7 entiers distincts de 0 à 6, `every_weeks` un entier de 1 à 4, `time` un `HH:MM` sur 24 heures, et l'ancre `anchor` une date ISO dont l'année est de 2000 à 2100. Les mêmes bornes s'appliquent aux valeurs venant du catalogue (validation de `catalog.py`, activation, acceptation d'une proposition de fréquence) et aux tâches relues de `.storage` (AUD-13, AUD-14). Le détail et le comportement en cas de dépassement sont dans S17. (Décision du 2026-12-01.) L'historique stocké est plafonné par tâche selon S18 : le principe est décidé, la valeur N = 100 est proposée.
- **A18** : un changement du contrat WebSocket, des actions ou du format stocké est documenté dans `README.md` et couvert par `scripts/verify_ha_runtime.py` ; un changement incompatible est une version majeure. (Source : README « Releases and versioning ».)
- **A19** : la version vient de `manifest.json`, est changée par `scripts/bump_version.py` avec son entrée `CHANGELOG.md` ; le tag et la release GitHub sont créés seulement par le pipeline local de release exécuté hors du dépôt, sur la machine du mainteneur. (Source : README « Releases and versioning ».)
- **A21** : `catalog/fr.json`, `catalog/en.json` et `catalog/ids.lock` sont livrés dans `custom_components/household_maintenance/catalog/` ; `verify.sh` échoue (code non nul) si l'un d'eux manque, et les tests de `tests/test_catalog_files.py` ne sont plus sautés. Le contenu de la branche `hm-cat-content` est fusionné avant la prochaine release. (Décision du 2026-12-01.)
- **A22** : l'événement externe `tag_scanned` (champs `tag_id`, `device_id`) est écouté dans `__init__.py` uniquement, abonnement retiré au déchargement de l'entrée (A16). Un scan est d'abord consommé par une commande `household_maintenance/scan_tag` en attente (liaison, 60 s max) ; sinon il passe par `_async_apply` (opération `tag_scan`), sous `operation_lock`, après le garde anti-double-scan de 60 s. Le téléphone est résolu par la config entry `mobile_app` (`data.user_id`), l'utilisateur par l'entité `person.*` liée, le membre par `person_entity_id`. Aucune donnée du bus n'est interprétée comme un service ou une commande. (Issue #53, décision 1.8.0.)

## Décisions (ADR)

Le dépôt n'a pas de dossier `docs/adr/`. Les décisions ci-dessous sont reconstituées depuis le README, le CHANGELOG et l'historique Git.

| ADR | Date | Décision | Raison |
|---|---|---|---|
| D-01 | 2026-11-29 (1.0.0) | Intégration locale : aucune dépendance cloud, aucun appel réseau sortant, données dans `.storage` de HA. | README, phrase d'introduction. |
| D-02 | 2026-11-29 (1.0.0) | Une seule entrée de config (`unique_id = DOMAIN`). | `config_flow.py:14-15`. |
| D-03 | 2026-11-29 (1.0.0) | Lecture et `complete` ouverts à tout utilisateur authentifié ; les autres mutations sont réservées aux administrateurs. Exception pour les actions : un appel sans utilisateur (automatisation) peut aussi appeler `trigger` (S15). | README « Permissions » `README.md:168`, « Actions » `README.md:338-342`. |
| D-04 | 2026-11-29 (1.0.0) | `subscribe` propre au domaine, parce que HA réserve `subscribe_events` aux administrateurs. | `__init__.py:116-121`. |
| D-05 | 2026-11-29 (1.1.0) | La carte est chargée sur tous les tableaux de bord via `add_extra_js_url`, sans ressource Lovelace manuelle. | CHANGELOG 1.1.0, `__init__.py:283-287`. |
| D-06 | non publiée (après 1.1.0) | Catalogue de modèles en lecture seule, livré dans le dépôt, validé strictement ; `sources` jamais envoyées aux clients. | README « Task catalog ». |
| D-07 | non publiée (après 1.1.0) | Stockage version 3 : lien `template_id` / `template_revision_seen`, entrées d'historique `declared`. | `const.py:3-7`. |
| D-08 | 2026-12-01 | Bornes des entrées : intervalle ≤ 3650 j, préavis ≤ 365 j, années 2000–2100, titre ≤ 200, description ≤ 4000 (A17, S17). | Audit AUD-01, AUD-05 ; décision de l'utilisateur. |
| D-09 | 2026-12-01 | Tout compte HA du foyer, invités compris, voit toutes les tâches, leurs descriptions et l'historique avec `user_id` (S22). | Audit AUD-10 ; décision de l'utilisateur. |
| D-10 | 2026-12-01 | L'historique stocké est plafonné par tâche (S18). Principe décidé ; valeur N = 100 proposée par l'audit. | Audit AUD-04 ; décision de l'utilisateur. |
| D-11 | 2026-12-01 | CI : toutes les actions épinglées par SHA ; chaque workflow déclare en tête un bloc `permissions` qui ne donne au plus que `contents: read` (`validate.yml` : `contents: read`) ; seul le job `release` élargit à `contents: write` ; mises à jour par Dependabot (S25, S26). | Audit AUD-03 ; décision de l'utilisateur. |
| D-12 | 2026-12-01 | Le catalogue est livré avant la prochaine release ; `verify.sh` échoue s'il manque (A21). | Audit AUD-06 ; décision de l'utilisateur. |
| D-13 | 2026-12-02 | Récurrence hebdomadaire « jours fixes » (`weekly`) : `weekdays` (0–6, semaine commençant le lundi), `every_weeks` (1–4), `time` (`HH:MM`), et une ancre `anchor` (lundi de la semaine de référence) ; l'échéance suit le calendrier, pas la date de réalisation. Format stocké porté en version 4. | Décision utilisateur R5. |
| D-14 | 2026-12-02 | CI : le job `home-assistant-runtime` teste la version minimale de Home Assistant (déclarée dans `hacs.json`) **et** la version de production, via une matrice d'images Docker aux tags exacts (jamais `latest`/`stable`), et le nom de check `home-assistant-runtime` reste porté par un job agrégateur qui échoue si l'une des deux exécutions échoue. | Correctif 1.3.1. |
| D-15 | 2026-12-02 | E1 : un champ facultatif `trigger` relie une tâche `triggered` à une entité HA, avec deux types : `state` (transition vers `to`) et `cycle_end` (démarrage au-dessus de X W pendant N min, fin sous Y W pendant Z min). Bornes : `entity_id` `domaine.objet` de 255 caractères au plus et existante à la validation, `to` de 1 à 64 caractères, puissances 0–100 000 W avec `end_below_w < start_above_w`, durées entières 0–240 min. | Issue #9, décisions propriétaire E1. |
| D-16 | 2026-12-02 | E2 : la phase du cycle et ses horodatages sont persistés dans le store ; une entité `unavailable`/`unknown` ou une valeur non numérique fige l'état sans rien déclencher ni annuler, et les durées ne progressent pas. La transition (phase, durées, décision) est une fonction pure de `model.py` testée sans HA. | Issue #9, décisions propriétaire E2. |
| D-17 | 2026-12-02 | E3 : le déclenchement par entité a exactement l'effet de l'action `household_maintenance.trigger` (`due_at` à maintenant, une échéance déjà posée est conservée), passe par `_async_apply` et émet `household_maintenance_updated`. Le champ `trigger` n'est accepté que sur `triggered` ; le poser ou le modifier reste réservé aux administrateurs. | Issue #9, décisions propriétaire E3. |
| D-18 | 2026-12-02 | E4 : les modèles `triggered` du catalogue portent un `trigger_hint` facultatif, sans `entity_id`, validé avec les mêmes bornes ; `schema_version` reste 1, la valeur est identique en fr et en, et les modèles concernés passent en `revision` 2. | Issue #9, décisions propriétaire E4. |
| D-19 | 2026-12-02 | E5 : le panneau affiche une section « Déclencheur » (type, sélecteur d'entités `ha-selector` avec repli texte, valeur ou quatre seuils pré-remplis par le hint) et, pour tous, « Relié à … » avec l'état en direct ; la projection `list` ajoute un `trigger_state` en lecture seule. Tous les libellés passent par les dictionnaires fr/en. | Issue #9, décisions propriétaire E5. |
| D-20 | 2026-12-02 | U1 : membres du foyer (`members`) dans le store (jamais supprimés, archivés), commandes `members`/`member_create`/`member_update`/`member_archive`, `last_member_id` persisté. L'historique enregistre le `member_id` (déclaratif, choisi dans la popup, validé côté serveur) **et** le `user_id` du compte HA (toujours pris de la session/du contexte, jamais du client). Amende S14. | Décisions propriétaire U1. |
| D-21 | 2026-12-02 | U4/U5 : `undo` (restauration 60 s d'une complétion ou d'un report, jeton `secrets.token_urlsafe` à usage unique, auteur ou admin seulement) et `postpone` (échéance reportée, entrée d'historique `postponed` exclue des durées et de `last_completed_at`). | Décisions propriétaire U4/U5. |
| D-22 | 2026-12-02 | U2 : champ `icon` facultatif sur la tâche et sur le modèle du catalogue (contenu des icônes de modèles fait au lot B) ; projection `list` ajoute `display_icon` (tâche → modèle → pièce → `mdi:broom`). Format stocké porté en version 6. | Décisions propriétaire U2. |
| D-23 | 2026-12-02 | U8 : fourchette idéale `grace_days` (0..365) — une tâche n'est `overdue` qu'après `due_at + grace_days` ; entre les deux elle est `due`. Défaut à l'activation depuis un modèle `interval` (`max(0, max_days - days)`), backfill dans la migration v5→v6 (catalogue passé en paramètre). Projection `list` ajoute `grace_days` et `late_at`. | Décision propriétaire U8. |
| D-24 | 2026-12-03 | Affichage des dates : une seule fonction `formatDate` par composant (panneau, carte) suit le profil HA `hass.locale.date_format` (`DMY`/`MDY`/`YMD` en `jj/mm/aaaa` avec `/`, `language`, `system`) et `time_format` (`12`, `24`, `language`, `system`), dans le fuseau HA. Les champs `<input type=date/datetime-local>` ne changent pas. La carte affiche l'échéance par cette fonction. | Bug 1.5.4 : `dateStyle: "medium"` ignorait le profil. |
| D-25 | 2026-12-03 | DOM : `h()` ignore les enfants null ; tout appel direct à `append`/`replaceChildren` ne reçoit que des nœuds (le vrai DOM écrit « null » pour un argument null). Test de rendu `no-null-render` sur toutes les vues, avec un faux DOM fidèle à ce comportement. | Bug 1.5.4 : « nullnull » dans l'onglet Membres. |
| D-26 | 2026-12-03 | Carte allégée : par défaut icône, titre, statut, échéance relative (`relativeDue`, jours calendaires dans le fuseau HA, `Intl.RelativeTimeFormat`, date courte HA au-delà de 14 j), pièce, durée et boutons ; récurrence, capteur lié et date absolue masqués. L'option `show` (7 booléens, défauts fixés dans `SHOW_DEFAULTS`) règle le contenu ; `normalizeConfig` refuse clé inconnue ou valeur non booléenne. Éditeur : section `expandable` « Contenu affiché ». | Demande utilisateur 1.6.0 : « moins d'infos dans la carte ». |
| D-27 | 2026-12-09 | `cycle_end` : `end_count` (1–10, défaut 1) déclenche au N-ième passage sous `end_below_w` tenu `end_for_min` ; un passage ne compte qu'après un retour à `>= end_below_w` (ré-armement). E2 inchangé. `trigger_state` expose `end_passes`, et `last_cycle` (`ended_at`, `end_passes`, `reason` : `end` ou `max_minutes`) jusqu'au démarrage suivant. | Issue #46 : lave-vaisselle à ouverture de porte, séchage à 3–4 W avant la fin réelle. |
| D-28 | 2026-12-09 | `cycle_end` : `max_minutes` (0–1440, 0 = désactivé). Quand le cycle atteint cette durée, la tâche est **déclenchée** même sans fin détectée, puis le cycle repasse à idle (log info, id de tâche seul). Le détecteur de départ n'est réarmé qu'après un retour sous `end_below_w` pendant `end_for_min` (`start_locked`) : une machine restée en puissance haute ne redéclenche pas le même cycle. Les opérations (`_async_apply`) s'exécutent sous `operation_lock` du snapshot de notification à sa prise en charge, appels `notify` hors verrou. Le temps `unavailable` ne compte pas. | Issue #46, décision utilisateur sur la PR #47 : mieux vaut une tâche en trop qu'un cycle perdu en silence. |
| D-29 | 2026-12-09 | Notifications gérées par l'intégration, **réservées aux tâches `triggered`**, désactivées par défaut. `notify` est refusé sur les autres récurrences et supprimé quand une tâche quitte `triggered`. Défauts globaux dans les options de l'entrée, surcharges par tâche. Envoi par les services internes `notify.mobile_app_<appareil>`, sans minuterie d'échéance. | Issue #46, décision utilisateur sur la PR #47. |
| D-30 | 2026-12-09 | Événement notifié : la tâche passe de dormante (sans `due_at`) à due. Une notification par déclenchement. Rien quand la notification est activée sur une tâche déjà en attente, ni à l'arrivée d'une date reportée. | Issue #46, suite de D-29. |
| D-31 | 2026-12-09 | Plage horaire `[début, fin[` (défaut 09:00–23:00, peut passer minuit, début = fin = toute la journée), contrôlée à l'envoi. Hors plage : notification supprimée, jamais reportée. | Issue #46, décision propriétaire explicite. |
| D-32 | 2026-12-09 | `clear_notification` avec le tag `household_maintenance_<task_id>` dès que la tâche n'est plus due (complétion, report, suppression), vers les appareils qui l'ont reçue (mémorisés dans le store, `notify_state`). | Issue #46. |
| D-33 | 2026-12-09 | Store version 7 : `notify`, `notify_state`, `end_count`, `max_minutes` et compteurs du cycle. | A12. |
| D-34 | 2026-12-11 | CI et release exécutées par un pipeline local sur la machine du mainteneur, sans GitHub Actions ; les résultats sont publiés en statuses de commit `ci/*` par l'outil d'orchestration, jamais par les contrôles eux-mêmes, et la release manifest reste identique (tag `vX.Y.Z`, notes du CHANGELOG). Le contrôle HACS local est un équivalent partiel de la HACS Action officielle (structure et métadonnées), pas l'action officielle elle-même. Remplace D-11 et D-14 pour le mécanisme d'exécution ; leurs exigences de fond (moindre privilège, versions épinglées, matrice des deux versions HA) restent portées par les pipelines locales. | Décision de l'utilisateur (2026-12-11) : GitHub Actions coupé sur le dépôt. |
| D-35 | 2026-12-16 | Tâches liées à des tags NFC (`tags: []`, stockage v8) : le scan d'un tag valide toutes les tâches liées dues/en retard, sinon la plus proche à échéance ; sans téléphone/membre connu la validation a lieu avec `member_id: null` ; anti double scan 60 s ; confirmation « ✓ <tâche> validée » au seul téléphone qui a scanné, même tag que le rappel. Les notifications sont autorisées sur une tâche déclenchée ou liée à au moins un tag. Le registre des tags est lu côté backend (`hass.data` du composant `tag`, noms via le registre d'entités). | Issue #53, décisions PO/PM (1.8.0). |
| D-36 | 2026-12-16 | Rappel quotidien des tâches à tag à l'heure globale `notify_reminder_time` (défaut `20:00`, heure HA) : tâches liées à un tag, dues/au retard, `notify.enabled` vrai ; appareils de la tâche ou globaux, filtrés sur les téléphones à la maison uniquement, sans report si personne n'est à la maison ; texte fixe « <tâche> n'est pas faite » / « Scannez le tag pour la valider. ». | Issue #53, décisions PO (1.8.0). |

- **A20** : le code respecte les décisions ci-dessus ; un changement de décision passe par une nouvelle ligne de ce tableau (ou un ADR dans `docs/adr/` si le dossier est créé). (Décision du 2026-12-01.)
