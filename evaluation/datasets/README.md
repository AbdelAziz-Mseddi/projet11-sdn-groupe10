# EVA-03 · Jeux de données

Le découpage lit les manifestes d’essais terminés et affecte les `run_id` entiers aux partitions. `comparison_key` garde les essais appariés ensemble afin qu’une même répétition/profil n’apparaisse pas à la fois en apprentissage et en test. Consigner le seed et `split.json` avec le modèle ; le test ne sert jamais au réglage.

`prepare.py` dérive x1–x4 avec la même `FeatureBuilder` que DET et exige `raw/ground-truth.jsonl`, annoté hors ligne. Le `main` reçu contient désormais `controller.detector.features`; la dépendance d’import de la PR #8 est donc présente dans cette base. Installer `requirements-dev.txt` (notamment `joblib` et scikit-learn), puis vérifier `python -m evaluation.datasets.prepare --help` et la commande de préparation. La fonction de préparation charge le module DET au moment de l’exécution et signale explicitement un import ou une dépendance manquante. Chaque ligne d’annotation contient `run_id`, `entity_id`, `t_start_s`, `t_end_s` et `label` (`normal`, `anomaly`, `unscorable`). Les bornes de l’annotation doivent provenir d’un reçu d’injection observé, et l’arc concerné doit être déterminé par le scénario; ne pas étiqueter automatiquement toutes les entités pendant toute perturbation. Ne pas inclure le profil injecté, le label, les adresses, l’identité d’hôte ou l’ID du run dans le vecteur du modèle. Sans runs réels et annotations couvrant les fenêtres retenues, le script s’arrête et ne produit pas de données factices.

La série de développement exécutable produit 10 essais normaux et 12 essais de
validation dont les IDs commencent par `DEV-`, en dehors des 150 essais. Elle
varie le débit et la taille du service en apprentissage et réserve B à la
campagne. Les débits choisis sont des paramètres de développement explicites.

```bash
sudo env "PYTHONPATH=$PWD" "$PWD/.venv/bin/python" -m evaluation.runner.development \
  --results /chemin/developpement
```

La série compare aussi les seuils de débit et de taille sur la validation
(fichier `threshold-candidates.csv`). Le tableau classe les candidats selon
le budget de faux positifs et le F1 calculés sur le score brut. La confirmation
sur deux fenêtres reste à vérifier lors du pilote de régression.

Le résultat est un modèle provisoire. Examiner la provenance, le taux de faux
positifs et la cohérence avec la configuration retenue avant le gel INT-05.
