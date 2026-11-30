# evaluation/runner

Responsable : Ameni. Tâche : EVA-02.

`evaluation.runner.run` orchestre les hooks, garde les échecs archivés et valide l’inventaire et les `MetricSnapshot`. La validation compare désormais le `config_hash` du plan avec l’inventaire CTL et chaque snapshot; une sortie UTF-8 illisible devient `failed_validation`. Les six tests CLI ciblés couvrent les chemins valides, absents, mauvais hashes et UTF-8 invalide.

`evaluation.runner.mininet_d` garde un seul objet Mininet actif pendant le smoke D de 300 s, applique L24 down à 60 s et up à 120 s, vérifie les deux extrémités, les autres liens et le nettoyage. Le smoke réel VM du 2026-11-29 est archivé dans `results/eva-02/mininet-d-adapter-smoke.json`.

Limite actuelle : l’adaptateur Mininet D est un point d’entrée de smoke indépendant; le pipeline n’est pas encore connecté au collecteur CTL-04 et ne produit donc pas de mesure EVA ni de MetricSnapshot pour ce run. L’essai réel ne valide pas la campagne de 150 runs.

```bash
sudo /usr/bin/python3 -m evaluation.runner.mininet_d \
  --run-id eva02-D-adapter-smoke-fix1 \
  --results "$HOME/eva02-lab-smokes"
```

Exécuter cette commande dans la VM Ubuntu où Mininet et les dépendances du laboratoire sont installés.
