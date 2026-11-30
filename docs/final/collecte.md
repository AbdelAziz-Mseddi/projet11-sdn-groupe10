# Rapport final · Collecte des mesures et sondes

Contribution d’Oussema Ben Arfa · Groupe 10 · tâches CTL-01 à CTL-05

## Rôle dans la chaîne

Le collecteur est le premier maillon de la boucle de contrôle. Il observe les
quatre commutateurs en OpenFlow 1.3 et publie toutes les 2 s un `MetricSnapshot`
par arc de transit (8 arcs, liens d’accès exclus). Ces mesures alimentent le
détecteur (Ghaleb), le coût QoS et le risque (Kallel) puis le routage
(Seifeddine). Le code est dans [controller/collector](../../controller/collector).
Les calculs (`catalog`, `inventory`, `counters`, `probes`, `snapshot`) sont des
fonctions pures testables sans réseau ; `app.py` les branche sur OS-Ken 5.0.0 et
`run.py` sert de point de lancement (`python -m controller.collector.run`).

## Connexion et inventaire (CTL-01)

Au démarrage, le collecteur lit `config/topology.json`, accepte les connexions
OpenFlow 1.3 et compare les descriptions de ports reçues au catalogue : DPID,
version, ports attendus, ports inattendus et ports en panne. Le rapport
`inventory.json` vaut `"ok": true` seulement si les quatre commutateurs et tous
leurs ports sont conformes. Sur la VM de référence et sur une seconde machine,
les quatre OVS se connectent en OF1.3 et l’inventaire est conforme
([relevé CTL-01](../../results/ctl-01/openflow-reel.json)) ; les événements de
port de L24 sont reçus aux deux extrémités.

## Débits par arc et `flow_bps` (CTL-02)

Le débit d’un arc vient d’une seule source : le compteur `tx` du port de sortie
sur le commutateur source, là où `tc` applique le profil. Le port d’entrée du
commutateur destination n’est jamais ajouté, ce qui évite le double compte.
L’intervalle est tiré de la durée fournie par le commutateur et non de l’heure
de réception de la réponse. Les octets des sondes envoyées sur ce port entre
deux relevés sont retranchés. Un compteur qui recule signale un port remplacé :
la fenêtre est rejetée, jamais ramenée à zéro.

`flow_bps` est le débit propre du service : la somme des entrées de flux
h1↔h2 du commutateur source qui sortent par le port de l’arc. Le classement se
fait sur les adresses du service, indépendamment des cookies. Sur la branche
inutilisée, la valeur est un zéro mesuré, marqué `service_not_on_arc`.

Essai réel (FM-02, branche A, `iperf3 -b 5M` pendant 30 s) : iperf3 mesure
5,03 Mbit/s ; le collecteur mesure 5,21 Mbit/s de `flow_bps` sur s1→s2 et
s2→s4, et le même `data_bps`. L’écart de 3,5 % correspond aux en-têtes
Ethernet, IP et TCP comptés par OVS et non par iperf3. Les arcs de la branche B
restent à 0 ([preuves CTL-02/03](../../results/ctl-02-03/README.md)).

## Sondes actives (CTL-03)

Chaque arc, branche inutilisée comprise, reçoit quatre sondes par fenêtre : une
trame de 64 octets (ethertype `0x88b5`) envoyée en PacketOut sur le commutateur
source et renvoyée au contrôleur par une règle de priorité 300 sur le
commutateur destination. La trame porte un numéro de séquence et un identifiant
du run, ce qui écarte les doublons et les sondes d’un autre essai. Une sonde est
due 1 s après son envoi ; une réponse plus tardive est comptée perdue.

