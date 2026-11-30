# CTL-05 · collecte face à la coupure de L24 (laboratoire réel)

Run `ctl05-reel-01`, 30/11/2026. Ubuntu 24.04.5, Mininet 2.3.0, OVS 3.3.9,
os-ken 5.0.0. Collecteur + Flow Manager (FM-02, branche A), sondes calibrées
(`P11_PROBE_OFFSETS_MS=results/ctl-02-03/calibration.json`), laboratoire
`sudo /usr/bin/python3 -m lab run --controller`.

Procédure dans `mininet>` : 20 s à vide, `link s2 s4 down`, 20 s,
`link s2 s4 up`, 20 s, `exit`.

Fichiers : `metrics.jsonl` (snapshots), `events.jsonl` (événements de port,
`P11_EVENTS_OUT`, même base de temps), `resume.json` (sortie du vérificateur).

```bash
python tests/integration/ctl05_check.py results/ctl-05/metrics.jsonl \
  --events results/ctl-05/events.jsonl --summary-out results/ctl-05/resume.json
```

| Élément | Résultat |
|---|---|
| Coupure / rétablissement (événements) | 41,29 s / 66,12 s |
| Fenêtres complètes pendant la coupure | 10 / 10 (deux sens de L24 + 6 autres arcs) |
| L24 marqué `link_down` et invalide | 20 / 20 enregistrements |
| Autres arcs valides | 60 / 60 (100 %) |
| L24 valide après rétablissement | 6 / 6 (deux sens, 3 fenêtres) |
| Verdict | `expected_failure` |

Observation : sur `link s2 s4 down`, OVS envoie pour chaque port un bref
message « up » suivi du message « down ». Le collecteur suit l’état par port et
n’a pas fait réapparaître L24 ; le lecteur d’événements de `ctl05_check.py`
fait de même (test `test_ovs_up_then_down_pairs_are_not_a_restore`).
Les événements après 90 s correspondent à l’arrêt du réseau (`exit`).
