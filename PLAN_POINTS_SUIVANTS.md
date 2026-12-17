# Plan — traitement des points ouverts de la revue complète

**Créé avant toute modification de code, de CI ou de documentation.**  
**Branche :** `fix/next-review-points` (créée depuis `main` / `a10660a`, où la PR #6 est fusionnée)  
**Date :** 2026-12-17  
**Référence :** `REVUE_COMPLETE_2026-12-17.md` (constats) et `REVUE_CHECKPOINT.md` (méthode)  
**Environnement :** `.venv` Python 3.12.10, `meteorjson 3.13.0`, verrous régénérés le 17/12/2026

## Objectif

Traiter les points restants de la revue complète, dans des lots séparés et vérifiables, sans réintroduire les défauts déjà corrigés. Les constats `Optional`/`Nit` non listés ci-dessous restent documentés mais ne sont pas traités dans ce lot.

## Périmètre retenu

| # | Point (constat) | Action prévue |
|---|---|---|
| 1 | `SEC-C2` — secret OAuth résiduel dans `app_unified.log` | Outil de **rédaction non destructif** (copie assainie) + procédure de rotation du secret côté Orange ; fichier original préservé. La rotation effective du secret est une action externe à l’opérateur. |
| 2 | `ARCH-R3` / `SEC-R2` — config illisible ⇒ 0 base supervisée, `/health` vert | Rendre fatale au démarrage une configuration de bases vide/illisible ; exposer l’état dans `/health` ou `/api/status`. |
| 3 | `SEC-R1` — démarrage sans compte administrateur | Rendre fatale l’absence de compte initial après `ensure_initial_admin()`. |
| 4 | `ARCH-R1` — `metrics_5min.ts` : `str` sous SQLite, `datetime` sous MySQL | Convertir explicitement à la lecture via un helper unique appliqué à tous les sites (`history`, `simulation`, `anomaly_ml`, `shadow`) ; tests sur les deux backends si disponibles, sinon tests SQLite dédiés. |
| 5 | `ARCH-R2` — `DELETE … LIMIT` refusé par SQLite | Mutualiser la purge par lots dans `core/db.py` pour les deux dialectes ; l’utiliser depuis `analytics.purge` et `history.purge`. |
| 6 | `ARCH-R4` — interrupteurs d’alertes qui gèlent les tickets ouverts | Ne filtrer que la **création** de tickets ; conserver mise à jour, fermeture et `db_down`. |
| 7 | `SEC-R3` — watchdog muet si SMTP échoue | Positionner le drapeau de notification après succès effectif (ou avec backoff) ; test « échec puis rétablissement ». |
| 8 | `SEC-R4` — arrêt non borné vs délai de grâce uvicorn | `scheduler.shutdown(wait=True, timeout=…)` borné, nettoyage `finally` garanti, alignement avec `TimeoutStopSec` du service. |
| 9 | `PERF-R1` — `governance.audit()` synchrone dans 4 handlers async | Déporter les 4 appels avec `asyncio.to_thread` ; test de non-régression sous charge. |
| 10 | `PERF-R2` — 8 tests ML ignorés en CI | Installer `requirements-ml.lock.txt` en CI et ajouter un test qui échoue en CI si `scikit-learn` est absent. |
| 11 | Build Docker non vérifié | Étape CI : `docker build` puis contrôle qu’aucun secret/donnée locale n’est présent dans l’image (`.dockerignore` effectif). |
| 12 | Documentation | Mettre à jour README / `.env.example` / `autodo.service` selon les comportements corrigés et la procédure de rotation. |

## Décisions et garde-fous

- Un point = un commit logique, avec son test de non-régression quand c’est possible.
- Aucune dépendance ou verrou modifié, sauf nécessité pour le point 10 (installation CI uniquement).
- Aucune suppression de fichier utilisateur : `app_unified.log`, `.env`, `db_config.json`, `data/` sont préservés.
- `REVUE_CODE.md`, `REVUE_CODE_AUTODO.md` et `REVUE_CHECKPOINT.md` restent intacts (non suivis pour les deux premiers).
- Branches de sauvegarde `backup/pre-ui-final-20261114` et `backup/pre-ui-final9-20261114` préservées.
- Suite E2E complète conservée ; protection de `main` conservée.
- Les correctifs doivent rester compatibles MySQL **et** SQLite (mode démo officiellement documenté).

## Méthode

1. Lire le code réel et les tests concernés avant chaque modification.
2. Appliquer le remède structurel décrit dans la revue, pas un pansement local.
3. Ajouter/adapter le test qui échouerait sans le correctif.
4. Vérifier après chaque lot : tests ciblés, Ruff, Bandit.
5. En fin de lot : suite complète, `pip check`, cohérence des verrous, `git diff --check`.

## Progression

| # | Étape | Résultat attendu | État |
|---|---|---|---|
| 1 | Créer la branche et ce plan avant modification. | Branche dédiée, plan daté. | Terminé |
| 2 | Points 1 à 3 : secret, démarrage, configuration. | Rotations/outillage documentés ; démarrage fail-closed. | Terminé |
| 3 | Points 4 à 6 : SQLite, purge, interrupteurs. | Deux backends cohérents, tickets correctement mis à jour. | Terminé |
| 4 | Points 7 à 9 : watchdog, arrêt, audits async. | Résilience et boucle d’événement préservées. | Terminé |
| 5 | Points 10 à 12 : CI ML, build Docker, documentation. | CI couvre ML et valide l’image ; docs alignées. | Terminé |
| 6 | Vérifications finales et relecture du diff. | Contrôles verts, aucun secret ajouté. | En cours |
| 7 | Commit, push, PR puis fusion après CI verte. | `main` mis à jour de façon reproductible. | À faire |

## Vérifications prévues

- [ ] Tests ciblés pour chaque point, puis `pytest` complet.
- [ ] `ruff check .`, Bandit (`-q -r core routers main.py -ll --skip B608`), `pip check`.
- [ ] Cohérence des trois verrous (`meteorjson==3.13.0` partout).
- [ ] `git diff --check` et recherche de secrets dans le diff.
- [ ] CI complète, y compris E2E, build Docker et tests ML.

## Journal

- **2026-12-17 :** branche `fix/next-review-points` créée depuis `main` (`a10660a`) ; plan rédigé avant toute modification de contenu.
- **2026-12-17 :** points 1 à 3 traités : outil de rédaction des journaux (source intacte) et préconditions de démarrage fail-closed (`tests/test_startup.py`).
- **2026-12-17 :** points 4 à 6 traités : normalisation `ts` et purge par lots compatibles SQLite (`tests/test_history_types.py`, `tests/test_purge_sql.py`), interrupteurs limités à la création (`tests/test_ticket_workflow.py`) ; vérifiés en conditions réelles en mode SQLite.
- **2026-12-17 :** points 7 à 9 traités : watchdog avec nouvelle tentative (`tests/test_watchdog.py`), arrêt borné de l’ordonnanceur, audits déportés hors de la boucle.
- **2026-12-17 :** points 10 à 12 traités : CI installe le verrou ML et eslint, construit l’image Docker et vérifie l’absence de secrets ; README mis à jour.
- **2026-12-17 :** suite complète : **156 réussis, 172 ignorés, 2 avertissements**.
