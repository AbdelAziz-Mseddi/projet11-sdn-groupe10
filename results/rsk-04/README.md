# RSK-04 · Mesures réelles dans le coût QoS et la mémoire du risque

**Données réelles du laboratoire**, rejouées hors ligne. Les fichiers
`MetricSnapshot` enregistrés par le collecteur (Oussema) sur Mininet 2.3.0,
OVS 3.3.9 et os-ken 5.0.0 passent fenêtre par fenêtre dans le détecteur à
seuils (`DetectionService`, rôle actif), dans `RiskQosService` (RSK-01 à
RSK-04), puis dans l’adaptateur du routeur (`controller.routing.window_from_view`).
C’est le même enchaînement que `controller.integration.ControllerLoop`.

| Champ | Valeur |
|---|---|
| Entrées | `results/ctl-05/metrics.jsonl` (run `ctl05-reel-01`), `results/ctl-02-03/metrics-A-extrait.jsonl` (`ctl0203-A-01`), `results/ctl-02-03/metrics-A-calib.jsonl` (`ctl0203-A-02`) |
| config_hash | `sha256:cd731d891fcf6c09`, identique dans les trois runs et dans le catalogue |
| Révision du code | `adafca9` (branche `feat/RSK-04-donnees-reelles`) |
| Commande | `python tests/integration/rsk04_real_data.py --out results/rsk-04` |
| Vérification | `python -m unittest tests/integration/test_rsk04_real_data.py -v` (8 tests) |
| Environnement | Windows 11, Python 3.11.9, `requirements-dev.txt` |
| Fichier | `verification-donnees-reelles.json` |

## Résultats

| Convention des exemples | Données réelles |
|---|---|
| Contrat | 1 048 enregistrements, 0 erreur de contrat, 0 rejet ; 1 310 `RiskSnapshot` conformes au schéma |
| Coût à vide = 0,041 (2 ms) / 0,101 (5 ms) | Médianes sur 15 fenêtres de `ctl05-reel-01` (sondes calibrées) : 0,034–0,045 sur A, 0,094–0,097 sur B ; écart ≤ 0,008 sur les 8 arcs |
| Le service ne se pénalise pas | iperf3 5 Mbit/s sur A : utilisation médiane 0,52 des arcs du service, charge extérieure `u_ext` médiane 0,0004 |
| Arc coupé = `DOWN`, pas une mesure manquante | Coupure de L24 : 22/22 enregistrements `DOWN` ; 66/66 enregistrements des autres arcs utilisables ; le routeur voit seulement `L24` coupé ; aucun arc `INCOMPLETE` |
| Le risque gèle sans s’effacer | L24 : 22 fenêtres invalides pour le détecteur, risque conservé (0,0), nœuds s2 et s3 non périmés |
| Retour de L24 | Utilisable par le routeur à 68,25 s (rétablissement à 66,12 s ; la fenêtre de 66,25 s n’a reçu aucune sonde) |
| Absent ≠ zéro | Avant la connexion des switches : 4 fenêtres `INCOMPLETE`, aucun coût ni risque publié |
| Aucune fausse alerte | 0 alerte confirmée sur les trois essais bénins ; risque connu et nul |

## Corrections apportées par les données réelles

- **Tolérance `flow_bps > data_bps` : 5 % → 10 %.** En régime établi, le débit
  du service dépasse le débit du port jusqu’à 6,8 %. À 5 %, 9 fenêtres normales
  devenaient `INCOMPLETE`, ce qui remet à zéro la confirmation du routeur. À
  10 %, seule la fenêtre d’arrêt d’iperf3 (114,25 s, écart de 35 %) est déclarée
  incohérente.
- **`config_hash` indépendant des fins de ligne.** Une copie Windows du dépôt
  (`core.autocrlf`) donnait `sha256:b004185a37607ba7`. Le hash est maintenant
  calculé sur les octets LF stockés dans Git, comme au laboratoire.

## Points ouverts chez les producteurs

- **CTL-02 (Oussema).** `flow_bps` est divisé par l’intervalle du *port* et non
  par celui des entrées de flux. Sur le run iperf3, le rapport flow/data varie de
  0,76 à 1,35 sur les mêmes arcs. À 90,25 s, `flow_bps` vaut 3,94 Mbit/s pour
  5,21 Mbit/s de données : le coût voit une charge extérieure fictive
  (`u_ext` = 0,127, +0,038 sur `q`). Un manque de cette nature ne peut pas être
  détecté côté coût ; il se corrige dans `flow_rate()`.
- **DET-03 (Adem).** Le détecteur exige `valid` au lieu de `data_valid`. Ce cas
  est observé à 66,25 s sur `s2->s4` et `s4->s2` (`probes_all_lost`) : la fenêtre
  est écartée et le risque gèle. Sous une vraie attaque, l’alerte serait perdue.

## Ce qui n’est pas couvert

Aucun essai réel avec perturbation (F6, F12, I) n’est encore disponible. Le
chemin « alerte réelle → mémoire → risque > 0 » n’est donc vérifié que sur des
entrées synthétiques (RSK-02, RSK-05, DET-05). Les délais du run
`ctl0203-A-01` datent d’avant la correction de l’écho (CTL-03) : ses coûts
servent au retrait du service, pas à la comparaison avec les exemples.
