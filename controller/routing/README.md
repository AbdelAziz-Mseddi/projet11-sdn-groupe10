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
| `cost.py` | `q_e`, `w_e = q_e + λ·r_e`, `J(X) = C(aller) + C(retour)`, risque des transits | RTE-01 |
| `engine.py` | Machine d’états : garde-fous, panne, NO_PATH, décisions, réconciliation, `routing_log` | RTE-02 à RTE-05 |

## Utilisation

```python
from controller.routing import (RoutingConfig, RoutingEngine, build_branches,
                                build_window, arc_index, arc_capacities, load_topology)

topo = load_topology("config/topology.json")
engine = RoutingEngine(build_branches(topo),
                       RoutingConfig.from_topology(topo, lam=0.5),  # Q : lam=0
                       run_id, config_hash)

# Toutes les 2 s, à partir des MetricSnapshot et RiskSnapshot (liens) :
w = build_window(t, metrics, risks, arc_index(topo), arc_capacities(topo))
step = engine.on_window(w)            # step.decision : RouteDecision ou None
engine.on_link_status("L24", False, t)   # événement PortStatus
engine.on_install_result(result, t)      # InstallResult du Flow Manager
```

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

- **Kallel (RSK-01, RSK-03)** : `cost.qos_cost` et `cost.arc_risks` reprennent
  les formules du dossier pour tester le routeur. Quand `controller/qos` et
  `controller/risk` existeront, les deux doivent donner les mêmes exemples
  (0,164 / 0,404 ; 1,084 ; 1,564). `risk_cost` de RouteDecision vaut `λ·Σ r_e`.
- **Oussema (CTL-04)** : un `flow_bps` à `null` rend le coût de l’arc inconnu
  (pas de zéro implicite). Confirmer que la collecte publie `0` sur les arcs
  sans service.
- **Nour (FM-03/FM-04)** : `NO_PATH` est acquitté par un `InstallResult`
  `UNAVAILABLE`. Une panne pendant une installation attend le résultat (ou le
  délai de 2 s) avant une nouvelle décision.

## Vérifier

```bash
python -m unittest tests.unit.test_routing -v
```

Les 29 tests utilisent des valeurs synthétiques tirées des exemples analytiques
du dossier. Ils ne valent pas preuve d’intégration : INT-03 reste à réaliser
avec le réseau émulé, la collecte et le Flow Manager.
