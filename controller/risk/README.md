# controller/risk

Responsable : Mohamed Amine Kallel. Tâches : RSK-02 à RSK-05.

Mémoire du risque par arc, gel, agrégation des transits, `RiskSnapshot` et
adaptateurs vers le collecteur, le détecteur et le routage. Aucun import
d’OS-Ken : le module se teste hors laboratoire.

## Fichiers

| Fichier | Tâche | Rôle |
|---|---|---|
| `memory.py` | RSK-02 | `RiskMemory` : un `RiskState` par arc, demi-vie H, gel, `reset`, `tick` |
| `aggregate.py` | RSK-03 | `R_node(s2/s3)`, risque effectif `r(u→v)`, `RiskSnapshot` de nœud |
| `contracts.py` | RSK-02/04 | Contrôle des entrées ; `ContractError` avant toute mutation |
| `service.py` | RSK-04 | `RiskQosService` : `on_metric`, `on_anomaly`, `tick` → `RiskQosView` |
| `strategy.py` | RSK-04 | Q, R, RD15, RD30, RD60, RDML30 → λ, mode, H, détecteur actif |
| `replay.py` | RSK-04 | Rejoue des fichiers JSONL réels et vérifie les contrats |

## Mémoire (RSK-02)

```text
A(t) = normalized_score si confirmed, sinon 0      (rôle active uniquement)
RD-H : R(t) = max(A(t), R_préc · 2^(−Δt/H))         R : R(t) = max(A(t), R_préc)
```

| Cas | Traitement |
|---|---|
| Début d’essai | `risk = null`, `valid = false` ; premier échantillon valide : R = A |
| Nouvelle alerte | le maximum peut relever R ; `last_alert_time` mis à jour si A > 0 |
| Fenêtre invalide | R gelé, référence de temps avancée |
| Cycle manquant | `tick(now)` matérialise le gel (`frozen_cycles`) |
| > 6 s sans observation valide | `stale = true`, R conservé (`valid` reste vrai) |
| Doublon / temps décroissant | ignoré et consigné dans `rejections` |
| Changement de détecteur actif en cours d’essai | `ContractError` |
| `reset(run_id, config_hash)` | R, temps de référence et dernière alerte effacés |

Δt est borné par la fenêtre attestée (2 s) : une observation valide à `t` couvre
`(t − 2, t]`. Ainsi, même sans `tick`, un silence n’est jamais oublié
rétroactivement.

## Agrégation (RSK-03)

```text
R_node(v) = max des risques connus des arcs incidents à v   (v = s2, s3)
r(u→v)    = max(R_lien(u→v), R_node(v)) si v = s2 ou s3, sinon R_lien(u→v)
```

s2 : `s1->s2, s2->s1, s2->s4, s4->s2` ; s3 : `s1->s3, s3->s1, s3->s4, s4->s3`.
Arcs reprenant le risque du nœud : `s1->s2`, `s4->s2` (s2) et `s1->s3`, `s4->s3`
(s3). Liens d’accès exclus. Source attendue absente ou périmée → `stale = true`
sans risque nul ; aucune estimation → `risk = null`, `valid = false`. Un arc
`DOWN` n’est pas une source attendue pendant la coupure (son estimation gelée
compte toujours dans le maximum).

Publication : `node:s2`, `node:s3` (`entity_type = node`) et les 8 arcs avec le
risque effectif `r_e` (`entity_type = link`). `AggregatedRisk.links` garde
l’état brut de la mémoire.

## Ce que reçoit le routage (Kallel → Seifeddine)

```python
from controller.risk import RiskQosService

svc = RiskQosService("RD30", run_id=run_id, config_hash=config_hash)
svc.on_metric(metric_snapshot, now_s)      # Collector, toutes les 2 s, 8 arcs
svc.on_anomaly(anomaly_snapshot, now_s)    # Detector, rôle observation ignoré
view = svc.tick(now_s)                      # instantané cohérent

view.qos_costs()        # {"s2->s4": q_e | None}
view.risk.risks()       # {"s2->s4": r_e | None}
view.weights()          # {"s2->s4": q_e + λ·r_e | None}
view.down_arcs()        # arcs coupés : à retirer du graphe
view.incomplete_arcs()  # en service mais coût ou risque inutilisable → pas d’optimisation
view.records()          # RiskSnapshot (nœuds + arcs) + coûts QoS, à journaliser
```

## Vérifier

```bash
python -m unittest tests.unit.test_risk_memory tests.unit.test_risk_aggregate tests.unit.test_risk_service -v
python -m unittest tests/integration/test_rsk05_traces.py -v
python tests/integration/rsk05_traces.py --out results/rsk-05
```

Sur des fichiers réels du laboratoire (après INT-02) :

```bash
python -m controller.risk.replay --metrics results/raw/<run>/metrics.jsonl \
    --anomalies results/raw/<run>/anomalies.jsonl --strategy RD30 \
    --out results/raw/<run>/risk-qos.jsonl
```

Le résumé indique erreurs de contrat, rejets, arcs périmés ou incomplets et la
validation de chaque `RiskSnapshot` par le schéma.

## Limites connues

- RSK-04 est vérifié sur les mesures réelles du laboratoire (CTL-02/03 et
  CTL-05), voir [results/rsk-04](../../results/rsk-04/README.md) et
  `python -m unittest tests/integration/test_rsk04_real_data.py`. Ces essais
  sont bénins : le chemin « alerte réelle → risque > 0 » attend un essai réel
  F6/F12/I.
- RSK-05 utilise un routeur de référence (`ReferenceGuards`). INT-03 (Seifeddine)
  retrouve les mêmes instants avec `controller/routing` (F6-RD30 66/208 s,
  F12-Q 64/124 s, I-RD30 64/198 s, D 62/126 s).
- Le détecteur (DET-03) exige `valid = true` (données **et** qualité) alors que
  la conception lui demande `data_valid`. Si toutes les sondes d’une fenêtre sont
  perdues, l’alerte est perdue et la mémoire gèle au lieu de monter. Observé sur
  données réelles (CTL-05, 66,25 s). Signalé à Adem et Oussema.
- `flow_bps` (CTL-02) n’est pas mesuré sur la même fenêtre que `data_bps` :
  rapport flow/data de 0,76 à 1,35 sous iperf3. Un `flow_bps` trop haut est
  borné ou rejeté (tolérance 10 %) ; un `flow_bps` trop bas devient une charge
  extérieure fictive (jusqu’à `u_ext` = 0,127) et doit être corrigé dans le
  collecteur.
