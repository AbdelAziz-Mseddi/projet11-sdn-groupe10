# Rapport final · Infrastructure du réseau émulé

Contribution d’Abdelaziz Mseddi · Groupe 10

## Environnement et topologie

Le laboratoire tourne dans une VM Ubuntu Server 24.04.5 LTS hébergée sur Linux
avec QEMU et KVM. La VM utilisée pour les premiers essais dispose de
2 processeurs virtuels, 4 Gio de RAM et d’un disque de 20 Gio. Mininet 2.3.0
crée les hôtes et les liens virtuels. Open vSwitch 3.3.9 assure la commutation en
OpenFlow 1.3. Cet environnement a servi aux essais courts. Les ressources
nécessaires à la campagne complète restent à confirmer au pilote.

Le laboratoire lit le [catalogue de topologie](../../config/topology.json)
pour créer quatre hôtes, quatre commutateurs et huit liens. Les chemins
prévus pour le service `h1 ↔ h2` sont A, via `s1–s2–s4`, et B, via
`s1–s3–s4`. Le trafic de test `h3 → h4` transite par `s2–s4` sur le lien
`L24`. Le script relève les adresses IPv4 et MAC dans les hôtes, les
identifiants et numéros de ports dans les commutateurs et le voisin physique
de chaque interface virtuelle. Les observations sont comparées au catalogue.
Voir l’[inventaire INF-02](../../results/inf-02/inventaire.json).

## Réglage des liens et panne

| Liens | Capacité configurée par sens | Délai ajouté par sens | File |
|---|---:|---:|---:|
| L12 et L24 | 10 Mbit/s | 2 ms | 50 paquets |
| L13 et L34 | 10 Mbit/s | 5 ms | 50 paquets |
| H1 à H4 | 100 Mbit/s | 0 ms | 100 paquets |

Une file Netem est appliquée à chaque interface de sortie. Les 16 profils
sont relus dans Linux. La MTU est de 1 500 octets et aucun délai variable ni
perte aléatoire n’est ajouté au profil nominal. Les associations IPv4–MAC
sont statiques pour `h1/h2` et `h3/h4`. Les hôtes du laboratoire n’ont pas de
route par défaut.

Le scénario de panne coupe puis rétablit les interfaces `s2-eth2` et
`s4-eth1` de `L24`. Le laboratoire relève leurs drapeaux Linux, leur état
OpenFlow et leurs profils et conserve un reçu horodaté à chaque transition.
Le contrôleur décidera du chemin à utiliser à partir de ses propres
observations.

## Résultats des essais d’infrastructure

| Essai | Observation |
|---|---|
| Installation initiale | Ping de référence réussi avec 2 réponses sur 2. La reproduction indépendante est demandée dans la [PR INF-01](https://github.com/AbdelAziz-Mseddi/projet11-sdn-groupe10/pull/1). |
| Délais nominaux | 10 pings reçus sur chaque branche. Temps aller-retour moyen de 9,114 ms sur A et 21,016 ms sur B, avec des règles ICMP temporaires. [Relevé INF-03](../../results/inf-03/profils-observes.json). |
| Coupure et retour de L24 | A a reçu 3 réponses sur 3 avant la coupure, 0 sur 3 pendant, puis 3 sur 3 après. B a reçu 3 réponses sur 3 pendant la coupure. Règles ICMP temporaires. [Reçu INF-04](../../results/inf-04/panne-l24.json). |
| Reproductibilité | Deux lancements ont donné le même inventaire. Le nettoyage a libéré les ponts et interfaces du projet et arrêté les processus de ses hôtes. [Relevé INF-05](../../results/inf-05/reproductibilite.json). |
| Connexion du contrôleur (CTL-01) | OS-Ken 5.0.0 sur Python 3.12 a reçu les descriptions de ports des quatre OVS en OpenFlow 1.3. Les descriptions correspondent à l’inventaire et les événements de coupure et de retour ont été reçus sur les deux ports de L24. [Relevé CTL-01](../../results/ctl-01/openflow-reel.json). |
| Prévalidation INT-01 | Les plans A et B de Nour, appliqués temporairement dans Open vSwitch, ont donné 3 réponses sur 3 dans chaque sens. Les compteurs confirment les chemins. Pendant le passage manuel A → B, `h3 → h4` est resté sur L24 avec 346 datagrammes reçus et aucune perte. [Relevé INT-01](../../results/int-01/prevalidation.json). |
| Essai INT-01 via OS-Ken | L’adaptateur d’essai a envoyé les plans de Nour via OpenFlow 1.3. Les quatre OVS ont répondu aux barrières. Les pings et compteurs confirment A puis B. Pendant le changement de branche, le flux UDP est resté sur L24 avec 346 datagrammes reçus et aucune perte. [Relevé via OS-Ken](../../results/int-01/essai-osken.json). |

Les deux essais ne mesurent pas une décision de routage automatique. Il reste
à rejouer INT-01 avec l’installateur final du Flow Manager et à faire relire
les résultats par Nour et Oussema. La campagne complète évaluera également
le débit sous charge et le comportement pendant les bascules.
