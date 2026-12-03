# INT-02 · Collecte intégrée (laboratoire réel)

Run `B1-Q-D-r01` du runner EVA-02 (profil D : coupure de L24 de 60 à 120 s,
300 s), 03/12/2026, Ubuntu 24.04.5, Mininet 2.3.0, OVS 3.3.9, os-ken 5.0.0,
contrôleur intégré (collecteur, Flow Manager, détecteur, risque, routage Q).
Révision `2016406` = `main` `66d5fa9` + #21 (horloge commune) + correctif
`flow_bps` (branche `fix/CTL-02-flow-bps-fenetre`). `config_hash`
`sha256:cd731d891fcf6c09` antérieur à COM-01, statut du runner `completed` (301,3 s).

```bash
sudo PYTHONPATH=$PWD/.venv/lib/python3.12/site-packages /usr/bin/python3 -m evaluation.runner.run \
  --plan evaluation/plan.json --run-id B1-Q-D-r01 --results "$HOME/int02-runs-5" \
  --prepare-command '/usr/bin/python3 -m evaluation.runner.mininet_d_adapter prepare' \
  --start-command '/usr/bin/python3 -m evaluation.runner.mininet_d_adapter start' \
  --inject-command '/usr/bin/python3 -m evaluation.runner.mininet_d_adapter inject' \
  --recover-command '/usr/bin/python3 -m evaluation.runner.mininet_d_adapter recover' \
  --stop-command '/usr/bin/python3 -m evaluation.runner.mininet_d_adapter stop'
python tests/integration/ctl05_check.py metrics.jsonl --events events.jsonl
```

Le contrôleur intégré a besoin de `requirements-dev.txt` (joblib, numpy,
scikit-learn) en plus de `controller/requirements.txt`.

## Critères INT-02

| Critère | Résultat |
|---|---|
| 8 arcs publiés | 149 fenêtres, les 8 arcs dans chacune, aucune lacune > 2,5 s |
| Sondes séparées | `flow_bps` hors sondes ; flow/data 0,86–1,23 sur 288 fenêtres chargées (médiane 1,00), max 5,84 Mbit/s |
| Collecte valable hors lien coupé | Autres arcs valides : 90/90 (référence), 186/186 (coupure), 534/534 (récupération) |
| Lien coupé signalé | L24 `link_down` 56/56 pendant la coupure, valide à nouveau 178/178 ensuite ; `ctl05_check` : `expected_failure` |
| Horloge commune | Coupure vue à 60,11 s par le collecteur et à 60,26 s par le runner (`P11_T0_MONOTONIC_S`) |

Les 8 enregistrements invalides à 300,95 s correspondent à l’arrêt du réseau
par le runner (tous les liens tombent), après la fin de l’essai.

## Correctifs trouvés par ces essais (collecteur)

Le Flow Manager change la branche du service toutes les ~12 s pendant l’essai.
À chaque changement, OVS réinstalle la même règle (même match) avec un autre
cookie et un autre port de sortie, en gardant son compteur d’octets. Trois
versions successives du collecteur ont été rejouées :

| Essai | `flow_bps` aux changements de route |
|---|---|
| v1–v2 | pics de 78 à 181 Mbit/s, puis 25 à 734 Mbit/s croissants (octets cumulés du run) |
| v3 | 145 à 736 Mbit/s : la règle change de port de sortie |
| v4 (ce relevé) | max 5,84 Mbit/s |

Correctifs (branche `fix/CTL-02-flow-bps-fenetre`) : identité d’une entrée sans
cookie, octets d’une règle réinstallée comptés en différence, base de
comparaison prise dans le relevé précédent du commutateur tous ports confondus.

## Observation pour RSK-01 / RTE-02 (hors collecteur)

Le routage Q prend 14 décisions `OPTIM_GAIN` en 300 s avec le seul flux du
service. Le délai de file créé par le service lui-même pénalise sa branche :

| Arc | Profil | Délai médian avec le service | Sans le service |
|---|---|---|---|
| s1→s2 | 2 ms | 19,7 ms | 1,5 ms |
| s1→s3 | 5 ms | 15,9 ms | 4,8 ms |

Exemple (génération 3, 36,95 s) : coût de la branche active 0,698, autre
branche 0,112, gain 0,84 → bascule ; la file suit le service et la bascule
inverse suit. Le coût retire déjà le service de la charge (`u_ext`) mais pas
du délai.

Fichiers : `resume.json`, `ctl05-resume.json`, `manifest.json` (runner),
`events.jsonl` (collecteur), `lab-link-events.jsonl` (runner),
`inventory.json`, `metrics-extrait-50-135s.jsonl`. Traces complètes hors Git.
