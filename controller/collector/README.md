# controller/collector

Responsable : Oussema. Tâches : CTL-01 à CTL-05.

Mesures par arc, `flow_bps`, sondes et validité, publiées en `MetricSnapshot`
toutes les 2 s pour les 8 arcs de transit de `config/topology.json`.

## Fichiers

| Fichier | Tâche | Rôle |
|---|---|---|
| `catalog.py` | CTL-01 | Lit le catalogue : 8 arcs, DPID, ports, capacités, `config_hash`. |
| `inventory.py` | CTL-01 | Compare switches/ports observés en OpenFlow 1.3 au catalogue. |
| `counters.py` | CTL-02 | Deltas de compteurs, retrait des sondes, `flow_bps`. |
| `probes.py` | CTL-03 | Format des sondes, numéros, délai corrigé, pertes, calibration. |
| `snapshot.py` | CTL-04 | `MetricSnapshot`, validité, vide / remplacé / silence / panne. |
| `app.py` | CTL-01→04 | Application OS-Ken (connexions, scrutation, sondes, publication). |
| `run.py` | — | Point de lancement (os-ken ≥ 5 ne fournit plus `osken-manager`). |

## Lancer dans la VM du laboratoire

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r controller/requirements.txt
P11_RUN_ID=pilote-01 \
P11_METRICS_OUT=results/raw/pilote-01/metrics.jsonl \
P11_INVENTORY_OUT=results/raw/pilote-01/inventory.json \
python -m controller.collector.run --port 6653
```

Puis démarrer la topologie (INF-02) avec le contrôleur distant `127.0.0.1:6653`.
Variables : `P11_TOPOLOGY`, `P11_RUN_ID`, `P11_METRICS_OUT`, `P11_EVENTS_OUT`,
`P11_T0_MONOTONIC_S` (voir plus bas),
`P11_INVENTORY_OUT`, `P11_WINDOW_S` (2), `P11_PROBES_PER_WINDOW` (4),
`P11_PROBES` (1), `P11_COLLECT` (1), `P11_PROBE_OFFSETS_MS` (JSON par arc ou chemin
d’un fichier de calibration, p. ex. `results/ctl-02-03/calibration.json`).

## Horloge commune et événements (contrat avec le runner EVA-02)

- `P11_T0_MONOTONIC_S` : origine des temps du run, fournie par le runner
  (`repr(time.monotonic())`). Le collecteur la reprend telle quelle : sous Linux
  `CLOCK_MONOTONIC` est commun à tous les processus de la machine. Tous les
  `t_monotonic_s` (snapshots et événements) valent alors `time.monotonic() − t0`,
  dans la même base que les `t_run_s` du runner.
- Sans cette variable, l’origine est le démarrage du collecteur (usage seul).
- Une valeur non numérique, négative, infinie ou dans le futur arrête le
  collecteur (`ClockError`) : on ne mélange jamais deux bases de temps.
- `P11_EVENTS_OUT` : fichier JSONL des événements `port_status` (commutateur,
  port, `down`, arcs concernés), horodatés dans la même base. `ctl05_check.py
  --events` en déduit l’instant de coupure et de rétablissement.

## Choix de mesure

- **Octets de données** : compteur `tx` du port de sortie de l’arc sur le switch
  source (là où `tc` applique le profil). L’entrée du switch destination n’est
  jamais ajoutée : pas de double compte.
- **Hors sondes** : les octets/paquets envoyés par PacketOut sur ce port entre
  les deux relevés sont retranchés.
- **Intervalle** : `duration_sec/nsec` du switch, pas l’heure de réception.
- **`flow_bps`** : entrées de flux h1↔h2 du switch source qui sortent par le
  port de l’arc (classement par correspondance IP, indépendant des cookies).
  Service sur l’autre branche → 0 mesuré, drapeau `service_not_on_arc`.
- **`utilization`** = `data_bps / capacity_bps` borné à [0, 1]. Le retrait de la
  part du service reste dans le coût QoS (RSK-01).
- **Sondes** : trame Ethernet 64 o, ethertype `0x88b5`, sur **tous** les arcs
  (branche inutilisée comprise). Règle priorité 300 sur le switch destination,
  `in_port` = port d’entrée de l’arc → contrôleur ; cookie `0x5031…0003`.
  Délai = `t_recv − t_send − RTT_echo(src)/2 − RTT_echo(dst)/2 − offset`.
  Une sonde est comptée due 1 s après son envoi ; une réponse tardive est perdue.

## Validité

| Situation | Valeurs | Drapeau | Validité |
|---|---|---|---|
| Fenêtre vide | `data_bps = 0` | `empty_window` | données valides |
| Compteur remplacé | `null` | `counter_replaced` | invalide |
| Pas de réponse depuis > 2 fenêtres | `null` | `stats_silent` | invalide |
| Réponse entre 1,5 et 2 fenêtres | `null` | `stale` | invalide |
| Port en panne (PortStatus) | `null` | `link_down` | invalide |
| Switch déconnecté | `null` | `switch_disconnected` | invalide |
| Aucune sonde revenue | `delay = null`, `loss = 1` | `probes_all_lost` | QoS invalide |
| Écho absent | `delay = null` | `echo_missing` | QoS invalide |

Un zéro n’est jamais une valeur de remplacement. `valid = data_valid et qos_valid`.

## Vérifier

```bash
python -m unittest discover -s tests/unit -p 'test_collector*.py' -v
python -m unittest discover -s tests/integration -p 'test_ctl05*.py' -v   # ~45 s, os-ken requis
```

Le second test lance le vrai contrôleur OS-Ken face à quatre **faux switches
OpenFlow 1.3 synthétiques** (`tests/integration/fake_of13_lab.py`). Il valide la
chaîne logicielle, pas le réseau : ses chiffres ne sont pas des mesures.

## Reste à valider sur le laboratoire réel

- CTL-01 : connexion des 4 OVS de INF-02 + `inventory.json` avec `"ok": true`.
- CTL-02 et CTL-03 : validés sur le laboratoire réel le 30/11, voir
  [`results/ctl-02-03`](../../results/ctl-02-03/README.md). Lancer les essais
  avec `P11_PROBE_OFFSETS_MS=results/ctl-02-03/calibration.json`.
- CTL-05 : run avec coupure INF-04, puis
  `python tests/integration/ctl05_check.py metrics.jsonl --cut-at T1 --restore-at T2`.
- À confirmer en COM-01 : `direction` = `s2>s4`, cookie des sondes avec FM-02.
