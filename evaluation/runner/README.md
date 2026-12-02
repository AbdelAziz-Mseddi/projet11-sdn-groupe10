# evaluation/runner

Responsable : Ameni. Tâche : EVA-02.

`evaluation.runner.run` orchestre les hooks, garde les échecs archivés et valide l’inventaire et les `MetricSnapshot`. La validation compare désormais le `config_hash` du plan avec l’inventaire CTL et chaque snapshot; une sortie UTF-8 illisible devient `failed_validation`. Les six tests CLI ciblés couvrent les chemins valides, absents, mauvais hashes et UTF-8 invalide.

`evaluation.runner.mininet_d` garde un seul objet Mininet actif pendant le smoke D de 300 s, applique L24 down à 60 s et up à 120 s, vérifie les deux extrémités, les autres liens et le nettoyage. Le smoke réel VM du 2026-11-29 est archivé dans `results/eva-02/mininet-d-adapter-smoke.json`.

`evaluation.runner.mininet_d_adapter` relie maintenant les cinq hooks EVA-02 au même processus propriétaire Mininet. `start` lance le contrôleur intégré OS-Ken (collecteur CTL-04, Flow Manager et intégration FM-05), construit le labo et attend un `InstallResult SUCCESS` avec les deux chemins actifs avant de démarrer le flux TCP h1→h2 à 5 Mbit/s. Cette attente évite que le client iperf tente sa connexion avant l'installation de la route initiale. `inject` coupe L24, `recover` le rétablit et `stop` vérifie l’arrêt du contrôleur et le nettoyage Mininet. Les mesures CTL sont écrites dans `raw/metrics.jsonl`, l’inventaire CTL dans `raw/inventory.json`, les événements du collecteur dans `raw/events.jsonl`, et les reçus/l’inventaire du labo dans les fichiers `raw/lab-*`.

Cette intégration est spécifique au profil D. Elle utilise le plan et le hash de topologie courants; elle échoue si les hashes divergent. Elle ne valide pas la campagne complète de 150 runs ni le modèle Isolation Forest de RDML30.

```bash
sudo /usr/bin/python3 -m evaluation.runner.run \
  --plan evaluation/plan.json \
  --run-id B1-Q-D-r01 \
  --results "$HOME/eva02-real-runs" \
  --prepare-command '/usr/bin/python3 -m evaluation.runner.mininet_d_adapter prepare' \
  --start-command '/usr/bin/python3 -m evaluation.runner.mininet_d_adapter start' \
  --inject-command '/usr/bin/python3 -m evaluation.runner.mininet_d_adapter inject' \
  --recover-command '/usr/bin/python3 -m evaluation.runner.mininet_d_adapter recover' \
  --stop-command '/usr/bin/python3 -m evaluation.runner.mininet_d_adapter stop'
```

Exécuter la commande depuis la racine du dépôt dans la VM Ubuntu avec Mininet, Open vSwitch, `iperf3` et `os-ken` installés. Le pilote dure 300 s, avec coupure L24 de 60 à 120 s. Les hooks reçoivent l’origine `P11_T0_MONOTONIC_S`; seul `inject` reçoit `EVAL_PROFILE=D`.
