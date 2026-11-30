# controller/routing

Responsable : Seifeddine. Tâches : RTE-01 à RTE-05.

Le routeur choisit une branche commune A ou B pour `h1 <-> h2`, applique les
garde-fous de stabilité, traite la panne et émet des `RouteDecision`. Il ne
touche pas aux switches : le Flow Manager installe et répond par `InstallResult`.
Le module ne dépend pas d’OS-Ken ; il est testable sans Mininet.

## Fichiers

| Fichier | Rôle | Tâches |
|---|---|---|
| `topology.py` | Branches A/B, arcs aller/retour et liens depuis `config/topology.json` | RTE-01 |
| `cost.py` | `J(X) = C(aller) + C(retour)` à partir de `q_e` et `r_e` | RTE-01 |
| `engine.py` | Machine d’états : garde-fous, panne, NO_PATH, décisions, réconciliation, `routing_log` ; adaptateur `window_from_view` | RTE-02 à RTE-05 |

`q_e` (RSK-01) et `r_e` (RSK-03) viennent de `controller.qos` et
`controller.risk` (Kallel). Le routeur ne recalcule ni le coût d’un arc ni le
risque des transits ; il somme `w_e = q_e + λ·r_e` sur les deux sens.

## Utilisation

```python
from controller.risk import RiskQosService
from controller.risk.strategy import strategy
from controller.routing import (RoutingConfig, RoutingEngine, arc_index, build_branches,
                                down_links, load_topology, window_from_view)

topo = load_topology("config/topology.json")
arcs = arc_index(topo)                       # "s2->s4" -> "L24:s2>s4"
svc = RiskQosService("RD30", run_id=run_id, config_hash=config_hash)
engine = RoutingEngine(build_branches(topo),
                       RoutingConfig.from_topology(topo, lam=strategy("RD30").lam),
                       run_id, config_hash)

# Toutes les 2 s, après svc.on_metric(...) et svc.on_anomaly(...) :
view = svc.tick(t)
for link in down_links(view, arcs):          # arcs DOWN signalés par la collecte
    engine.on_link_status(link, False, t)
step = engine.on_window(window_from_view(view, arcs))   # RouteDecision ou None

engine.on_link_status("L24", False, t)       # événement PortStatus OpenFlow
engine.on_install_result(result, t)          # InstallResult du Flow Manager
```

Un coût QoS périmé (`stale`) et un risque invalide ou périmé sont inconnus pour
le routeur : l’optimisation est bloquée sur la branche concernée. Le retour d’un
lien est signalé par `on_link_status(link, True, t)`.

`engine.decisions` et `engine.routing_log` alimentent `decisions.csv` et
`routing_log.jsonl` (`write_jsonl`). Chaque enregistrement du journal donne les
coûts conjoints, le candidat, les confirmations, l’attente et l’action retenue.

## Règles appliquées (dossier de conception p. 22-26)

- Coût conjoint aller + retour sur le même instantané ; arrondi 10⁻⁶,
  tolérance 10⁻⁹ ; égalité → branche courante ; démarrage → A préférée.
- Bascule ordinaire : gain ≥ 10 %, même candidat sur 2 fenêtres consécutives
  valides (écart ≤ 3 s), 10 s depuis la dernière bascule installée avec succès.
  Une donnée invalide ou un risque périmé remet la confirmation à zéro.
- Une seule génération en attente. Une décision n’est active qu’après un
  `InstallResult` SUCCESS + PASSED dont `active_generation` et `active_paths`
  correspondent. Une réponse d’une génération plus ancienne est ignorée.
- Panne du chemin actif : bascule immédiate (`PHYS_FAILURE`), ou
  `STALE_FALLBACK` dégradé si la branche restante n’a pas de mesure fiable.
  Aucune branche : `NO_PATH`, coûts et `new_path` à `null`, émis une fois.
- Lien revenu : réadmis après 2 fenêtres où ses deux arcs sont mesurés.
- Résultat attendu sous 2 s ; à expiration l’ancien chemin n’est pas supposé
  actif. Nouvel essai après 10 s ; après 3 échecs consécutifs, état d’erreur
  (`error_hold`) jusqu’à un succès réconcilié ou `reset_error()`.

## Points à valider avec les autres membres

- **Kallel (RSK-01 à RSK-05)** : le routeur consomme `RiskQosView`. Les
  exemples du dossier (0,164 / 0,404 ; 1,084 ; 1,564 ; retour pour R ≤ 0,133)
  sont retrouvés avec `controller.qos.qos_cost` et `controller.risk.aggregate`.
  `risk_cost` de RouteDecision vaut `λ·Σ r_e`. Les traces RSK-05 utilisent
  encore `ReferenceGuards` ; elles peuvent maintenant être rejouées avec
  `RoutingEngine`.
- **Nour (FM-03/FM-04)** : `NO_PATH` est acquitté par un `InstallResult`
  `UNAVAILABLE`. Une panne pendant une installation attend le résultat (ou le
  délai de 2 s) avant une nouvelle décision.

## Vérifier

```bash
python -m unittest tests.unit.test_routing -v
```

Les 31 tests utilisent des valeurs synthétiques tirées des exemples analytiques
du dossier.

Prévalidation hors ligne d’INT-03 (détecteur, QoS/risque et routeur réels ;
mesures et Flow Manager simulés) :

```bash
python tests/integration/int03_offline.py --out results/int-03
python -m unittest tests/integration/test_int03_offline.py -v
```

Résultats : [results/int-03](../../results/int-03/README.md). Ce n’est pas une
preuve réseau : INT-03 reste à rejouer avec le réseau émulé, la collecte et le
Flow Manager réels.
