# controller/detector

Responsable : Adem Ghaleb. Tâches : DET-01 à DET-05.

Le détecteur consomme les `MetricSnapshot` et publie des `AnomalySnapshot`.
Les deux variantes partagent les mêmes variables ; le détecteur actif et celui
en observation sont clairement séparés pour que seule la sortie active soit
transmise à la mémoire du risque.

## Variables

Pour chaque `entity_id`, avec une fenêtre valide :

| Variable | Définition | Utilisation |
|---|---|---|
| `x1` | `data_pps` (paquets/s) | Seuils et Isolation Forest |
| `x2` | `data_bps / 8` (octets/s) | Isolation Forest |
| `x3` | `mean_packet_bytes` (octets) | Seuils et Isolation Forest |
| `x4` | `abs(data_bps(t) - data_bps(t-1))` (bit/s) | Isolation Forest |

`entity_id`, labels de scénario, IP/MAC et informations d’injection ne sont
jamais des variables. `utilization`, `delay_ms` et `loss_ratio` sont exclus.
Une mesure invalide, manquante, future ou âgée de plus de 6 s ne produit pas de
score et remet à zéro la confirmation. Le premier échantillon peut être évalué
par les seuils ; Isolation Forest attend `x4`. Une fenêtre vide valide produit
un score nul sans appeler le modèle.

L’état initial est vide : aucun débit précédent et compteur de confirmation à
zéro pour chaque paire entité/détecteur.

| Exemple de fenêtre valide | Variables calculées | Traitement |
|---|---|---|
| Première fenêtre : 200 pps, 2 000 000 bit/s, taille 1 242 o | `x1=200`, `x2=250000`, `x3=1242`, `x4=null` | Seuils évaluables ; Isolation Forest invalide faute de delta |
| Fenêtre suivante : 200 pps, 2 500 000 bit/s, taille 1 242 o | `x1=200`, `x2=312500`, `x3=1242`, `x4=500000` | Les deux détecteurs utilisent le même vecteur |
| Fenêtre vide : 0 pps, 0 bit/s, taille `null`, drapeau `empty_window` | `x1=0`, `x2=0`, `x3=0`, `x4` selon l’historique | Score nul ; modèle non appelé |

## Seuils

La référence calcule :

```text
z_pps = clip((x1 - T_bas) / (T_haut - T_bas), 0, 1)
z_size = clip((S_grand - x3) / (S_grand - S_petit), 0, 1)
A_brut = z_pps * (0.6 + 0.4 * z_size)
```

Les paramètres initiaux sont `T_bas=1000`, `T_haut=3000` pps,
`S_petit=128`, `S_grand=512` octets, `theta=0.6` et deux fenêtres
consécutives. Ils sont des points de départ, pas une calibration mesurée.
Une taille moyenne au moins égale à 512 octets borne le score à 0.6 et ne
confirme donc pas une alerte.

## Isolation Forest

Le modèle utilise `x1` à `x4` dans cet ordre, sans mise à l’échelle :
`n_estimators=200`, `max_samples="auto"`, `contamination="auto"` et une graine
fixe (`random_state=42`). Le score brut est `-score_samples(X)`. Après
entraînement sur le lot d’apprentissage, les bornes se calculent uniquement à
partir des fenêtres normales du lot de validation :

```text
s_bas = median(s_validation_normal)
q95 = percentile(s_validation_normal, 95)
s_haut = s_bas + (q95 - s_bas) / 0.6
A_brut = clip((s - s_bas) / (s_haut - s_bas), 0, 1)
```

La calibration enregistre le taux réel de faux positifs à `theta=0.6` et la
cible de 5 %. Les scores normalisés des deux détecteurs ne sont pas comparables
comme probabilités. Le code de sauvegarde conserve le modèle et les métadonnées
(ordre des variables, graine, paramètres, bornes et mesure des faux positifs).
Ne jamais calibrer sur le lot de test final ni réentraîner pendant un essai.

## Utilisation et vérification

```python
from controller.detector import DetectionService, ThresholdDetector

service = DetectionService(threshold=ThresholdDetector())
batch = service.process(metric_snapshot, now_s=run_relative_monotonic_s)
active_snapshot = batch.active
observation_snapshot = batch.observation
```

Fournir `IsolationForestDetector` entraîné et calibré pour activer ou observer
la variante ML. `batch.active` est l’unique sortie à transmettre à la mémoire
du risque ; `batch.observation` sert aux comparaisons hors ligne. Les durées de
construction des variables et de chaque détecteur sont journalisées.

```bash
python -m unittest discover -s tests/unit -p 'test_detector*.py' -v
make check
```

## Preuve DET-05 (synthétique)

La preuve d'intégration exécutable compare les deux détecteurs sur deux
snapshots strictement identiques, journalise `feature_build`, `threshold` et
`iforest` en millisecondes, puis compare trois mémoires du risque. Elle inclut
un contrôle contrefactuel où l'alerte active est neutralisée et un snapshot
`observation` artificiellement confirmé pour éprouver le garde de rôle. Les
données et le modèle sont synthétiques : ce résultat vérifie le câblage, pas
les performances d'un modèle de production.

```bash
python -m controller.detector.det05_proof \
  --output results/det-05/preuve-synthetique.json
```

Le relevé archivé est [preuve-synthetique.json](../../results/det-05/preuve-synthetique.json).
Il montre un risque de `1.0` avec la sortie active, `1.0` avec actif plus
observation, et `0.0` dans le contrôle sans alerte active.

## Train from EVA-03 partitions

After the EVA-03 split and preparation tools are available, build the run-level
split and labeled features from completed runs and offline ground truth:

```bash
python -m evaluation.datasets.split
python -m evaluation.datasets.prepare
python -m controller.detector.train \
  --train results/datasets/train.jsonl \
  --validation results/datasets/validation.jsonl \
  --split evaluation/datasets/split.json \
  --output results/models/iforest.joblib
```

The trainer verifies run assignments and comparison-group separation against
`split.json`, trains only on normal training rows, and calibrates using only
normal validation rows. Empty-window and unscorable rows are excluded. It never
reads the test partition; the split seed and contributing run/group IDs are
stored in the model metadata. The reported false-positive rate is measured on
the supplied validation normals, not assumed to equal the 5% target.

Le modèle de production n’est pas encore gelé : il dépend des lots par essai
entier d’EVA-03. L’intégration directe avec l’événement OS-Ken dépend de CTL-04
et de la confirmation COM-01 des conventions communes.
