# Architecture : Household Maintenance

Grille d'architecture du projet. Chaque règle a un numéro stable (`A1`, `A2`…), cité dans les briefs et les revues. Ne renumérote pas : une règle supprimée laisse son numéro vide, une nouvelle prend le suivant.

Les règles marquées `[à valider]` sont proposées par l'audit du 2026-12-01 (`docs/audit-2026-12-01.md`) sans être déjà établies par la doc ou le code. Les règles marquées « Décision du 2026-12-01 » ont été tranchées par l'utilisateur (voir la section « Décisions du 2026-12-01 » du rapport d'audit). Les autres citent leur source.

Périmètre livré : `custom_components/household_maintenance/` (seul dossier installé par HACS). `prototype/` et `demo.py` restent dans le dépôt mais ne sont pas livrés.

## Couches

| Couche | Dossier / fichier | Responsabilité |
|---|---|---|
| Interface Home Assistant | `custom_components/household_maintenance/__init__.py` | Cycle de vie de l'entrée de config, commandes WebSocket `household_maintenance/*`, actions `trigger` / `complete`, contrôle des permissions, enregistrement du panneau et des fichiers statiques, événement `household_maintenance_updated`. |
| Interface Home Assistant | `config_flow.py` | Flux de configuration UI, une seule instance (`unique_id = DOMAIN`). |
| Interface Home Assistant | `sensor.py` | Entité `sensor.household_maintenance_due` : projection lue dans le store, rafraîchie sur événement, à minuit et toutes les 15 min. |
| Persistance | `store.py` | `MaintenanceStore` : seul écrivain des tâches (verrou `asyncio.Lock`), `homeassistant.helpers.storage.Store` (clé `household_maintenance.tasks`, version 3) et migrations au chargement. |
| Domaine (pur) | `model.py` | Validation des champs, construction et mutations de tâches, statuts, tri, projection API et capteur, migrations v1→v2→v3. Aucun import Home Assistant. |
| Domaine (pur) | `catalog.py` | Chargement et validation stricte du catalogue de modèles (`catalog/*.json`, `ids.lock`), choix de langue, projection client sans `sources`. Aucun import Home Assistant. |
| Constantes | `const.py` | Domaine, clés de stockage, URL, noms d'actions et d'attributs. |
| Frontend | `frontend/panel.js`, `frontend/household-maintenance-card.js` | Panneau latéral et carte Lovelace en JavaScript natif, sans build ni dépendance. Parlent au backend uniquement par WebSocket. |
| Outillage (non livré) | `tests/`, `scripts/`, `verify.sh`, `.github/workflows/` | Tests unitaires sans HA, test runtime HA en conteneur jetable, bump de version, CI et release. |
| Prototype (non livré) | `prototype/`, `demo.py` | Prototype isolé historique, servi en local sur `127.0.0.1`. |

- **A1** : chaque module appartient à une seule couche du tableau et ne fait que la responsabilité de cette couche. (Source : structure du code.)

## Sens des dépendances

```
frontend/*.js ──WebSocket──▶ __init__.py ──▶ store.py ──▶ model.py
                                  │              └──────▶ catalog.py
sensor.py ──────────────────────▶ store.py
__init__.py ──▶ model.py, catalog.py (constantes de schéma, langue, projection publique)
tous ──▶ const.py
```

- **A2** : `model.py` et `catalog.py` n'importent rien de `homeassistant` ; tout ce qui dépend du temps reçoit `now` en paramètre. (Source : `model.py:3-6`, README « The unit tests need no Home Assistant ».)
- **A3** : pas de dépendance circulaire. `model.py` et `catalog.py` n'importent aucun autre module du paquet ; `store.py` n'importe ni `__init__.py` ni `sensor.py`. (Source : imports observés ; `[à valider]` comme règle écrite.)
- **A4** : le frontend ne lit et n'écrit les tâches que par les commandes WebSocket `household_maintenance/*` ; il ne lit pas `.storage` ni le bus d'événements brut. (Source : README « WebSocket API », `__init__.py:113-131`.)

## Conventions de nommage

- **A5** : fichiers Python en `snake_case.py` ; fichiers JS du frontend en `kebab-case.js` ; commandes WebSocket `household_maintenance/<verbe>` ; constantes partagées dans `const.py`. (Source : code observé.)
- **A6** : convention Home Assistant pour les fonctions : coroutine ou callback de boucle préfixé `async_`, helper privé préfixé `_`. (Source : code observé ; `[à valider]` comme règle écrite.)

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
| Un test du contrat runtime | `scripts/verify_ha_runtime.py` |

- **A7** : tout nouveau code est placé selon ce tableau.

## Interdits et invariants

- **A8** : les schémas voluptuous de `__init__.py` ne fixent que les clés acceptées ; la validation des valeurs est dans `model.py`, pour que toute valeur invalide donne `invalid_task`. (Source : `__init__.py:42-43`.)
- **A9** : toute mutation passe par `_async_apply` (partagé par les commandes WebSocket et les actions) et émet `household_maintenance_updated`. (Source : `__init__.py:180-185`.)
- **A10** : les permissions sont vérifiées côté serveur dans `__init__.py` avant `_async_apply` ; masquer un bouton dans le frontend n'est pas un contrôle. (Source : README « Permissions », `__init__.py:95-99`, `__init__.py:310-323`.)
- **A11** : aucune I/O bloquante dans la boucle d'événements : lecture de fichiers via `hass.async_add_executor_job`, persistance via `Store`. (Source : `__init__.py:290-294`, README « Files ».)
- **A12** : changer le format stocké impose d'incrémenter `STORAGE_VERSION`, d'ajouter une fonction `migrate_vN_to_vN+1` dans `model.py`, de la brancher dans `_MaintenanceStorage._async_migrate_func`, et de la tester. (Source : `const.py:3-7`, `store.py:21-31`, README « Migration ».)
- **A13** : un id de modèle du catalogue n'est jamais renommé, réutilisé ni retiré ; `ids.lock` ne fait que grandir ; un modèle se retire par `retired: true`. (Source : README « Identifiers ».)
- **A14** : le frontend est en JavaScript natif servi par l'intégration, sans étape de build et sans chargement réseau. (Source : README « loads nothing from the network ».)
- **A15** : `prototype/` et `demo.py` ne sont ni importés par `custom_components/` ni livrés. (Source : README « Development and verification » ; `grep -rn prototype custom_components/` ne trouve qu'une docstring.)
- **A16** : tout ce que `async_setup_entry` enregistre (panneau, URL JS extra, actions, données `hass.data`) est retiré dans `async_unload_entry`, pour qu'un rechargement de l'entrée fonctionne sans redémarrer Home Assistant. `[à valider]`
- **A17** : toute valeur numérique, date ou texte acceptée par `model.py` a une borne explicite, pour que `timedelta` et les conversions de fuseau ne puissent pas déborder. Bornes fixées : intervalle `recurrence.days` (et `recurrence_days` d'activation) de 1 à 3650 jours ; `advance_notice_days` de 0 à 365 ; années de `due_at` et `last_done_at` de 2000 à 2100 ; `title` ≤ 200 caractères ; `description` ≤ 4000 caractères ; `history` ≤ 100 entrées par tâche (S18). Le détail et le comportement en cas de dépassement sont dans S17. (Décision du 2026-12-01.)
- **A18** : un changement du contrat WebSocket, des actions ou du format stocké est documenté dans `README.md` et couvert par `scripts/verify_ha_runtime.py` ; un changement incompatible est une version majeure. (Source : README « Releases and versioning ».)
- **A19** : la version vient de `manifest.json`, est changée par `scripts/bump_version.py` avec son entrée `CHANGELOG.md` ; le tag et la release GitHub sont créés seulement par `.github/workflows/release.yml`. (Source : README « Releases and versioning ».)
- **A21** : `catalog/fr.json`, `catalog/en.json` et `catalog/ids.lock` sont livrés dans `custom_components/household_maintenance/catalog/` ; `verify.sh` échoue (code non nul) si l'un d'eux manque, et les tests de `tests/test_catalog_files.py` ne sont plus sautés. Le contenu de la branche `hm-cat-content` est fusionné avant la prochaine release. (Décision du 2026-12-01.)

## Décisions (ADR)

Le dépôt n'a pas de dossier `docs/adr/`. Les décisions ci-dessous sont reconstituées depuis le README, le CHANGELOG et l'historique Git.

| ADR | Date | Décision | Raison |
|---|---|---|---|
| D-01 | 2026-11-29 (1.0.0) | Intégration locale : aucune dépendance cloud, aucun appel réseau sortant, données dans `.storage` de HA. | README, phrase d'introduction. |
| D-02 | 2026-11-29 (1.0.0) | Une seule entrée de config (`unique_id = DOMAIN`). | `config_flow.py:14-15`. |
| D-03 | 2026-11-29 (1.0.0) | Lecture et `complete` ouverts à tout utilisateur authentifié ; les autres mutations sont réservées aux administrateurs. | README « Permissions ». |
| D-04 | 2026-11-29 (1.0.0) | `subscribe` propre au domaine, parce que HA réserve `subscribe_events` aux administrateurs. | `__init__.py:116-121`. |
| D-05 | 2026-11-29 (1.1.0) | La carte est chargée sur tous les tableaux de bord via `add_extra_js_url`, sans ressource Lovelace manuelle. | CHANGELOG 1.1.0, `__init__.py:283-287`. |
| D-06 | non publiée (après 1.1.0) | Catalogue de modèles en lecture seule, livré dans le dépôt, validé strictement ; `sources` jamais envoyées aux clients. | README « Task catalog ». |
| D-07 | non publiée (après 1.1.0) | Stockage version 3 : lien `template_id` / `template_revision_seen`, entrées d'historique `declared`. | `const.py:3-7`. |
| D-08 | 2026-12-01 | Bornes des entrées : intervalle ≤ 3650 j, préavis ≤ 365 j, années 2000–2100, titre ≤ 200, description ≤ 4000 (A17, S17). | Audit AUD-01, AUD-05 ; décision de l'utilisateur. |
| D-09 | 2026-12-01 | Tout compte HA du foyer, invités compris, voit toutes les tâches, leurs descriptions et l'historique avec `user_id` (S22). | Audit AUD-10 ; décision de l'utilisateur. |
| D-10 | 2026-12-01 | L'historique stocké est plafonné par tâche (S18). | Audit AUD-04 ; décision de l'utilisateur. |
| D-11 | 2026-12-01 | CI : toutes les actions épinglées par SHA, `permissions: contents: read` par défaut, mises à jour par Dependabot (S25, S26). | Audit AUD-03 ; décision de l'utilisateur. |
| D-12 | 2026-12-01 | Le catalogue est livré avant la prochaine release ; `verify.sh` échoue s'il manque (A21). | Audit AUD-06 ; décision de l'utilisateur. |

- **A20** : le code respecte les décisions ci-dessus ; un changement de décision passe par une nouvelle ligne de ce tableau (ou un ADR dans `docs/adr/` si le dossier est créé). `[à valider]`
