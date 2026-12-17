# Revue complète et détaillée — AUTODO (17 décembre 2026)

**Type :** revue complète du projet (code, tests, documentation, CI, dépendances)  
**Branche :** `review/complete-2026-12-17` (depuis `main` / `fe9040a`)  
**Méthode :** canevas `REVUE_CHECKPOINT.md` — 5 axes plus dimensions spécifiques AUTODO  
**Plan de suivi :** `PLAN_REVUE_COMPLETE.md` (rédigé avant modification)  
**Nature du document :** nouveaux constats uniquement ; `REVUE_CODE.md`, `REVUE_CODE_AUTODO.md` et `REVUE_CHECKPOINT.md` ne sont pas modifiés.

## Périmètre et contexte

- Code : `main.py`, `core/`, `routers/`, `demo/`, `templates/`, `static/`.
- Tests : `tests/`, `tests/e2e/` ; CI : `.github/workflows/ci.yml`.
- Documentation : `README.md`, `demo/README.md`, `ROADMAP.md`, `CHANTIER_UI.md`, `CHANTIER_UI_REPRISE.md`, `PLAN_*.md`, `REVUE_CODE_AUTODO.md`.
- Déploiement : `Dockerfile`, `autodo.service`, `pyproject.toml`, `requirements*.txt` et verrous.
- État de départ : PR #5 fusionnée (`fe9040a`), dépendances verrouillées, protection de `main` active.

## Méthode appliquée

