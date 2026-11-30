# INT-03 · Prévalidation hors ligne — SYNTHÉTIQUE

**Ce ne sont pas des mesures réseau.** Aucun Mininet, OVS ni OS-Ken n’a tourné.
Cette prévalidation vérifie l’enchaînement des modules et le critère d’INT-03
(« décision, installation et chemin observé concordent ») avant l’essai sur le
réseau émulé, comme la prévalidation d’INT-01.

| Partie | Nature |
|---|---|
| Détection (`DetectionService`, seuils, DET-03) | Code réel du dépôt |
| Coût, mémoire et agrégation du risque (`RiskQosService`, RSK-01 à RSK-04) | Code réel du dépôt |
| Routage (`RoutingEngine`, RTE-01 à RTE-05) | Code réel du dépôt |
| Fenêtres de mesure de 2 s | Simulées : profils analytiques du dossier, générés par `rsk05_traces.windows_for` (mêmes entrées que RSK-05) |
| Événements PortStatus de L24 | Simulés : coupure à 60 s, retour à 120 s (profil D) |
| Flow Manager | Simulé : `InstallResult` conforme au schéma 0,4 s après chaque décision |

Le trafic du service suit la branche que le Flow Manager simulé déclare active :
une décision seule ne déplace jamais le trafic.

| Champ | Valeur |
|---|---|
| run_id | `synthetic-INT03-<scénario>` |
| Révision du code | `27e499e` (branche `feat/RTE-01-04-routage`, avant ce dépôt) |
| Commande | `python tests/integration/int03_offline.py --out results/int-03` |
| Vérification | `python -m unittest tests/integration/test_int03_offline.py -v` (7 tests) |
| Environnement | macOS, Python 3.9.6, dépendances de `requirements-dev.txt` |

## Fichiers

- `resume.json` : par scénario, décisions, statuts d’installation, instants de
  passage sur B et de retour sur A, contrôles réussis ou non.
- `decisions.jsonl` : toutes les `RouteDecision` (validées par le schéma).
- `install_result.jsonl` : tous les `InstallResult` simulés (validés par le schéma).
- `routing_log-extrait.jsonl` : journal du routeur sans les fenêtres de routine
  où la branche courante reste la meilleure. Journal complet :
  `--full-log` (≈ 450 Ko, non versionné).

## Résultats

| Scénario | Décisions (instant, raison → branche) | Contrôles |
|---|---|---|
| F12-Q | 64 s OPTIM_GAIN → B (J 1,084 → 0,404, gain 62,7 %) ; 124 s OPTIM_GAIN → A | 6/6 |
| F6-RD30 | 66 s OPTIM_GAIN → B (risque) ; 208 s OPTIM_GAIN → A (R ≈ 0,125) | 6/6 |
| I-RD30 | 64 s → B ; 198 s → A ; 2 bascules seulement | 6/6 |
| D-Q | 60 s PHYS_FAILURE → B (immédiat) ; 126 s OPTIM_GAIN → A après réadmission | 8/8 |
| D-RD30 | Identique à D-Q (aucune alerte sous D) | 8/8 |
| F12-Q-echec | 64 s → B refusé (`ROLLED_BACK`, reste sur A) ; 76 s nouvel essai → B ; 124 s → A | 7/7 |
| F12-Q-silence | 64 s → B sans réponse ; délai de 2 s, chemin inconnu ; 78 s RECOVERY → B ; 124 s → A | 8/8 |

Contrôles appliqués à chaque scénario :

- chaque `SUCCESS` rapporte exactement le chemin décidé ;
- le trafic ne change de branche qu’après un `SUCCESS`, jamais sur une décision seule ;
- générations uniques et croissantes ;
- l’état final du routeur correspond à ce que portent les commutateurs ;
- toute `OPTIM_GAIN` respecte le gain de 10 % ; deux bascules installées sont
  séparées d’au moins 10 s ;
- sous D : `PHYS_FAILURE` à l’instant de la coupure et aucun trafic de service sur A
  pendant la coupure ;
- échec : nouvel essai au moins 10 s après le `ROLLED_BACK` ;
- silence : la génération sans réponse n’est jamais validée, `RECOVERY` suit.

Un test vérifie aussi que les contrôles détectent un Flow Manager qui annonce
`SUCCESS` sans déplacer le trafic.

Les instants de bascule et de retour concordent avec les traces RSK-05 de
Mohamed Amine Kallel (F12-Q 64/124 s, F6-RD30 66/208 s, I-RD30 64/198 s,
D 62/126 s), obtenues avec un routeur de référence indépendant.

## Limites

- Fenêtres analytiques : pas de file d’attente réelle, pas de gigue, pas de perte
  pendant la bascule. Le service passe d’une branche à l’autre d’une fenêtre à la
  suivante.
- Flow Manager simulé : l’activation coordonnée, les barrières OpenFlow et le
  retour arrière réels (FM-03, FM-04) ne sont pas exercés.
- INT-03 reste à réaliser sur le réseau émulé avec la collecte réelle (CTL-04),
  l’installateur final et une vérification du chemin par ping et compteurs.
