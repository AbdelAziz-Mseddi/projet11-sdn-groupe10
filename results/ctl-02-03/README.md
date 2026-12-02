# CTL-02 et CTL-03 · validation sur le laboratoire réel

Machine : Ubuntu 24.04.5, Mininet 2.3.0, OVS 3.3.9, os-ken 5.0.0 (Python 3.12).
Lancement : collecteur + Flow Manager (FM-02, branche A) dans le même processus,
laboratoire `sudo /usr/bin/python3 -m lab run --controller`. 4 switches OF1.3,
inventaire `"ok": true` (`inventory-A.json`).

## CTL-02 · débits et `flow_bps` (run `ctl0203-A-01`)

`h1 iperf3 -c 10.11.0.12 -t 30 -b 5M` sur la branche A : iperf3 mesure 5,03 Mbit/s
(émetteur) et 4,99 Mbit/s (récepteur). Fenêtres 84–114 s (`ctl02-resume.json`) :

| Arc | data_bps (médiane) | flow_bps (médiane) |
|---|---|---|
| s1->s2 | 5,21 Mbit/s | 5,21 Mbit/s |
| s2->s4 | 5,22 Mbit/s | 5,20 Mbit/s |
| s2->s1 (ACK) | 0,12 Mbit/s | 0,12 Mbit/s |
| s1->s3, s3->s4 (branche B) | 0 | 0 (`service_not_on_arc`) |

L’écart de ~3,5 % avec iperf3 correspond aux en-têtes Ethernet/IP/TCP, que les
compteurs OVS incluent et qu’iperf3 exclut. `data_bps` ≈ `flow_bps` sur les arcs du
service : pas de double compte, sondes retranchées. Aucune perte de sonde.
Fenêtres invalides seulement avant la connexion des switches et après `exit`.
Extrait 70–130 s : `metrics-A-extrait.jsonl` (trace complète non versionnée).

## CTL-03 · calibration des sondes (run `ctl0203-A-02`)

Premier essai : écho OpenFlow envoyé avec les requêtes de statistiques → RTT
d’écho gonflé → délai sous-estimé d’environ 2 ms. Correction : écho envoyé avec
les sondes, RTT = minimum des 8 derniers. Second essai à vide (60 s,
`metrics-A-calib.jsonl`) :

| Arcs | Profil tc | Médiane mesurée | Biais |
|---|---|---|---|
| L12, L24 (A) | 2 ms | 3,05 – 3,38 ms | +1,05 à +1,38 ms |
| L13, L34 (B) | 5 ms | 5,89 – 6,49 ms | +0,89 à +1,49 ms |

Toutes les branches sont sondées, y compris la branche B inutilisée. L’écart B − A
(~2,8 ms pour 3 ms prévus) est conservé. Le biais résiduel (traitement
PacketOut/PacketIn dans OVS, non vu par l’écho) est enregistré par arc dans
`calibration.json` et retranché avec `P11_PROBE_OFFSETS_MS=results/ctl-02-03/calibration.json`.
Dispersion p10–p90 d’environ ±0,7 ms.

## Correctif `flow_bps` (relecture RSK-04, #27)

Kallel a observé que `flow_bps / data_bps` variait de 0,76 à 1,35 sur les arcs du
service : les octets des entrées de flux étaient divisés par l’intervalle du
*port*, alors que la réponse de statistiques de flux n’arrive pas au même
instant. Chaque entrée est maintenant rapportée à la variation de sa propre
durée. Même essai iperf3 5 Mbit/s sur la branche A (`flow-bps-correctif.json`) :

| Arc | flow/data avant (`ctl0203-A-01`) | flow/data après (`ctl02-flowfix-01`) | `u_ext` max avant → après |
|---|---|---|---|
| s1→s2 | 0,76 – 1,52 | 0,96 – 1,04 | 0,127 → 0,020 |
| s2→s4 | 0,77 – 1,54 | 0,97 – 1,04 | 0,121 → 0,018 |

Extrait de la trace : `metrics-flowfix-extrait.jsonl`.
