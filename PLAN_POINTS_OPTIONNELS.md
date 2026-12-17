# Plan — points `Optional` et `Nit` de la revue complète

**Créé avant toute modification.**  
**Branche :** `fix/optional-review-points` (depuis `main` / `6af6242`)  
**Date :** 2026-12-17  
**Référence :** `REVUE_COMPLETE_2026-12-17.md` (§1 à §7) et `PLAN_POINTS_SUIVANTS.md` (points requis, déjà traités).

## Objectif

Traiter les constats `Optional`/`Nit` restants qui ont un remède sûr et testable, sans changer les comportements documentés ni la politique de rétention de l’audit.

## Périmètre retenu

### Sécurité

| # | Constat | Action |
|---|---|---|
| 1 | `SEC-O1` `CORS_ORIGINS=*` avec cookies | Rejeter `*`, les entrées vides et les origines sans `http(s)://` au chargement de la configuration |
| 2 | `SEC-O2` cookie non `Secure` en conteneur | Avertissement explicite au démarrage si l’écoute est non locale sans `COOKIE_SECURE` |
| 3 | `SEC-O3` `innerHTML` non échappé (`tickets.js`) | Échapper tous les champs avec `esc()` |
| 4 | `SEC-O4` noms de sites/villes non échappés (`render.js`) | Échapper `locationName`, `label`, `city` |
| 5 | `SEC-O5` identifiant Orange brut dans l’URL | `quote(…, safe="")` + validation de format à la réception |
| 6 | `SEC-O6` `joblib.load` sur répertoire modifiable | Créer `models/` en droits restreints et refuser un répertoire accessible en écriture aux autres |
| 7 | `SEC-O7` limiteur IP non borné | Purge globale périodique et borne du nombre d’IP suivies |
| 8 | `SEC-O8` documentation API publique | Désactiver `/docs`, `/redoc`, `/openapi.json` par défaut (`DOCS_ENABLED=true` pour les activer) |
| 9 | `SEC-O10` origine trop stricte derrière proxy | Documenter `CORS_ORIGINS` avec `TRUSTED_PROXIES` (README) |
| 10 | `SEC-O11` schéma SQLite jamais migré | Ajouter les colonnes manquantes (`PRAGMA table_info` + `ALTER TABLE`) avant de marquer les migrations appliquées |

`SEC-O9` (`/api/ack` sans session) change un comportement public documenté : **laissé ouvert**, décision produit à valider.

### Architecture / performance

| # | Constat | Action |
|---|---|---|
| 11 | `ARCH-O5` comptage des échecs concurrent | Incrément atomique en une transaction (`UPDATE … SET failed_logins = failed_logins + 1` puis lecture) |
| 12 | `ARCH-O6` `get_orange()` non synchronisé | Initialisation sous verrou |
| 13 | `ARCH-O7` `simulation` dépend de l’orchestrateur | Déplacer `alerts_enabled` dans `rules.py` et les constantes de correspondance dans `constants.py` |
| 14 | `ARCH-O8` `_decide()` renvoie la ligne périmée | Retourner `{**row, **fields}` |
| 15 | `ARCH-N13` limite SSE hors verrou | Déplacer le test dans le verrou |
| 16 | `PERF-O2` `SELECT *` non borné | `LIMIT` dans `open_with_orange_id` |
| 17 | `PERF-O3` volumétrie des pages tickets | `PAGE_LIMIT` abaissé, plafond API réduit, options par `SELECT DISTINCT` |
| 18 | `PERF-O5` sérialisation des alertes dans la boucle | Déplacer le `dumps` dans `_response_body` (thread) |
| 19 | `PERF-O7` Futures SSE sans récupération d’exception | `add_done_callback` avec journalisation |
| 20 | `PERF-N1` `stat()` dans la boucle | `asyncio.to_thread(load_config)` dans les handlers async concernés |
| 21 | `PERF-O10` `run_cycle` non testé | Deux tests unitaires (cycle concurrent ignoré, collecte en échec) |
| 22 | `PERF-N2` taille du JSON non bornée | Test d’assertion de taille sur le JSON du cycle |

## Non traités (documentés)

- `PERF-O4` rétention des tables d’audit : **décision de politique**, l’audit est une trace de responsabilité volontairement conservée.
- `PERF-O1`, `PERF-O6`, `PERF-O9` : optimisations de détail ou tests d’implémentation, faible impact ; restent consignés.
- `SEC-O9` : comportement public documenté, à trancher côté produit.

## Garde-fous

- Un point = un changement vérifiable avec test quand possible.
- Aucune modification de `REVUE_CODE.md`, `REVUE_CODE_AUTODO.md`, `REVUE_CHECKPOINT.md`.
- Aucune suppression de code mort sans accord (aucune prévue ici).
- Compatibilité MySQL **et** SQLite, et suite E2E conservée.

## Progression

| # | Étape | État |
|---|---|---|
| 1 | Branche et plan avant modification. | Terminé |
| 2 | Sécurité (points 1 à 10). | Terminé |
| 3 | Architecture / performance (points 11 à 22). | Terminé |
| 4 | Vérifications : suite complète, Ruff, Bandit, SQLite, verrous, diff. | Terminé |
| 5 | Commit, push, PR, CI puis fusion. | En cours |

## Journal

- **2026-12-17 :** branche `fix/optional-review-points` créée depuis `main` (`6af6242`) ; plan rédigé avant toute modification.
- **2026-12-17 :** sécurité traitée : CORS validé (`*` refusé, fragments de commentaire `.env` ignorés), avertissement cookie non sécurisé, `esc()` dans `tickets.js`/`render.js`, identifiant Orange validé et encodé, dossier de modèles restreint, limiteur IP borné, documentation API désactivée par défaut, procédure proxy documentée, schéma SQLite ancien complété.
- **2026-12-17 :** architecture/performance traitée : comptage atomique des échecs, `get_orange()` sous verrou, `alerts_enabled` et constantes de correspondance déplacés, `_decide()` renvoie l'état à jour, limite SSE sous verrou, `LIMIT` sur l'outbox Orange, volumétrie des pages tickets réduite avec options `DISTINCT`, sérialisation des alertes hors boucle, Futures SSE consommés, lectures de configuration déportées, tests de `run_cycle` et borne du cache ajoutés.
- **2026-12-17 :** vérification réelle du mode SQLite : base antérieure complétée (30 colonnes), types `ts`, purges, interrupteurs et désactivation de `/docs` confirmés.
- **2026-12-17 :** contrôles : suite complète **186 réussis, 172 ignorés, 2 avertissements** ; Ruff, Bandit, `pip check`, cohérence des verrous et `git diff --check` verts.
