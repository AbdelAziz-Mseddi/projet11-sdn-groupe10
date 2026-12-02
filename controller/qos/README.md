# controller/qos

Responsable : Mohamed Amine Kallel. Tâche : RSK-01. Relecture : Seifeddine.

Coût QoS d’un arc de transit, avec retrait du débit propre du service. Fonctions
pures : pas d’horloge, pas d’OS-Ken, pas d’état.

## Formule (rapport de conception, « Comparer la qualité sans pénaliser son propre service »)

```text
u_ext = clip((data_bps − flow_bps) / capacity_bps)
d     = clip(delay_ms / 20)        p = clip(loss_ratio / 0,05)
q_e   = 0,001 + 0,4·d + 0,3·u_ext + 0,3·p
w_e   = q_e + λ·r_e                C(P) = Σ w_e        λ = 0 (Q), 0,5 (R, RD)
```

Coûts arrondis à 10⁻⁶ ; comparaison à 10⁻⁹ près (`costs_equal`).

## API

| Fonction | Rôle |
|---|---|
| `qos_cost(data_bps, flow_bps, capacity_bps, delay_ms, loss_ratio)` | `QosCost(q, u_ext, d, p, status, missing, flags)` |
| `cost_from_metric(snapshot, capacity_bps)` | Coût d’un `MetricSnapshot` : groupe données si `data_valid`, groupe qualité si `qos_valid` |
| `arc_weight(q, r, λ)` | `w_e` ; avec λ = 0 le risque est ignoré, même inconnu |
| `path_arcs(["h1","s1","s2","s4","h2"])` | `["s1->s2", "s2->s4"]` |
| `path_cost(arcs, poids)` | `C(P)`, `None` si un poids manque |
| `load_transit_arcs()` | 8 arcs de `config/topology.json` (`entity_id`, capacité) |

`status` : `OK` ; `INCOMPLETE` (arc en service, coût inconnu) ; `DOWN` (drapeau
`link_down` : arc à retirer du graphe). Une valeur absente n’est **jamais**
remplacée par zéro : le coût devient `None` et `missing` dit pourquoi.

`flow_bps > data_bps` : jusqu’à 10 % d’écart (compteurs lus à des instants
voisins), la différence est bornée à 0 (`flow_above_data_clipped`). Au-delà, les
compteurs sont incohérents et le coût est `None` (`flow_exceeds_data`). La valeur
de 10 % vient du run réel `ctl0203-A-01` (iperf3 5 Mbit/s seul sur A) : la gigue
atteint 6,8 % en régime établi et 35 % dans la fenêtre d’arrêt. Voir
[results/rsk-04](../../results/rsk-04/README.md).

`config_hash` (`catalogue_hash`) est calculé sur les octets LF stockés dans Git.
Une copie Windows du dépôt donne donc la même empreinte que le laboratoire.

## Vérifier

```bash
python -m unittest tests.unit.test_qos_cost -v
```

Les tests reproduisent le tableau « Vérifier le coût sur des cas simples » :
0,082 / 0,202 ; J = 0,164 / 0,404 ; F6 0,282 et J = 0,364 ; F12 1,002 et
J = 1,084 (gain 62,7 %) ; F6 avec risque 0,8 et λ = 0,5 : J_RD(A) = 1,564
(gain 74,2 %) ; retour vers A seulement si R ≤ 0,1331.
