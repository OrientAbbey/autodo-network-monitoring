# Plan — revue complète et mise à jour des documentations

**Créé avant toute modification de contenu**, conformément à la méthode établie dans `REVUE_CHECKPOINT.md` (canevas conservé en attente).

**Branche de travail :** `review/complete-2026-12-17` (créée depuis `main`, commit `fe9040a`)  
**Date :** 2026-12-17  
**Environnement :** `.venv` Python 3.12.10 existant, dépendances installées depuis `requirements-dev.lock.txt` (69 paquets)  
**Fichiers à préserver sans modification :** `REVUE_CODE.md` (revue utilisateur), `REVUE_CODE_AUTODO.md` (revue historique), `REVUE_CHECKPOINT.md` (canevas laissé en attente), branches `backup/pre-ui-final-20261114` et `backup/pre-ui-final9-20261114`.

## Objectif

1. Refaire une **revue complète et détaillée** du projet en appliquant le canevas (5 axes + dimensions AUTODO).
2. **Mettre à jour les documentations** pour qu'elles reflètent l'état réel après la fusion de la PR #5 (versions, verrous, commandes d'installation, CI, comportements).
3. Consigner les constats dans un **nouveau document** sans écraser les revues existantes.
4. Ne supprimer aucun code mort ou fichier sans demande explicite préalable.

## Périmètre de la revue

| Axe | Périmètre |
|---|---|
| Exactitude | `main.py`, `core/*.py`, `routers/*.py` : conformité, cas limites, chemins d'erreur, courses, états incohérents |
| Lisibilité / simplicité | Noms, flux, abstractions, code mort, conditionnels greffés |
| Architecture | Frontières de modules, dépendances circulaires, duplication, taille des fichiers, fuite de logique métier |
| Sécurité | Auth, SQL, XSS, secrets, validation des entrées, CORS/CSP, CVE, données externes |
| Performance | Cycle de supervision, cache/SSE, N+1, boucles bornées, pagination |
| Tests | Couverture, comportement vs implémentation, tests ignorés, E2E |
| Documentation / CI | `README.md`, `demo/README.md`, `ROADMAP.md`, `CHANTIER_UI*.md`, `PLAN_*.md`, `pyproject.toml`, `Dockerfile`, `autodo.service`, `.github/workflows/ci.yml`, `requirements*.txt` et verrous |
| Spécifique AUTODO | Mono-worker, ordonnanceur, watchdog, migration de schéma, lecture seule DIAGNET, accessibilité, preuves mesurées vs hypothétiques |

## Méthode

1. **Contexte d'abord** : comprendre l'intention et l'état réel avant tout constat.
2. **Tests d'abord** : examiner ce qu'ils couvrent réellement.
3. **Par axes** : passer les 5 axes fichier par fichier.
4. **Sévérité** : `Critical`, requis (sans préfixe), `Optional`/`Consider`, `Nit`, `FYI` ; classer par impact, pas par nombre ; proposer le remède structurel.
5. **Vérifier la vérification** : quels tests/build/manuels ont réellement été faits ; distinguer preuves et hypothèses.
6. **Hygiène** : lister le code mort explicitement et demander avant suppression.

## Progression

| # | Étape | Résultat attendu | État |
|---|---|---|---|
| 1 | Figer l'état Git, créer la branche, rédiger ce plan avant modification. | Branche dédiée, plan daté, fichiers protégés identifiés. | Terminé |
| 2 | Lancer les revues parallèles (architecture/exactitude, sécurité/résilience, performance/tests, documentation/CI). | Rapports sévérés avec preuves `fichier:ligne`. | Terminé |
| 3 | Consolider les constats, dédupliquer, distinguer « déjà connu » et nouveaux. | Liste unique classée par sévérité. | Terminé (4 rapports reçus) |
| 4 | Mettre à jour les documentations obsolètes. | Docs alignées sur le code, la CI et les verrous. | Terminé (12 fichiers, voir §10 de la revue) |
| 5 | Rédiger le nouveau document de revue détaillé. | `REVUE_COMPLETE_2026-12-17.md` sans écraser les revues existantes. | Terminé (302 lignes) |
| 6 | Vérifications (tests, Ruff, Bandit, cohérence des verrous). | Contrôles verts après les modifications. | Terminé, sauf build Docker (absent localement) |
| 7 | Relire le diff, committer sur la branche, proposer une PR. | Changements documentés et prêts à fusionner. | En cours |

## Décisions et garde-fous

- Aucune modification de `REVUE_CODE.md`, `REVUE_CODE_AUTODO.md` ni `REVUE_CHECKPOINT.md`.
- Aucun code mort supprimé sans accord explicite : il sera uniquement **listé** dans la revue.
- Aucune montée de dépendance ni modification de verrou dans ce lot : la revue précise seulement les écarts constatés.
- Les changements de code n'étaient pas l'objectif principal : les corrections ont d'abord été décrites ; la migration `meteorjson` et le nettoyage du code mort ont été appliqués **après accord explicite de l'utilisateur**.
- La suite E2E complète et la protection de `main` restent en place.

## Vérifications prévues

- [x] `pytest` (état de départ) : 137 réussis / 169 ignorés / 1 avertissement en 128 s.
- [x] `ruff check .` et Bandit : succès.
- [x] `pip check` et cohérence des trois verrous entre eux : succès.
- [x] Relecture du diff et absence de secrets (recherche `password|secret|api_key|token` : aucun secret ajouté).
- [x] `pytest` après modifications : 137 réussis / 169 ignorés / 1 avertissement en 30 s ; Ruff et Bandit verts.
- [x] `git diff --check` : succès.
- [x] `pip-audit` des trois verrous après migration : aucune vulnérabilité connue.
- [ ] Vérification du contexte Docker (Docker absent de la machine locale : à faire sur un runner).

## Journal

- **2026-12-17 :** branche `review/complete-2026-12-17` créée depuis `main` (`fe9040a`) ; plan rédigé avant toute modification de contenu.
- **2026-12-17 :** quatre revues parallèles lancées : architecture/exactitude, sécurité/résilience, performance/tests, documentation/CI.
- **2026-12-17 :** `pytest`, Ruff, Bandit et `pip check` verts sur l’état de départ.
- **2026-12-17 :** rapports performance/tests, architecture/exactitude et documentation/CI reçus et intégrés à `REVUE_COMPLETE_2026-12-17.md`.
- **2026-12-17 :** corrections de documentation appliquées (12 fichiers dont le nouveau `.dockerignore`) ; aucun code applicatif modifié, aucune revue préservée touchée.
- **2026-12-17 :** quatrième rapport (sécurité/résilience) reçu et intégré ; CVE `orjson` vérifiées contre la publication Trail of Bits du 10/12/2026 et des sources indépendantes.
- **2026-12-17 :** `pytest`, Ruff, Bandit, `pip check`, cohérence des verrous et `git diff --check` verts après modifications ; aucune fuite de secret ajoutée dans le diff.
- **2026-12-17 :** accord reçu pour la migration `orjson` → `meteorjson` et la suppression du code mort ; deux éléments (`KINDS`, trame `hello`) conservés après vérification de leurs usages dans les tests.
- **2026-12-17 :** migration appliquée (4 imports, manifeste, 3 verrous, `.venv`), code mort supprimé, tests (137/169/2 avertissements) et `pip-audit` (aucune vulnérabilité) rejoués.
