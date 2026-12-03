# EVA-04 · Analyse

Exécuter `python -m evaluation.analysis.analyze --results results/raw-runs`. Les métriques sont reconstruites depuis les JSONL par run ; les fenêtres invalides sont exclues et les essais incomplets restent visibles. Les labels doivent venir des intervalles hors ligne par entité, jamais d’une supposition que tous les arcs sont anormaux pendant une injection.

Un dénominateur nul devient `null`. La récupération à 0,15 porte sur `RiskSnapshot.risk` (DEC-04), pas sur `AnomalySnapshot.normalized_score`. Les décisions `active` et `observation` sont calculées séparément, par `detector_id`; elles ne sont jamais agrégées dans une même matrice. `run_metrics.csv` porte les métriques QoS et les comptes du détecteur actif; `classification_metrics.csv` garde une ligne par run, rôle et détecteur. Si le journal d’anomalies ou les annotations manquent, ou si aucune fenêtre ne peut être appariée, les métriques de classification restent `null` et le run est marqué partiel; les métriques CTL valides peuvent être calculées séparément. Les figures présentent les moyennes calculables sans remplacer les données par run. Tous les JSONL doivent porter le `run_id` du manifeste; une trace mélangée est rejetée.


En mode campagne, les intervalles reçus par iperf3 côté h2 servent au
goodput et aux pertes UDP. Le rapport indique la durée effectivement couverte
par phase. Donner la référence nominale gelée via `--nominal-service-bps`
pour calculer la disponibilité. Les RTT proviennent du ping horodaté.
Les bascules comptées sont les changements confirmés par le Flow Manager.

Le runner accepte `--capture control` pour la boucle locale TCP 6653 et
`--capture links` pour ajouter L24 et une liaison de la branche B. Installer
`tshark` pour décoder le PCAP hors ligne, puis lancer :

```bash
.venv/bin/python -m evaluation.analysis.control_overhead /chemin/essai \
  --output control_overhead.csv
```

Les octets sont les longueurs des messages OpenFlow 1.3 décodés entre
30 s et la fin prévue. Le rapport indique aussi la durée des observations CPU
et la mémoire de pointe du contrôleur. La synthèse refuse une capture dont
le compteur de pertes du noyau est absent ou non nul.
Voir la [référence des champs OpenFlow 1.3](https://www.wireshark.org/docs/dfref/o/openflow_v4.html).