Le délai à sens unique vaut le temps aller-retour par le contrôleur, moins la
moitié du RTT d’écho OpenFlow de chaque commutateur, moins un biais résiduel par
arc. Le premier essai réel a montré un délai sous-estimé d’environ 2 ms : l’écho
partait avec les requêtes de statistiques et revenait retardé par leurs
réponses. L’écho part maintenant avec les sondes, et le RTT retenu est le
minimum des huit derniers. À vide, le biais résiduel restant est de +0,9 à
+1,5 ms selon l’arc (traitement PacketOut/PacketIn dans OVS). Il est enregistré
dans [calibration.json](../../results/ctl-02-03/calibration.json) et retranché
pendant les essais. L’écart entre les branches (environ 2,8 ms mesurés pour
3 ms prévus) est conservé.

## `MetricSnapshot` et validité (CTL-04)

Chaque snapshot respecte `contracts/MetricSnapshot.schema.json`
(`collective-1.1`) et porte `run_id` et `config_hash`. Les situations qui ne
doivent pas être confondues ont chacune leur drapeau :

| Situation | Valeurs | Drapeau | Validité |
|---|---|---|---|
| Fenêtre vide | `data_bps = 0` | `empty_window` | données valides |
| Compteur remplacé | `null` | `counter_replaced` | invalide |
| Aucune réponse depuis plus de 2 fenêtres | `null` | `stats_silent` | invalide |
| Réponse âgée de 1,5 à 2 fenêtres | `null` | `stale` | invalide |
| Port en panne | `null` | `link_down` | invalide |
| Commutateur déconnecté | `null` | `switch_disconnected` | invalide |
| Aucune sonde revenue | `delay = null`, `loss = 1` | `probes_all_lost` | QoS invalide |

Un zéro n’est jamais une valeur de remplacement. `valid` vaut
`data_valid et qos_valid`. Sur l’essai réel, les 664 fenêtres valides du réseau
en service ont été converties sans erreur par le module de variables du
détecteur.

## Collecte face à la panne (CTL-05)

`tests/integration/ctl05_check.py` classe une trace enregistrée autour d’une
coupure : panne attendue (les deux sens du lien marqués `link_down`, les six
autres arcs valides, retour des deux sens après rétablissement), collecte
globalement défaillante, panne non vue, lien non rétabli, ou trace
insuffisante. Une fenêtre n’est retenue que si elle contient les deux sens du
lien coupé et les six autres arcs : une trace tronquée ne peut pas réussir.

Le collecteur reprend l’origine des temps du runner (`P11_T0_MONOTONIC_S`) et
écrit les événements de port dans `P11_EVENTS_OUT` avec la même base ; le
vérificateur en déduit la coupure et le rétablissement en suivant l’état de
chaque port.

Essai réel (`ctl05-reel-01`, [preuve](../../results/ctl-05/README.md)) : L24
coupé de 41,3 s à 66,1 s. Sur les 10 fenêtres de la coupure, les deux sens de
L24 sont marqués `link_down` (20/20), les six autres arcs restent valides
(60/60) et L24 redevient valide dans les deux sens après le rétablissement.
Verdict : `expected_failure`. Un test de bout en bout avec de faux
commutateurs couvre aussi le cas des commutateurs muets (« collecte
globalement défaillante »).

## Vérification

```bash
python -m unittest discover -s tests/unit -p 'test_collector*.py' -v
python -m unittest discover -s tests/integration -p 'test_ctl05*.py' -v
```

Les tests unitaires couvrent les deltas, les unités, le retrait des sondes, les
compteurs remplacés, l’appariement des sondes, les pertes, la correction du
délai, la calibration et la validation de chaque snapshot contre le schéma JSON.

## Limites et travail restant

- Le biais des sondes dépend de la charge du contrôleur : la calibration est à
  refaire si la machine ou le nombre d’applications OS-Ken change.
- Sous saturation, la file `tc` retarde aussi les sondes : le délai mesuré
  inclut alors l’attente en file (18 ms observés sur s1→s2 à 5 Mbit/s), ce qui
  est voulu pour le coût QoS.
- Le cookie des règles de sonde est à aligner avec le Flow Manager (FM-04) pour
  qu’un nettoyage ciblé ne les supprime pas.