1. Comprendre le contexte et l'état réel avant tout constat.
2. Lire les tests en premier (couverture, comportement, cas limites).
3. Passer les cinq axes fichier par fichier.
4. Classer chaque constat : **Critical**, requis (sans préfixe), **Optional**/**Consider**, **Nit**, **FYI**.
5. Vérifier la vérification : tests, build, preuves mesurées vs hypothétiques.
6. Lister le code mort sans le supprimer ; demander avant suppression.

Légende des marqueurs : **déjà connu** = constat déjà consigné dans `REVUE_CODE.md` ou `REVUE_CODE_AUTODO.md` ; **nouveau** = constat identifié lors de cette passe.

## Synthèse

Quatre revues parallèles ont couvert ~4 300 lignes de code applicatif, 342 tests, la documentation, la CI et le déploiement. **Aucun nouveau défaut critique de logique applicative** n’apparaît sur le chemin MySQL : les blocants historiques (C-01…C-12, M-01…M-14) sont effectivement corrigés et couverts par des tests nommés.

Les constats qui comptent sont ailleurs :

1. **Sécurité (Critical)** — `orjson 3.13.0` est affecté par cinq CVE non corrigées, publiées le 10/12/2026, soit après le dernier `pip-audit` ; le chemin de sérialisation est réellement exposé aux textes saisis dans les tickets et l’audit. Un secret OAuth résiduel subsiste aussi dans `app_unified.log` (73 occurrences) : rotation à faire.
2. **Déploiement (Critical corrigé dans ce lot)** — le `Dockerfile` copiait l’intégralité du contexte, secrets et données locales inclus ; un `.dockerignore` a été ajouté.
3. **Exactitude (requis)** — le mode SQLite officiellement documenté est cassé sur plusieurs endpoints (types `ts`, `DELETE … LIMIT`), et une configuration illisible laisse l’application « healthy » sans aucune base surveillée (résidu déjà connu).
4. **Résilience (requis)** — démarrage possible sans compte, watchdog muet si SMTP échoue, arrêt non borné, interrupteurs d’alertes qui gèlent les tickets ouverts.
5. **Couverture (requis)** — huit tests ML sont ignorés en CI faute d’installation de `requirements-ml.lock.txt` ; `eslint` n’est jamais lancé, malgré le garde-fou « noms non définis » documenté.
6. **Documentation (requis, corrigé)** — commande de démo avec l’ancien pilote, procédure systemd absente, trois documents décrivant un état dépassé (`CHANTIER_UI_REPRISE.md`, `ROADMAP.md` §0, `PLAN_MISE_A_JOUR_DEPENDANCES_NETTOYAGE.md`).

Après validation explicite, la migration `orjson` → `meteorjson` et le nettoyage du code mort ont été appliqués en fin de lot ; les vérifications correspondantes sont consignées en section 11. Le secret OAuth résiduel (`SEC-C2`) reste une action externe (rotation par l’opérateur). Deux éléments initialement classés « code mort » (`KINDS`, trame `hello`) se sont révélés utilisés par les tests : ils ont été conservés.

## 1. Exactitude (correctness)

### Requis

**ARCH-R1 — Frontière de type implicite `metrics_5min.ts` : `str` sous SQLite, `datetime` sous MySQL.**  
*Preuve :* `core/db.py:374-376` déclare `ts TEXT` en SQLite, `:292-295` `ts DATETIME` en MySQL ; les lectures passent par `text()` sans processeur de type. Vérifié en mémoire avec SQLAlchemy 3.49.1 : `SELECT ts` renvoie `str` sous SQLite, `datetime` sous MySQL. Effets en mode `DB_BACKEND=sqlite` (pourtant documenté : `demo/README.md:48-68`, `.env.example:24`) :

| Endpoint / fonction | Localisation | Effet |
|---|---|---|
| `GET /api/sparklines` | `history.py:257` via `routers/dashboard.py:170` | **500** (`str.replace(tzinfo=…)`) |
| `GET /api/admin/analysis/forecast` | `history.py:201` via `routers/admin.py:381-394` | **500** (`latest - timedelta(...)`) |
| `POST /api/admin/detectors/{key}/train` | `anomaly_ml.py:119` via `routers/admin.py:359` | **500** au lieu de 422 (`str` vs `datetime`) |
| `GET /api/admin/detectors/report` | `shadow.py:214` via `routers/admin.py:373` | **500** |
| `POST /api/admin/simulation` | `simulation.py:48,56` via `routers/admin.py:421` | **résultat silencieusement faux** (0 alerte, tous `None`) |
| Mode ombre D1/D4 | `shadow.py:131`, `history.py:182` | aucun verdict, exceptions avalées (`shadow.py:186-187`) |

Les tests unitaires passent sur MariaDB (`tests/conftest.py:27-47`) : **la CI ne voit pas ce défaut**.  
*Remède :* rendre la frontière explicite — table SQLAlchemy typée `DateTime` pour `metrics_5min.ts`, ou helper unique `history._parse_ts()` appliqué à toutes les lectures (`load_series`, `values_at`, `traffic_grid`, `_build_sparklines`, `stats`) ; ajouter une suite paramétrée sur les deux backends.  
*État :* nouveau.

**ARCH-R2 — `history.purge()` utilise `DELETE … LIMIT`, refusé par SQLite.**  
*Preuve :* `core/history.py:234` exécute `DELETE FROM metrics_5min WHERE ts < :limit LIMIT {batch}` pour les deux backends ; erreur `near "LIMIT": syntax error` sous SQLite 3.49.1 (reproduit). Le contraste est net avec `core/analytics.py:153-158`, qui contient déjà le correctif `rowid IN (SELECT rowid … LIMIT …)` avec un commentaire explicite. Le job `_safe(history.purge, "purge_history")` (`core/monitoring.py:293`) échoue donc chaque nuit en démo ; la rétention `HISTORY_RETENTION_DAYS` n’est jamais appliquée. Le test `tests/test_history_shadow.py:86-88` passe uniquement sur MariaDB.  
*Remède :* mutualiser la purge par lots dans `core/db.py` (`delete_older_than(table, column, cutoff, batch)` avec les deux dialectes) et l’utiliser depuis `analytics.purge` et `history.purge`.  
*État :* nouveau.

**ARCH-R3 — Configuration illisible → application « healthy » sans aucune base surveillée.**  
*Preuve :* `main.py:33-35` appelle `constants.reload_database_configurations()` sans contrôler son retour ; la fonction retourne `False` en cas d’erreur (`core/constants.py:156-158`) et laisse `DB_CONFIGS = {}`. `ensure_schema()` ne vérifie que la base locale. Le cycle réussit avec 0 base (`monitoring.py:135`), incrémente `cycles_ok` (`:154`) et `/health` répond `healthy` (`routers/dashboard.py:202-210`).  
*Remède :* exiger dans `lifespan` un `DB_CONFIGS` non vide, sinon `raise` comme pour `ensure_schema()`.  
*État :* déjà connu (`REVUE_CODE.md` R16 / `REVUE_CODE_AUTODO.md` §6), résidu non corrigé sous forme refactorisée.

**ARCH-R4 — Les interrupteurs d’alertes coupent tout le cycle d’une base, pas seulement la création.**  
*Preuve :* `core/monitoring.py:198-203` fait `if not alerts_enabled(db_key, cfg): continue` avant `plan_actions`, `apply_actions` **et** `apply_db_down`. Un ticket déjà ouvert lorsque le superviseur désactive `alerts_enable_international`/`alerts_enable_gi` n’est plus jamais mis à jour ni fermé (valeurs figées, `closure_pending_timestamp` jamais réévalué, `db_down` jamais levé). Or `core/config.py:166` et `REVUE_CODE_AUTODO.md:108` (M-04) décrivent l’interrupteur comme suspendant la **création** de tickets.  
*Remède :* ne filtrer que les actions de création dans `tickets.apply_actions`, conserver `update_*`/`try_close` et `apply_db_down` ; ou, si l’intention est de suspendre la base, renommer les clés en `monitor_*` et fermer explicitement les tickets ouverts.  
*État :* nouveau.

### Optional

- **ARCH-O5 — Comptage des échecs de connexion sujet à perte de mise à jour concurrente.** `core/accounts.py:205-223,226-235` : lecture de `failed_logins` hors transaction puis écriture `lu + 1` dans une transaction séparée ; deux échecs concurrents écrivent la même valeur, 6+ échecs peuvent être nécessaires au lieu de 5. Remède : `SELECT … FOR UPDATE` (motif déjà dans `update_user:161-164`) ou `UPDATE … failed_logins = failed_logins + 1 … RETURNING`, dans une seule transaction.
- **ARCH-O6 — `get_orange()` singleton paresseux non synchronisé.** `core/monitoring.py:30-37`, appelé depuis `run_cycle:179`, `job_orange_sync:257`, `job_orange_reconcile:263`, `status():303` et `routers/tickets.py:86,149`. Le premier cycle peut concurrencer la première requête HTTP et créer deux `OrangeClient` avec jetons et limiteurs distincts. Remède : construire le client dans `lifespan`, le stocker sur `app.state` et l’exposer par `Depends` (cohérent avec le remède A4 de `REVUE_CODE_AUTODO.md:524-526`).
- **ARCH-O8 — `_decide()` renvoie la ligne avant mise à jour.** `core/tickets.py:542-560` : `approve`, `reject`, `delete` retournent `_row_to_ticket(row)` lu avant l’`UPDATE` ; `approve()` annonce `pending`/`held` alors que la base contient `approved`/`pending`. Les routers ne lisent que `ticket["database_name"]`, donc l’effet n’est pas encore visible via HTTP, mais le contrat est trompeur. Remède : `{**row, **fields}`.

### FYI — partiellement corrigé

**ARCH-F14 — M-06 partiellement soldé.** `core/metrics.py:314-323,325,73,257` : la latence est toujours une moyenne simple par base (pas pondérée par `synack`), renvoie des chaînes (`f"{v:.2f}"`) et garde des conventions de `taux` opposées selon le site. Les compteurs bruts sont corrigés. Ne pas considérer M-06 comme totalement réglé (`REVUE_CODE_AUTODO.md:578-583`).

## 2. Lisibilité et simplicité

- **ARCH-N9 — Alias mort `templates = app.state.templates`** (`main.py:100`) : aucun usage de `templates.` dans `main.py`, aucun `from main import templates` dans `core/`/`routers/` ; vestige du correctif C-06. Remède : supprimer l’alias et remonter les quatre imports différés de routers (`:103-106`) en tête de fichier. **Code mort identifié, non supprimé** (accord requis).
- **ARCH-N12 — Trame SSE `event: hello` jamais consommée** (`routers/dashboard.py:138`) : `static/js/live.js:95-96` n’écoute que `onmessage` (les événements nommés ne l’atteignent pas), aucun `addEventListener('hello')` dans `static/`. Remède : supprimer le `yield` ou émettre `format_sse({"type": "hello"})` avec un `case 'hello'` côté client.

## 3. Architecture

- **ARCH-O7 — Inversion de couche dans `simulation`.** `core/simulation.py:22-24` importe `alerts_enabled` de `monitoring` (l’orchestrateur) et les constantes de correspondance de `shadow`, alors que `monitoring` importe `collector`, `notify`, `orange`, `shadow`, `history`. Module d’analyse « pure » dépendant de tout le système. Remède : déplacer `alerts_enabled` dans `rules.py` (pur) et `MATCH_BEFORE/AFTER` dans `constants.py` ou `core/matching.py`.
- **ARCH-N10 — Double source de vérité pour le cycle.** `core/constants.py:171,183-184` : `DASHBOARD_CACHE` est écrit à chaque cycle mais lu seulement par les tests ; le endpoint ne lit que `DASHBOARD_JSON`/`DASHBOARD_VERSION` (`routers/dashboard.py:81-82`). Remède : encapsuler dans un `SnapshotCache` (remède A4 déjà nommé) ou supprimer le dict. **Code mort potentiel, non supprimé.**
- **ARCH-N11 — Catalogue `ticket_log.KINDS` inutilisé** (`core/ticket_log.py:16-18`) : zéro site d’appel ; les types sont des littéraux dispersés. Remède : en faire la liste blanche validée par `make_event()` ou supprimer **après accord**.
- **ARCH-N13 — Limite d’abonnés SSE vérifiée hors verrou** (`routers/dashboard.py:129-133`) : `if len(...) >= max` puis `async with lock: add` — deux requêtes concurrentes peuvent dépasser la borne d’une unité. Remède : déplacer le test à l’intérieur du `async with`.
- **FYI — frontières saines :** aucune dépendance circulaire `core/` ↔ `routers/`, `core/__init__.py` vide de tout import lourd ; plus gros fichiers : `core/tickets.py` 539 lignes, `metrics.py` 398, `db.py` 383, `routers/admin.py` 335 — tous sous le seuil d’inspection de ~1000 lignes ; transactions d’écriture centralisées (`db.local_tx()`), SQL paramétré partout dans le périmètre.

## 4. Sécurité

### Critical

**SEC-C1 — `orjson 3.13.0` : cinq CVE non corrigées en amont, avec un chemin d’exploitation réel.**  
*Preuve :* `requirements.lock.txt:38` et `requirements.txt:12` fixent `orjson==3.13.0` ; la borne `<=3.13.0` interdit toute montée correctrice. Trail of Bits et OpenAI ont publié le **2026-12-10** cinq CVE (`CVE-2026-111182`, `-111186`, `-111189`, `-120505`, `-120506`) affectant toutes les versions depuis 3.10.6, **sans correctif amont** ([source primaire](https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/), confirmée par CERT/OpenAI et plusieurs analyses indépendantes). Le code n’utilise que `orjson.dumps` (`core/constants.py:180`, `routers/dashboard.py:25,87,122,138`, `routers/tickets.py:21`, `routers/admin.py:27`) — aucun `orjson.loads` : la CVE de désérialisation n’est pas atteignable, **mais celles de sérialisation le sont** : `dashboard.py:87` sérialise `alerts[].message` issu de `tickets.py:189` (`a["reason"]`, saisie superviseur via `routers/tickets.py:60-61`) et `audit_log.details`. Impact : exécution de code arbitraire / corruption mémoire côté API sur données entrantes.  
*Remède appliqué :* migration vers le fork correctif `meteorjson` (API compatible orjson 3.13, maintenance jusqu’au 31/05/2027) : imports remplacés dans `core/constants.py`, `routers/dashboard.py`, `routers/tickets.py`, `routers/admin.py` ; borne remplacée par `meteorjson>=3.12,<4` dans `requirements.txt` ; trois verrous régénérés ; `orjson` désinstallé du `.venv`. `pip-audit` et la suite de tests rejoués (section 11). Une migration vers `json` stdlib ou `jiter` reste recommandée à plus long terme, `meteorjson` n’étant maintenu que jusqu’au 31/05/2027.  
*État :* nouveau — le `pip-audit` du 2026-11-18 était propre à cette date, l’avis est postérieur.

**SEC-C2 — Secret OAuth résiduel en clair sur disque (`app_unified.log`).**  
*Preuve :* **73 occurrences** de `Client Secret` et 3 de `Basic Auth` dans `app_unified.log` (499 Ko), vérifié par comptage. Le plan de nettoyage décidait explicitement de conserver ce fichier ; il est gitignoré mais reste dans l’arbre de travail et entrerait dans tout archivage ou copie du répertoire. Le code actuel ne journalise plus ces valeurs (`core/orange.py`), mais le résidu demeure.  
*Remède :* **faire pivoter le `client_secret` Orange**, rédiger ou purger les lignes concernées, exclure `*.log` des artefacts de déploiement (le nouveau `.dockerignore` le fait déjà). Fichier non modifié : préservation demandée.  
*État :* déjà connu (`REVUE_CODE.md` C6/C12, `REVUE_CODE_AUTODO.md` C-08) mais non résolu sur disque.

### Requis

- **SEC-R1 — Démarrage « healthy » sans aucun compte.** `main.py:36` ignore le retour de `accounts.ensure_initial_admin()` (`core/accounts.py:241-259`) : si `ADMIN_USERNAME`/`ADMIN_PASSWORD` sont absents ou le mot de passe trop faible, la table `users` reste vide, tous les endpoints authentifiés répondent 401, aucun endpoint public ne crée le premier compte, mais `/health` répond 200 et l’ordonnanceur tourne. Le `.env` local non suivi contient encore l’ancien modèle sans variables `ADMIN_*`. Remède : rendre fatal dans `lifespan` si aucun compte n’existe, ou commande CLI `create-admin` ; test de démarrage sans `ADMIN_*`.
- **SEC-R2 — Supervision de zéro base avec `/health` vert.** Doublon de **ARCH-R3** : voir section 1.
- **SEC-R3 — Watchdog : l’unique notification peut être perdue.** `core/monitoring.py:266-274` pose `state.watchdog_notified = True` **avant** `notify.notify_internal(...)`, lequel avale les exceptions (`core/notify.py:197-198`). Si SMTP est indisponible pendant l’incident, aucun nouvel e-mail ne partira tant qu’un cycle n’aura pas réussi (`:156` réinitialise le drapeau). Remède : poser le drapeau après accusé SMTP ou conserver un compteur avec backoff ; test « SMTP échec puis rétabli ».
- **SEC-R4 — Arrêt non borné vs délai de grâce de 15 s.** `main.py:56` fait `scheduler.shutdown(wait=True)` sans limite alors qu’uvicorn applique `timeout_graceful_shutdown=15` (`:117`). Un job Orange ou un cycle de collecte peut dépasser 15 s : `systemctl stop` tue le processus en pleine écriture (ROLLBACK automatique, pas de corruption, mais cycle perdu). Remède : `shutdown(wait=True, timeout=…)` borné, `finally` garanti pour `notify.shutdown()`/`db.dispose_all()`, aligner `TimeoutStopSec` du service.

### Optional

- **SEC-O1 — `CORS_ORIGINS=*` réintroduit la réflexion d’origine avec cookies.** `main.py:65-68` applique `allow_origins=['*']` + `allow_credentials=True` sans validation ; `core/config.py:67` accepte toute chaîne. Remède : rejeter `*`, les chaînes vides et les origines non `http(s)://` dans la configuration, avec test dédié.
- **SEC-O2 — Cookie non `Secure` par défaut dans l’image conteneur.** `core/auth.py:206-208` (`secure=settings.cookie_secure`, défaut `False`) et `Dockerfile:2` (`APP_HOST=0.0.0.0` sans `COOKIE_SECURE`). Remède : conditionner l’exposition à `COOKIE_SECURE=true` ou documenter « proxy TLS obligatoire » dans le Dockerfile.
- **SEC-O3 — `innerHTML` avec filtres non échappés.** `static/tickets.js:194-205` insère `filters.id` etc. sans `esc()` alors que `common.js:5` le définit. La CSP bloque l’exécution de scripts, mais l’injection de balisage reste possible (auto-injection). `tests/test_frontend_static.py:15-16,88-92` exclut `tickets.js`, `alerts.js` et `render.js` du contrôle. Remède : `esc()` sur tous les champs, étendre le contrôle.
- **SEC-O4 — Noms de sites/villes non échappés dans `render.js`** (`:86-88,130,170,203,368-369`), issus de `db_config.json` via `FRONTEND_METADATA`. Données actuellement de confiance, mais défense en profondeur incohérente (`data-db` utilise bien `esc()`). Remède : appliquer `esc()` et mutualiser un helper de cellule.
- **SEC-O5 — Identifiant Orange interpolé brut dans l’URL** (`core/orange.py:172-173,180-184,192-194`) : une valeur externe contenant `../`, `?` ou `#` peut faire normaliser l’URL par `requests` avec le jeton Bearer joint. Remède : `quote(orange_id, safe="")` et validation `^[A-Za-z0-9_-]{1,128}$` à la réception (`:160`).
- **SEC-O6 — `joblib.load` sur répertoire modifiable.** `core/anomaly_ml.py:60-65,72-85` charge un pickle depuis `DATA_DIR/models` (`core/config.py:126`, `autodo.service:22` l’autorise en écriture). Le nom est validé, pas le contenu : élévation de privilèges locale si un acteur peut écrire dans `models/`. Remède : lecture seule hors entraînement, signature/empreinte des bundles, ou stockage hors `DATA_DIR`.
- **SEC-O7 — Limiteur IP non borné en mémoire.** `core/auth.py:173-197` : `_prune()` ne nettoie que l’IP courante ; `_fails` croît avec chaque adresse vue, et `X-Forwarded-For` peut créer des clés arbitraires. Remède : purge globale périodique ou `OrderedDict` borné.
- **SEC-O8 — Documentation API publique.** `main.py:62` sans `docs_url=None`/`redoc_url=None`/`openapi_url=None` : `/docs`, `/redoc`, `/openapi.json` accessibles sans session. Remède : désactiver en production via variable d’environnement.
- **SEC-O9 — `POST /api/ack` sans session** (`routers/dashboard.py:177-184`) : tout visiteur peut acquitter une alerte pour tous les opérateurs (décision documentée `README.md:156`). Remède : exiger le rôle `supervision` ou limiter l’accusé au navigateur courant.
- **SEC-O10 — Contrôle d’origine trop strict derrière proxy.** `core/auth.py:254-259` compare `urlparse(origin).netloc` à `Host` : un proxy qui réécrit `Host` refuse les POST légitimes. Remède : documenter `CORS_ORIGINS=https://host.public` ou accepter `Forwarded-Host` depuis un proxy déclaré.
- **SEC-O11 — Schéma SQLite intermédiaire jamais migré.** `core/db.py:405-417` crée les tables « finales » en `IF NOT EXISTS` puis marque **toutes** les migrations appliquées : une base antérieure reste incomplète. Remède : détecter les colonnes manquantes via `PRAGMA table_info` et appliquer les `ALTER TABLE` équivalents, ou refuser un `schema_version` obsolète.

### Nit

- **SEC-N1 — Handler de fichier en DEBUG** (`core/logger.py:19-25`) : tracebacks complets dans un fichier tournant, rotation rapide. Remède : niveau `INFO` en production via `LOG_FILE_LEVEL`. Déjà connu (`REVUE_CODE.md` P11).
- **SEC-N2 — `core/orange_token.json` résiduel** (jeton expiré depuis le 09/01/2026), plus écrit par le code actuel. **Code mort identifié, non supprimé** (accord requis).

### Points forts vérifiés (à conserver sous test de non-régression)

SQL paramétré partout, garde-fou « lecture seule » DIAGNET effectif (`core/db.py:80-94`), scrypt avec sel, hachage factice et message d’erreur unique, limiteur IP, jeton SHA-256 en mémoire, cookie HttpOnly + SameSite, rôles fail-closed, CSRF par Origin, CSP stricte sans `unsafe-inline` pour `script-src`, `esc()` dans `alerts.js`/`ticket-actions.js`, échappement des e-mails et neutralisation de l’injection de formules CSV, `ConfigParams` borné, corps Pydantic avec `max_length`, aucun `verify=False`/`eval`/`pickle` applicatif hors joblib, `.env.example` sans secret réel, service systemd durci. Ordonnanceur : 8 jobs `max_instances=1`, reprise immédiate au démarrage, `run_cycle` non bloquant avec isolation par base, backoff Orange stocké en base, bail de 5 min, limiteur/disjoncteur. Mono-worker documenté et respecté par les trois modes de lancement (mais pas imposé automatiquement).

## 5. Performance

### Requis

**PERF-R1 — Écritures d’audit synchrones dans quatre handlers async (gel possible de la boucle).**  
*Preuve :* `core/governance.py:36-44` (`audit()` ouvre `local_tx()` → `BEGIN` + `INSERT` + `COMMIT`) est appelé directement dans `routers/tickets.py:89` (`approve_ticket`), `:103` (`_remove_ticket` pour reject/delete), `:123` (`comment_ticket`) et `:131` (`feedback_ticket`) — tous `async def`. Dans ces mêmes fonctions, les mutations métier passent par `asyncio.to_thread` (`:86`, `:98-102`, `:90`) : **seule l’écriture d’audit reste sur la boucle**. Or `core/db.py:72-76` configure `read_timeout=30`, `write_timeout=30` : une base locale dégradée bloque toutes les requêtes et tous les flux SSE jusqu’à 30 s.  
*Remède :* `await asyncio.to_thread(governance.audit, ...)` aux quatre sites, ou intégrer l’audit dans la même transaction déportée ; ajouter un test de non-régression sous charge.  
*État :* motif partiellement connu (`REVUE_CODE.md` P7, décision dans `REVUE_CODE_AUTODO.md` §A) mais ces quatre sites restent ouverts.

### Optional

- **PERF-O1 — N+1 en écriture sur l’outbox Orange.** `core/tickets.py:475-490` : 1 `SELECT` puis une transaction par ligne pour poser le bail ; `core/orange.py:243,262` appelle deux fois toutes les 60 s avec `orange_batch_size=10` (`core/config.py:109`) → jusqu’à 22 allers-retours et 20 transactions/minute. Remède : un `UPDATE ... WHERE id IN :ids` avec `executemany` en une transaction ; le test `test_claim_lease_prevents_double_processing` (`tests/test_db_integration.py:185`) reste valable.
- **PERF-O2 — `SELECT *` non borné puis troncature en Python.** `core/tickets.py:500-504` (`open_with_orange_id`) charge tous les tickets `open`/`synced` avec ID Orange, `core/orange.py:321` ne garde que `[:50]`. Remède : `LIMIT :n` dans le SQL. Déjà partiellement noté (`REVUE_CODE.md` P5).
- **PERF-O3 — Volumétrie non bornée des pages tickets.** `routers/tickets.py:16` : `PAGE_LIMIT = 1000` pour la page HTML (descriptions jusqu’à 2500 caractères, `core/orange.py:37`) → ~1–2,5 Mo de HTML ; `:43` autorise `limit=5000` en API → ~10 Mo de JSON. Les options `sites`/`databases` (`:28-29`) ne sont dérivées que des 1000 premières lignes. Remède : descendre `PAGE_LIMIT` à 100–200, options via `SELECT DISTINCT`, plafond API réduit, projection des colonnes nécessaires. Déjà partiellement noté (`REVUE_CODE.md` P5 / `REVUE_CODE_AUTODO.md` Mo-04).
- **PERF-O4 — Rétention absente sur six tables.** Aucune purge pour `audit_log`, `ticket_events`, `config_versions` (LONGTEXT), `detector_verdicts`, `logs_archived`, `notification_state` ; seules `daily_users` et `metrics_5min` sont purgées (`core/monitoring.py:290,293`). Remède : étendre le job nocturne par lots bornés et tester chaque table. Déjà partiellement noté (`REVUE_CODE.md` P11 / `REVUE_CODE_AUTODO.md` Mo-04).
- **PERF-O5 — Sérialisation des alertes dans la boucle.** `routers/dashboard.py:87` fait `orjson.dumps` dans le handler async pour jusqu’à 500 alertes ; le cache `_BODY_CACHE` (`:99-117`) plafonne à 32 variantes ≈ 4,2 Mo. Remède : déporter le `dumps` dans `_response_body` (déjà en thread) ou le mettre en cache avec l’ETag ; tester la borne du cache.
- **PERF-O6 — `with ThreadPoolExecutor` annule le bénéfice du timeout de collecte.** `core/collector.py:170-179` : `fut.result(timeout=70)` mais `shutdown(wait=True)` attend la fin réelle ; avec `pool_timeout=60` et `read_timeout=30` (`core/db.py:107,110`), pire cas ~90 s/base → ~4,5 min pour 19 bases/8 workers, contre un cycle de 5 min. Remède : aligner `pool_timeout` sur `read_timeout`, pool explicite avec `shutdown(wait=False)`. Déjà partiellement noté (`REVUE_CODE.md` P2).
- **PERF-O7 — Futures SSE sans récupération d’exception.** `core/monitoring.py:322-330` : `asyncio.run_coroutine_threadsafe(sse_publish(...), loop)` dont le `Future` est ignoré ; pas de `add_done_callback`, pas de backpressure (200 abonnés max). Remède : `future.add_done_callback(...)` avec journalisation ; le test nominal `tests/test_realtime.py:128-153` ne couvre pas l’échec.
- **PERF-O8 — Tests E2E invisibles par défaut.** `pyproject.toml:30` ignore `tests/e2e/` ; les 73 tests E2E ne tournent que via la CI. Le test `E2E_SLOW` (`tests/e2e/test_e2e_playwright.py:313`, publication `data_version` d’un vrai cycle) n’est jamais lancé en CI. Détail dans la section 6.
- **PERF-O9 — Tests couplés à l’implémentation.** Voir section 6.
- **PERF-O10 — `run_cycle` non testé en unitaire.** Voir section 6.

### Nit

- **PERF-N1 — E/S système dans la boucle.** `routers/dashboard.py:158` (`get_config`, async) appelle `load_config()` → `stat()` (`core/config.py:250-256`) ; idem `routers/tickets.py:101`. Coût faible mais déportable via `asyncio.to_thread`.
- **PERF-N2 — Chiffre de volumétrie non vérifié.** `main.py:74` annonce « 113 Ko brut / 19 Ko gzip » sans test bornant la taille ni le nombre d’entrées du cache (32). Ajouter une assertion de taille sur `constants.DASHBOARD_JSON`.

### Points positifs vérifiés (déjà connus comme corrigés)

Cycle unique `max_instances=1` et isolation par base (`core/monitoring.py:282-296,184-224`), collecte parallèle bornée à 8 workers (`core/collector.py:167-171`), SQL paramétré et colonnes issues de listes blanches, JSON sérialisé une fois par cycle + ETag/304 + gzip en cache, abonnés SSE bornés à 200 avec files de 6, purges par lots de `daily_users` et `metrics_5min`. Le deadlock historique du cache (`REVUE_CODE.md` C9) est bien éliminé : `threading.RLock` (`core/constants.py:172`) et réponse 503 au lieu d’un calcul dans la requête (`routers/dashboard.py:83-84`).

## 6. Tests et vérification

### Requis

**PERF-R2 — Aucun test ML exécuté en CI (8 tests silencieusement ignorés).**  
*Preuve :* `.github/workflows/ci.yml:25` n’installe que `requirements-dev.lock.txt` ; `scikit-learn` n’est dans aucun verrou installé par la CI. `tests/test_detectors_ml_api.py:15` définit `needs_ml = pytest.mark.skipif(not anomaly_ml.ml_available(), ...)` et **huit tests** portent ce marqueur (`:37, :50, :59, :82, :107, :117, :125, :138`). Entraînement Isolation Forest, modèle qualité, mode ombre et garde-fou « 501 sans scikit-learn » (`:72`) sont donc verts-par-absence en CI, alors que `REVUE_CODE_AUTODO.md` §C annonce 98/98 avec scikit-learn installé localement.  
*Remède :* ajouter `pip install -r requirements-ml.lock.txt` en étape dédiée ou job matriciel `ml`, et contrôler le nombre de skips attendus.  
*État :* nouveau (les revues existantes notent le caractère optionnel de D4/D7, pas l’absence de couverture CI).

### Optional

- **PERF-O8 (suite) — Découvrabilité des E2E.** `pyproject.toml:30` (`--ignore=tests/e2e`) signifie qu’un `pytest` local n’exécute aucun des 73 tests E2E ; les README (`README.md:215`, `demo/README.md:75`) donnent la commande, mais le marqueur `e2e` est déjà déclaré (`pyproject.toml:31`). Remède : documenter explicitement le contraste local/CI ou retirer l’ignore au profit du marqueur.
- **PERF-O9 — Tests qui verrouillent l’implémentation.** `tests/test_rules.py:137-140` (tuples internes de `plan_actions`), `tests/test_metrics_golden.py:60` (dict privé `_fill_recaps_for_interval`), `tests/test_realtime.py:100-107` (monkeypatch de `orjson.dumps` pour compter les appels), `tests/test_frontend_static.py:80-121` (regex sur l’ordre des scripts, `innerHTML`, noms globaux). Ce sont des garde-fous de structure utiles, mais ils ne prouvent pas le comportement observable. Remède : les compléter par des assertions d’état (DB, JSON HTTP, DOM), comme le font déjà `tests/test_db_integration.py:103-127` et `tests/e2e/test_e2e_playwright.py:66-105`.
- **PERF-O10 — `run_cycle` jamais testé en unitaire.** `core/monitoring.py:119-167` contient le verrou non bloquant (`:121`), la collecte (`:135`), la publication du dashboard (`:146-147`), les compteurs (`:154-162`) et le `finally: release()` (`:166`). Les helpers nommés `run_cycle` dans `tests/test_ticket_workflow.py:64-69`, `tests/test_governance.py:122-127` et `tests/test_history_shadow.py:80-83` appellent en fait `monitoring._process_monitoring`. Remède : deux tests avec collecte simulée (cycle déjà en cours → `skipped`, verrou conservé ; collecte en échec → `cycles_failed=1`, verrou libéré).

### FYI — couverture numérique

**Nouveau :** 269 fonctions `def test_` hors E2E et 73 en E2E (342 au total), contre « 91 pytest + 24 Playwright » dans `REVUE_CODE_AUTODO.md` §Mo-11 — progression nette. Les régressions historiques C-01, C-02, M-03, M-06, M-10 et C-07 ont chacun un test nommé. Les skips de `tests/test_db_integration.py` (MariaDB absente localement) et des tests conditionnels Chrome/historique vide sont documentés et acceptables.

## 7. Documentation et CI

### Critical

**DOC-C1 — Le Dockerfile embarque secrets et données locales du contexte de build.**  
*Preuve :* `Dockerfile:7` fait `COPY --chown=autodo . .` et aucun `.dockerignore` n’existe. L’image finale inclut donc `.env`, `db_config.json`, `email_recipients.txt`, `app_unified.log` (499 Ko), `data/tickets_db.sqlite`, l’intégralité de `.venv/`, `.git/` et les revues non suivies. `README.md:55` présente pourtant ce Dockerfile comme mode de déploiement sans mise en garde. Le `.gitignore` ne protège pas un build Docker.  
*Remède appliqué dans ce lot :* ajout d’un `.dockerignore` excluant ces éléments, et ajout d’une note de sécurité dans la section déploiement du README.  
*État :* nouveau (`REVUE_CODE_AUTODO.md:687` valide le « Dockerfile non-root » sans évoquer le contexte de build).

### Requis

- **DOC-R1 — Commande d’installation de la démo obsolète** (`demo/README.md:27`) : `pip install fastapi uvicorn aiosmtpd mysql-connector-python` alors que le code utilise PyMySQL + SQLAlchemy (`demo/seed_demo_data.py:41,89`, `tests/e2e/conftest.py:16`). Correction : `pip install -r requirements.lock.txt aiosmtpd` (ou `requirements-dev.lock.txt`).
- **DOC-R2 — `autodo.service` renvoie à un README sans procédure systemd** (`autodo.service:1`, `README.md:55`) : aucun chemin `/opt/autodo`, utilisateur `autodo`, `EnvironmentFile`, `DATA_DIR=/var/lib/autodo` ni dépendance `mariadb.service` n’est documenté. Correction : section « Déploiement systemd » dans le README.
- **DOC-R3 — `CHANTIER_UI_REPRISE.md` décrit comme à faire un travail terminé** (`:14-21`, `:86-92`) : U3–U5 et U7 marqués en attente, « E2E pas à jour », alors que `CHANTIER_UI.md:155-157` et `REVUE_CODE_AUTODO.md:902` les donnent réalisés et verts. Correction : bandeau « document historique, état au 06/11/2026 ; état final dans `CHANTIER_UI.md` ».
- **DOC-R4 — `ROADMAP.md:31` affirme à tort que les contrastes AA ne sont pas mesurés** : `CHANTIER_UI.md:106` et `REVUE_CODE_AUTODO.md:902` relèvent 0 échec sur 9 vues, et `tests/test_frontend_static.py:190-207` teste les jetons. Seule la navigation clavier des tableaux reste ouverte. Correction appliquée.
- **DOC-R5 — `PLAN_MISE_A_JOUR_DEPENDANCES_NETTOYAGE.md` encore en état « en cours »** (`:3-4,72,74,91,94`) alors que le travail est fusionné (`e4deb5e`, PR #5, `fe9040a`), la branche supprimée et la CI verte. Correction appliquée : état final, cases cochées, résultat CI reporté.

### Optional

- **DOC-O1 — `requires-python = ">=3.12"` (`pyproject.toml:4`)** plus large que la doc et les verrous (`README.md:45`, `Dockerfile:1`, `ci.yml:23`, en-têtes des locks). Soit borner à `<3.13`, soit documenter « seuls les verrous 3.12 sont validés ».
- **DOC-O2 — Commande Bandit du README désalignée de la CI** : `README.md:213` omet `--skip B608` présent dans `ci.yml:29` ; les exceptions `S608` de `pyproject.toml:20-25` sont propres à Ruff. Correction appliquée.
- **DOC-O3 — Chemin ML non exercé en CI** : doublon de **PERF-R2** ; la CI audite `requirements-ml.lock.txt` mais ne l’installe pas. Voir la section 6 pour le remède.
- **DOC-O4 — `demo/ui_audit.py` annoncé reproductible (`README.md:34`, `CHANTIER_UI.md:97,129`) mais jamais lancé en CI** : les critères C1–C12 ne sont couverts que manuellement. Correction : mention explicite « validation manuelle, hors CI » (appliquée) ou step dédié.
- **DOC-O5 — Versions de la table comparative dépassées** (`README.md:74`) : `SQLAlchemy 2.1.3 + PyMySQL 1.2.3` alors que les verrous livrent 2.1.9 / 1.2.4. Correction appliquée : préciser que le benchmark a été mesuré avant montée de version.
- **DOC-O6 — Branches citées dans les docs aujourd’hui supprimées** (`CHANTIER_UI.md:4,132`, `PLAN_…:4,94`, `REVUE_CODE_AUTODO.md:13,70,890-892`) : commandes `git bundle` non reproductibles. Remède : les transformer en références historiques (hashes/PR).
- **DOC-O7 — Chemin WSL `/mnt/user-data/outputs` (`CHANTIER_UI.md:132`)** alors que la démo Windows est documentée ailleurs. Remplacer par un placeholder.

### Nit

- **DOC-N1 — Nombre de sources incohérent** : `README.md:3` « ≈ 20 bases » vs `:70,118` « ≈ 19 ». Harmoniser sur 19.
- **DOC-N2 — Commandes POSIX-only sans équivalent Windows** (`README.md:45,47,215`, `CHANTIER_UI.md:129`). Préciser « Linux/macOS » ou ajouter les équivalents PowerShell.
- **DOC-N3 — `.gitignore` : commentaires périmés et doublon** (`:8,11` citent `core/ticket_manager.py` et `core/email_config.py` supprimés ; `core/email_notifications.json` ignoré deux fois). Correction appliquée.
- **DOC-N4 — `README.md:46` « bornes (<=) »** alors que les manifestes ont aussi des minimums `>=`. Correction appliquée : « bornes min/max validées ».
- **DOC-N5 — Marqueur `e2e` déclaré (`pyproject.toml:31`) mais jamais utilisé** ; la sélection se fait par répertoire. Supprimer le marqueur ou marquer les tests.

### FYI

- **Verrous conformes :** 30 / 69 / 35 paquets, versions de base identiques dans les trois verrous, en-têtes `uv pip compile … --python-version 3.12 --universal`, bornes `>=/<=` respectées. Aucune correction nécessaire.
- **Chart.js 4.5.1** (`README.md:199`) confirmé dans `static/chart.umd.min.js:2` ; ancien constat « vendorisé sans version » résolu.
- **Valeurs numériques documentées confirmées** dans `core/config.py` (timeouts, pools, Orange, rétention 400 j, `MIN_LABELED_TICKETS=100`, `zero_traffic_min_samples=2`, etc.).
- **F-1 — Identifiants Orange réels cités dans `REVUE_CODE_AUTODO.md:504,700`** (`RJDF7613`, `PRD124245259`) et `REVUE_CODE.md:945` : défaut de code corrigé, mais valeurs restant dans la doc. Fichiers préservés : constat consigné, sans modification.
- **F-2 — `REVUE_CODE_AUTODO.md` manque un bandeau « snapshot du 05/10/2026 »** en tête : sections anciennes « aucun test, aucune intégration continue » (`:731`) aujourd’hui fausses. Fichier préservé : constat consigné, sans modification.
- **F-3 — Chiffres de charge divergents** : `README.md:171,200` (médiane ≈135 ms, p95 ≈220 ms) vs `ROADMAP.md:53` (69–117 ms, p95 169–238 ms « selon l’exécution »). Préciser les conditions de mesure.
- **F-4 — `.env` local périmé** (`CONFIG_PASSWORD`, `DATA_MANAGEMENT_PASSWORD`, `TOKEN_TTL`, `DB_BACKEND=sqlite`) : fichier gitignoré, sans impact dépôt, mais un opérateur qui réutilise son `.env` démarrera avec une configuration obsolète. Ajouter une recommandation `cp .env.example .env` dans la doc d’installation (déjà présente au `README.md:47`, à renforcer).

## 8. Spécifique AUTODO

_(À compléter : mono-worker, ordonnanceur, watchdog, migration, lecture seule DIAGNET, accessibilité, preuves.)_

## 9. Code mort identifié (non supprimé)

Conformément au canevas, les éléments ont d’abord été listés ; la suppression a été effectuée **après accord explicite**. Deux éléments du rapport initial ont été conservés après vérification complémentaire : ils sont utilisés par les tests.

| Élément | Décision | Détail |
|---|---|---|
| `templates = app.state.templates` (`main.py:100`) | **Supprimé** | Alias sans usage ; les quatre imports de routers ont été remontés en tête de fichier (aucun router n’importe `main`). |
| `core/constants.py:171` `DASHBOARD_CACHE` | **Supprimé** | Dict écrit à chaque cycle mais jamais lu en production ; `set_dashboard()` ne publie plus que `DASHBOARD_JSON`/`DASHBOARD_VERSION`. Tests adaptés (`test_realtime.py`, `test_security.py`). Le verrou `DASHBOARD_CACHE_LOCK` est conservé et protège désormais explicitement le JSON et la version. |
| `core/orange_token.json` | **Supprimé** | Jeton expiré depuis le 09/01/2026 ; le code actuel garde le jeton en mémoire. |
| Marqueur Pytest `e2e` (`pyproject.toml:31`) | **Supprimé** | Aucun `pytest.mark.e2e` ; la sélection se fait par répertoire (`--ignore=tests/e2e`). |
| Commentaires `.gitignore` périmés | **Corrigé** | Anciens modules `core/ticket_manager.py`, `core/email_config.py` ; les motifs restent ignorés via les modules actuels. |
| `ticket_log.KINDS` (`core/ticket_log.py:16-18`) | **Conservé — constat corrigé** | Le rapport initial disait « zéro site d’appel » ; en réalité `tests/test_frontend_static.py:50-51` l’utilise comme liste blanche des clés de traduction `ev.*`. Supprimer leuple casserait ce test ; il doit devenir la liste blanche validée par `make_event()` avant toute suppression. |
| Trame SSE `event: hello` (`routers/dashboard.py:138`) | **Conservé — constat corrigé** | Aucun écouteur `hello` dans `static/`, mais `tests/e2e/test_e2e_load.py:39` utilise cette trame comme signal de disponibilité du flux pour les 50 spectateurs virtuels. Le retirer casserait le test de charge ; la vraie correction est d’ajouter `case 'hello'` côté client **ou** de changer le signal du test. |
| Fichier temporaire `.tmpgjamGO` | **Supprimé** | Résidu de compilation `uv` créé pendant cette passe (contenu = verrou ML). |

## 10. Modifications effectuées

### Documentation et configuration

| Fichier | Correction | Motif |
|---|---|---|
| `.dockerignore` (nouveau) | Exclusion des secrets, données locales, `.venv`, `.git`, caches et documents de revue du contexte de build | DOC-C1 : le `Dockerfile` copiait tout le contexte dans l’image |
| `README.md` | Section « Déploiement » ajoutée (Docker + systemd) avec chemin `/opt/autodo`, `EnvironmentFile`, `DATA_DIR`, `mariadb.service` | DOC-C1, DOC-R2 |
| `README.md` | Commande Bandit alignée sur la CI (`--skip B608`) | DOC-O2 |
| `README.md` | Versions du benchmark datées (2.1.3 / 1.2.3 mesurés ; 2.1.9 / 1.2.4 livrés) | DOC-O5 |
| `README.md` | « bornes (<=) » → « bornes min/max validées » ; avis sur les `.env` périmés ; Python 3.12 = seule version validée | DOC-N4, F-4, DOC-O1 |
| `README.md` | Harmonisation 19 sources ; note sur la trame SSE `hello` non consommée ; écart `ARCH-R4` sur les interrupteurs ; note sur les tests ML/E2E et l’audit UI hors CI | DOC-N1, ARCH-N12, ARCH-R4, PERF-R2, DOC-O4 |
| `demo/README.md` | Installation de démo remplacée par `requirements.lock.txt + aiosmtpd` (plus `mysql-connector-python`) | DOC-R1 |
| `ROADMAP.md` | « contrastes AA non mesurés » → « 0 échec sur 9 vues », navigation clavier des tableaux conservée comme reste à faire | DOC-R4 |
| `CHANTIER_UI_REPRISE.md` | Bandeau « document historique — état au 06/11/2026 » renvoyant vers `CHANTIER_UI.md` | DOC-R3 |
| `PLAN_MISE_A_JOUR_DEPENDANCES_NETTOYAGE.md` | État final, cases cochées, runs CI et fusion `fe9040a` mentionnés | DOC-R5 |
| `.gitignore` | Commentaires périmés corrigés (`core/orange.py`, `core/notify.py`) et doublon `core/email_notifications.json` retiré | DOC-N3 |
| `autodo.service` | Commentaire d’en-tête pointant vers la section de déploiement du README | DOC-R2 |

### Code et dépendances (après accord explicite)

| Fichier | Correction | Motif |
|---|---|---|
| `core/constants.py`, `routers/dashboard.py`, `routers/tickets.py`, `routers/admin.py` | `import orjson` → `import meteorjson as orjson` | SEC-C1 : CVE non corrigées d’orjson 3.13.0 |
| `requirements.txt` | `orjson<=3.13.0` → `meteorjson>=3.12,<4` | SEC-C1 |
| `requirements.lock.txt`, `requirements-dev.lock.txt`, `requirements-ml.lock.txt` | Verrous régénérés (`--python-version 3.12 --universal`), `meteorjson==3.13.0` | Cohérence avec le manifeste |
| `main.py` | Alias `templates` supprimé, imports routers remontés | Code mort (ARCH-N9) |
| `core/constants.py`, `tests/test_realtime.py`, `tests/test_security.py` | `DASHBOARD_CACHE` supprimé, tests adaptés | Double source de vérité (ARCH-N10) |
| `pyproject.toml` | Marqueur `e2e` inutilisé supprimé | Code mort (DOC-N5) |
| `core/orange_token.json`, `.tmpgjamGO` | Fichiers résiduels supprimés | Code mort / artefact de compilation |
| `tests/test_realtime.py` | Test renommé pour refléter le comportement réel | Cohérence des tests |

**Non modifiés volontairement :** `REVUE_CODE.md`, `REVUE_CODE_AUTODO.md`, `REVUE_CHECKPOINT.md` (préservation demandée). Les constats F-1 et F-2 les concernant sont consignés dans la section 7 sans modification. `ticket_log.KINDS` et la trame SSE `hello` ont été conservés après découverte de leurs usages dans les tests.

## 11. Vérifications finales

- [x] `pytest` : **137 réussis, 169 ignorés, 1 avertissement** (128 s) sur l'état de départ.
- [x] `ruff check .` : succès.
- [x] Bandit (`-q -r core routers main.py -ll --skip B608`) : aucun résultat.
- [x] `pip check` : aucune dépendance cassée.
- [x] `pytest` **après** toutes les modifications (documentation, migration, code mort) : **137 réussis, 169 ignorés, 2 avertissements** (475 s). Le avertissement supplémentaire vient d'`opentelemetry._logs` déprécié depuis 1.46.0 (transitive montée par `--upgrade`) ; l'autre concerne `starlette.testclient` + `httpx`. Aucun échec.
- [x] Import de `main` après migration : 9 routes, `meteorjson 3.13.0` actif, `orjson` désinstallé du `.venv`.
- [x] `ruff check .` et Bandit après modifications : succès.
- [x] `pip check` : aucune dépendance cassée.
- [x] Cohérence des trois verrous : mêmes versions de production, `meteorjson==3.13.0` partout, seul le verrou ML ajoute ses paquets optionnels.
- [x] `git diff --check` : succès ; recherche `password|secret|api_key|token` dans le diff : aucun secret ajouté.
- [x] `pip-audit` des trois verrous après migration : **aucune vulnérabilité connue** (rejoué le 17/12/2026, contrairement à l’audit du 18/11/2026 devenu obsolète).
- [x] Licence de `meteorjson` : MPL-2.0 AND (Apache-2.0 OR MIT), compatible avec le projet ; fork maintenu jusqu’au 31/05/2027.
- [ ] Vérification du contexte de build Docker : **Docker absent de la machine locale** ; à faire sur un runner CI.

## 12. Verdict et priorités

**Verdict : demande de changements.** Deux points bloquants et six points requis, tous décrits avec preuves et remèdes ; les corrections de documentation et le `.dockerignore` ont été appliqués, le reste nécessite une décision.

Ordre recommandé :

1. **SEC-C1 (traité)** — migration vers `meteorjson` appliquée, verrous régénérés, tests et `pip-audit` rejoués. Une migration future vers `json`/`jiter` reste recommandée avant le 31/05/2027, fin de maintenance du fork.
2. **SEC-C2 (bloquant, action externe)** — faire pivoter le `client_secret` Orange et rédiger/purger `app_unified.log`. **Secret tiers : action de l’opérateur, fichier préservé.**
3. **DOC-C1 (traité)** — `.dockerignore` ajouté ; vérifier l’image sur un runner CI (Docker absent localement).
4. **ARCH-R1/R2, SEC-R1/R3/R4, ARCH-R4, PERF-R1/R2 (requis)** — correctifs de code et de CI à planifier dans des lots séparés, chacun avec test de non-régression.
5. **Optional/Nit** — durcissement et dette de défense en profondeur, à traiter par priorité d’impact.
6. **Code mort (traité)** — suppressions de la section 9 effectuées après accord ; `KINDS` et `hello` conservés car utilisés par les tests.

**Ce qui a été fait dans ce lot :** 12 fichiers de documentation/configuration corrigés (dont le nouveau `.dockerignore`), migration `meteorjson`, régénération des trois verrous, suppression du code mort validé ; `REVUE_CODE.md`, `REVUE_CODE_AUTODO.md` et `REVUE_CHECKPOINT.md` préservés.

## 13. Suivi des correctifs (branche `fix/next-review-points`, plan `PLAN_POINTS_SUIVANTS.md`)

| Constat | Correctif | Test ajouté ou vérification |
|---|---|---|
| **SEC-R1** démarrage sans compte | `validate_startup_state()` dans `main.py` : `RuntimeError` si aucun compte après `ensure_initial_admin()` | `tests/test_startup.py` (5 cas) |
| **ARCH-R3 / SEC-R2** config illisible ⇒ 0 base | Même fonction : rechargement forcé et `RuntimeError` si `DB_CONFIGS` vide ou illisible | `tests/test_startup.py` |
| **ARCH-R1** `ts` texte sous SQLite | `history.instant()` normalise `load_series`, `values_at`, `traffic_grid` et les mini-courbes ; `shadow.shadow_report` convertit les verdicts | `tests/test_history_types.py` + vérification réelle en mode SQLite |
| **ARCH-R2** `DELETE … LIMIT` sous SQLite | `db.purge_sql()` + `db.delete_older_than()` partagés par `history.purge` et `analytics.purge` | `tests/test_purge_sql.py` (exécution sqlite3 réelle) + vérification SQLite |
| **ARCH-R4** interrupteurs gelant les tickets | Seules les créations sont bloquées (`apply_actions`/`apply_db_down(create_allowed=…)`) ; mises à jour et fermetures conservées | `tests/test_ticket_workflow.py` (3 tests, exécutés en CI avec MariaDB) + vérification SQLite |
| **SEC-R3** watchdog muet | `notify_internal` retourne le `Future` ; le drapeau n'est maintenu qu'en cas de livraison réussie | `tests/test_watchdog.py` |
| **SEC-R4** arrêt non borné | `shutdown_scheduler()` borné à 10 s (< grâce uvicorn 15 s), nettoyage garanti en `finally` | `tests/test_startup.py` |
| **PERF-R1** audits synchrones | Les 4 audits de `routers/tickets.py` et celui de `train_detector` passent par `asyncio.to_thread` | Suite complète |
| **PERF-R2** tests ML ignorés en CI | CI : installation de `requirements-ml.lock.txt` + garde-fou `import sklearn` | CI |
| Garde-fou front jamais exécuté | CI : `npm install -g eslint@9 globals` | Vérifié localement (test vert) |
| Build Docker non vérifié | CI : `docker build` puis contrôle d'absence de `.env`, `db_config.json`, `data`, `.git`, `.venv`, logs | CI |
| **SEC-C2** secret résiduel | `redact_log_secrets.py` (copie assainie, source intacte) + procédure de rotation documentée | `tests/test_log_redaction.py` ; 76 secrets rédigés sur la copie de vérification |

**Toujours ouvert après ce lot :** la rotation effective du `client_secret` Orange (action externe de l'opérateur), et les constats `Optional`/`Nit` non listés dans le plan.

## 14. Suivi des points `Optional`/`Nit` (branche `fix/optional-review-points`, plan `PLAN_POINTS_OPTIONNELS.md`)

| Constat | Correctif |
|---|---|
| **SEC-O1** `CORS_ORIGINS=*` | `config.parse_cors_origins()` refuse `*`, les entrées sans `http(s)://` et ignore les fragments de commentaire `.env` ; `tests/test_config_validation.py` |
| **SEC-O2** cookie non `Secure` | Avertissement au démarrage si l'écoute n'est pas locale sans `COOKIE_SECURE` ; `tests/test_startup.py` |
| **SEC-O3** `innerHTML` (tickets.js) | Tous les filtres affichés sont passés par `esc()` |
| **SEC-O4** noms non échappés (render.js) | `locationName`, libellés de totaux et villes roaming échappés |
| **SEC-O5** identifiant Orange dans l'URL | `valid_orange_id()` à la réception, `ticket_url()` encode l'identifiant ; `tests/test_orange_ids.py` |
| **SEC-O6** `joblib.load` | `_models_dir()` restreint les droits POSIX à `0700` et refuse un dossier accessible aux autres comptes ; `tests/test_models_dir.py` |
| **SEC-O7** limiteur IP non borné | Entrées expirées supprimées, borne `MAX_TRACKED_IPS`, `blocked()` ne crée plus d'entrée ; `tests/test_auth_limiter.py` |
| **SEC-O8** documentation API publique | `/docs`, `/redoc` et `/openapi.json` désactivés par défaut (`DOCS_ENABLED=true` pour les rouvrir) |
| **SEC-O10** proxy et origine | `CORS_ORIGINS` documenté dans le README et `.env.example` (nécessaire si le proxy réécrit `Host`) |
| **SEC-O11** schéma SQLite ancien | `db._sync_sqlite_columns()` ajoute les colonnes manquantes avant les index et les migrations ; `tests/test_sqlite_schema.py` + vérification réelle (30 colonnes) |
| **ARCH-O5** échecs concurrents | Incrément SQL atomique dans une transaction, verrouillage au 5ᵉ échec |
| **ARCH-O6** `get_orange()` | Double vérification sous verrou |
| **ARCH-O7** inversion de couche | `alerts_enabled` déplacé dans `rules.py`, `MATCH_BEFORE/AFTER` dans `constants.py` ; `simulation` n'importe plus `monitoring` ni `shadow` |
| **ARCH-O8** ligne périmée | `_decide()` renvoie `{**row, **fields}` (état après modification) |
| **ARCH-N13** limite SSE | Test et ajout sous le même verrou |
| **PERF-O2** `SELECT *` non borné | `open_with_orange_id(limit)` avec `ORDER BY timestamp LIMIT :n` |
| **PERF-O3** volumétrie des pages | `PAGE_LIMIT` 1000 → 200, plafond API 5000 → 2000, filtres site/base par `SELECT DISTINCT` |
| **PERF-O5** sérialisation des alertes | `_alert_payload()` exécuté par `asyncio.to_thread` |
| **PERF-O7** Futures SSE | `add_done_callback` qui journalise l'échec |
| **PERF-N1** `stat()` dans la boucle | `load_config()` déporté par `asyncio.to_thread` dans les handlers async |
| **PERF-O10** `run_cycle` non testé | `tests/test_cycle.py` : cycle concurrent ignoré, échec compté et verrou libéré |
| **PERF-N2** taille du JSON | `tests/test_realtime.py` : borne du cache de réponses `_BODY_CACHE` |

**Non traités (décisions) :** `PERF-O4` (rétention des tables d'audit : politique volontaire de conservation), `PERF-O1`, `PERF-O6`, `PERF-O9` (optimisations de détail), `SEC-O9` (`/api/ack` public : comportement documenté, décision produit à valider).
