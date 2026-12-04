# Sentinelle · tableau de bord

Interface React + TypeScript (Vite) du projet. Elle lit les journaux du contrôleur
au format des contrats `collective-1.1` via un pont HTTP **en lecture seule**,
`tools/dashboard_api.py` (bibliothèque standard Python, aucune dépendance).

Le contrôleur OS-Ken n’expose pas d’API HTTP : il écrit des fichiers JSONL
(`metrics.jsonl`, `anomalies.jsonl`, `risk.jsonl`, `route-decisions.jsonl`,
`install-results.jsonl`) dans `P11_EVAL_OUTPUT_DIR` / `P11_METRICS_OUT`. Le pont
lit ces fichiers et sert un état agrégé à l’interface. Il n’écrit jamais vers le
contrôleur ni vers les commutateurs : le choix de branche reste au Routing Engine
et l’installation au Flow Manager.

## Trois modes

| Mode | Quand | Source |
|---|---|---|
| **Simulation** | le pont n’est pas lancé | topologie et campagne réelles du dépôt, trafic simulé (signalé partout) |
| **Replay** | `python -m tools.dashboard_api` | essai enregistré, par défaut le pilote EVA-02 `results/eva-02/real-run-B1-Q-D-r03/raw` (coupure L24 à 60 s) |
| **Live** | `--live --run-dir <dossier>` ou `P11_EVAL_OUTPUT_DIR` défini | essai en cours sur la VM, rafraîchi toutes les 2 s |

## Lancer

Node.js ≥ 20.19 et Python ≥ 3.10.

```bash
# Terminal 1 — pont (replay du pilote)
python -m tools.dashboard_api
# Terminal 2 — interface
cd frontend && npm ci && npm run dev     # http://localhost:5173
```

Sur la VM, pendant un essai (`python -m controller.run …` avec
`P11_EVAL_OUTPUT_DIR` et `P11_METRICS_OUT` définis) :

```bash
python -m tools.dashboard_api --live --run-dir "$P11_EVAL_OUTPUT_DIR"
```

En mode live, le pont reprend `P11_METRICS_OUT` et `P11_EVENTS_OUT` s’ils sont
définis : il trouve donc les mesures et les événements de port (coupure /
rétablissement) où que le collecteur les écrive. `--metrics` et `--events`
imposent un autre fichier. Au démarrage, il affiche les fichiers qu’il lit.
Un replay ignore ces variables et ne lit que le dossier de l’essai enregistré.

Pour ouvrir l’interface depuis l’hôte Windows, garder le pont sur 127.0.0.1 et
passer par un tunnel SSH (`ssh -L 8011:127.0.0.1:8011 vm`). Une autre adresse de
pont se règle avec `P11_DASHBOARD_API=http://hôte:port npm run dev`.

## Contrat HTTP

Les réponses suivent le contrat versionné `dashboard-1.0`, décrit dans
[`contracts/README.md`](../contracts/README.md#contrat-http-du-tableau-de-bord-dashboard-10)
(schémas JSON, exemples valides et invalides, règles de version). Les types
TypeScript de `src/types/dashboard.ts` en sont le miroir ; `API_VERSION` dans
`src/services/DashboardProvider.tsx` doit porter la même version.

## Points d’accès du pont

| Route | Contenu |
|---|---|
| `GET /api/health` | mode et dossier lu |
| `GET /api/topology` | `config/topology.json` |
| `GET /api/state[?t=s]` | état agrégé (dernières mesures par arc, historique, anomalies, risque, décisions, installations, événements) ; `t` = curseur du replay |
| `GET /api/campaign` | `results/campaign-status.json`, `config/benchmarks.json` et les comparaisons appariées de `results/campaign-2026-12-04` |

## Vérifier

```bash
python -m unittest tests.unit.test_dashboard_api -v
cd frontend && npm run build && npm audit
```

`design-reference/` contient l’export de la maquette d’origine ; il n’est pas
servi ni inclus dans `dist/`.
