# EVA-04 · Analyse

Exécuter `python -m evaluation.analysis.analyze --results results/raw-runs`. Les métriques sont reconstruites depuis les JSONL par run ; les fenêtres invalides sont exclues et les essais incomplets restent visibles. Les labels doivent venir des intervalles hors ligne par entité, jamais d’une supposition que tous les arcs sont anormaux pendant une injection.

Un dénominateur nul devient `null`. La récupération à 0,15 porte sur `RiskSnapshot.risk` (DEC-04), pas sur `AnomalySnapshot.normalized_score`. Le CSV conserve TP/FP/FN/TN et effectifs. Si `anomalies.jsonl` ou les annotations manquent, les métriques de détection restent `null` et le run est marqué analyse partielle; les métriques CTL valides peuvent être calculées séparément. Les figures présentent les moyennes calculables sans remplacer les données par run.
