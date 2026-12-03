# Rapport final · Infrastructure du réseau émulé

Contribution d’Abdelaziz Mseddi · Groupe 10

## Environnement et topologie

Le laboratoire tourne dans une VM Ubuntu Server 24.04.5 LTS hébergée sur Linux
avec QEMU et KVM. La VM utilisée pour les premiers essais dispose de
2 processeurs virtuels, 4 Gio de RAM et d’un disque de 20 Gio. Mininet 2.3.0
crée les hôtes et les liens virtuels. Open vSwitch 3.3.9 assure la commutation en
OpenFlow 1.3. Cet environnement a servi aux essais courts et au pilote de
300 secondes. Les besoins de la campagne complète restent à mesurer.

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
Le contrôleur choisit le chemin du service à partir de ses propres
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
| INT-01 avec le Flow Manager FM-02 | Deux sessions stables, une par branche. Les quatre commutateurs ont confirmé les règles, et les pings ont donné 3 réponses sur 3 dans chaque sens. Sur L24, `h3 → h4` a reçu 259 datagrammes sans perte dans chaque session. [Protocole et relevé FM-02](../../results/int-01/README.md). |

## Pilote intégré sous charge

Le 2 décembre 2026, le scénario de panne D a été exécuté avec la stratégie Q
sur la révision `66d5fa9` de `main`. Le pilote s’est terminé en 300,372 s et
le nettoyage du laboratoire a été vérifié. Le service `h1 ↔ h2` était sur A
au moment de la coupure. Les temps ci-dessous sont mesurés depuis le début
de l’essai.

| Événement | Temps | Observation |
|---|---:|---|
| Coupure de L24 | 60,067 s | Le collecteur a signalé le lien indisponible dans les deux sens. |
| Installation du chemin B | 60,221 s | Le contrôleur a déclenché une bascule pour panne physique. Les compteurs OpenFlow de `s3` ont ensuite montré des paquets dans les deux sens. |
| Rétablissement de L24 | 120,063 s | Les mesures sont redevenues valides dans les deux sens. |
| Premier retour sur A | 128,221 s | Le contrôleur a choisi A lors d’une optimisation. Les compteurs OpenFlow de `s2` ont ensuite confirmé le trafic dans les deux sens. |

Pendant la coupure, les 56 mesures de L24 ont été marquées `link_down`.
Les 168 mesures des six autres directions étaient valides. Les six mesures
de L24 vérifiées après rétablissement étaient également valides. Le débit
utile moyen reçu par `iperf3` sur le service était de 4,999 Mbit/s sur
l’ensemble de l’essai. Le contrôleur a aussi effectué quatre bascules
d’optimisation avant la coupure et dix après le rétablissement, premier
retour sur A compris.

Le [relevé du pilote](../../results/eva-02/pilote-q-d-main/README.md)
conserve l’empreinte de topologie utilisée avant COM-01
(`sha256:cd731d891fcf6c09`). Ces observations portent sur cette exécution
préparatoire. La campagne mesurera les résultats par stratégie et par scénario.

## Rejeu des contrôles avec l’empreinte COM-01

Le [reçu des contrôles INF-02 à INF-05](../../results/inf-05/rejeu-com01.json)
fixe la révision exécutée et l’empreinte `sha256:083f0d0cbb9c6c44`. Il
contient l’inventaire des quatre hôtes et quatre commutateurs, les 16
profils observés, les deux transitions de L24 et la comparaison de deux
lancements. Un nouveau venv a été créé avec les deux listes de dépendances
du dépôt. Le lancement manuel du contrôleur a enregistré les quatre
commutateurs, trois réponses au ping du service et le nettoyage du
laboratoire. Le [guide de déploiement](../../DEPLOIEMENT.md) reproduit ces
étapes.
