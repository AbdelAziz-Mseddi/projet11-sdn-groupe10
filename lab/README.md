# Laboratoire Mininet

Responsable — Abdelaziz · INF-01 à INF-05

## Démarrage rapide

Dans la VM Ubuntu, vérifier que Mininet, Open vSwitch et `ethtool` sont
installés, puis se placer à la racine du dépôt. Les commandes suivantes se
lancent dans la VM.

| Action | Commande |
|---|---|
| Ouvrir le réseau et le terminal Mininet | `sudo /usr/bin/python3 -m lab run` |
| Afficher l’inventaire observé en JSON et arrêter le réseau | `sudo /usr/bin/python3 -m lab check` |
| Couper puis rétablir L24 et afficher les reçus | `sudo /usr/bin/python3 -m lab fault` |
| Vérifier le nettoyage après un arrêt | `sudo /usr/bin/python3 -m lab verify-clean` |
| Comparer deux lancements avec leurs profils | `sudo /usr/bin/python3 -m lab reproduce` |

Le démarrage applique les profils réseau par défaut. Dans `mininet>`, tape
`nodes` ou `links` pour inspecter le réseau et `exit` pour l’arrêter.
Le laboratoire libère les interfaces et les ponts et termine les processus
lancés dans ses hôtes virtuels. Un arrêt par `SIGTERM` suit le même nettoyage.
Un seul lancement via `python3 -m lab` peut être actif à la fois.

Pour travailler avec le contrôleur, le lancer d’abord dans un autre terminal
de la même VM, puis utiliser `sudo /usr/bin/python3 -m lab run --controller`.
Le laboratoire utilise l’adresse du catalogue (`127.0.0.1:6653`) et attend les
quatre connexions OpenFlow. Si elles ne sont pas prêtes, la commande signale
l’erreur et nettoie le réseau. Le lancement d’OS-Ken et la connectivité de bout
en bout sont à vérifier avec le contrôleur du projet.

Le [relevé INF-05](../results/inf-05/reproductibilite.json) confirme deux
inventaires identiques et le nettoyage après chaque lancement. Le futur
script d’essai peut réutiliser `lab.runtime.active_lab(catalogue)` comme bloc
`with` pour récupérer le réseau et l’inventaire.

## Créer et vérifier la topologie

Depuis la racine du dépôt **dans la VM Ubuntu**, avec Mininet et Open vSwitch
installés, lancer :

```bash
sudo /usr/bin/python3 -m lab.topology
```

Le script lit [le catalogue réseau](../config/topology.json). Il crée quatre
hôtes, quatre commutateurs Open vSwitch et huit liens avec des ports explicites.
Il relève les adresses IPv4 et MAC dans les hôtes, lit les identifiants des
commutateurs et les ports OpenFlow dans Open vSwitch, puis vérifie les deux
extrémités de chaque lien. Il imprime un inventaire JSON si les vérifications
passent et supprime le réseau avant de quitter.

Pour entrer dans le terminal Mininet et explorer le réseau :

```bash
sudo /usr/bin/python3 -m lab.topology --cli
```

Dans le terminal `mininet>`, `nodes` affiche les hôtes et les commutateurs,
`links` affiche les connexions, et `exit` arrête le réseau. Les commutateurs
démarrent en mode sécurisé (OpenFlow 1.3). Le ping du service sera vérifié
après l’installation de ses règles de transfert.

## Preuve du prototype INF-02

L’[inventaire observé](../results/inf-02/inventaire.json) a été obtenu dans la VM
Ubuntu 24.04.5 avec Mininet 2.3.0 et Open vSwitch 3.3.9. Deux lancements
successifs ont donné le même inventaire. Après le test, `sudo ovs-vsctl list-br`
était vide et aucune interface du projet ne restait dans le réseau de la VM.

La comparaison du catalogue observé fait partie de la validation INF-02 après
la revue d’INF-01 et l’accord sur les contrats de COM-01.

## Appliquer les profils et les voisins statiques

Dans la VM, vérifier la présence d’`ethtool` (`sudo apt install ethtool` si
nécessaire), puis lancer depuis le dépôt :

```bash
sudo /usr/bin/python3 -m lab.topology --profiles
```

L’option `--cli` peut être ajoutée pour inspecter la topologie active. Le script
installe une file Netem par interface de sortie, puis relit les délais, débits,
limites de file et MTU depuis Linux. La branche A ajoute 2 ms par lien de
transit et par sens, la branche B 5 ms. Les liens d’accès ne rajoutent aucun
délai. GRO, GSO et TSO sont désactivés sur les interfaces créées pour
l’essai. Les hôtes ont des voisins ARP permanents par paire (`h1/h2` et
`h3/h4`) et aucune route par défaut.

Le [relevé INF-03](../results/inf-03/profils-observes.json) contient les 16
profils et les voisins observés. Un essai de 10 pings par branche avec des règles
ICMP temporaires pour `h1/h2` a donné **9,114 ms sur A** et **21,016 ms sur B**
en moyenne, pour des délais ajoutés prévus de 8 ms et 20 ms. Les règles
temporaires disparaissent avec le réseau. La mesure du débit en charge et la
validation via le contrôleur relèvent des essais d’intégration.

Documentation [Netem](https://man7.org/linux/man-pages/man8/tc-netem.8.html).

## Couper et rétablir L24

Pour vérifier le scénario de panne dans la VM :

```bash
sudo /usr/bin/python3 -m lab.topology --exercise-l24
```

Cette commande applique les profils, coupe `s2-eth2` et `s4-eth1`, puis les
rétablit. Pour chaque extrémité, le reçu JSON indique l’heure monotone de
la commande, les drapeaux Linux, l’état OpenFlow et le profil de sortie
relu. La commande arrête ensuite le réseau.

Pour le futur script d’essai, appeler
`lab.link_events.set_l24_state(net, catalogue, "down")` puis
`set_l24_state(net, catalogue, "up")` sur un réseau actif avec ses profils.
Le scénario D planifie ces appels à 60 s et 120 s. La fonction renvoie le reçu
quand les deux extrémités et leurs profils ont été vérifiés. En cas d’échec,
elle tente de réappliquer l’état administratif de départ et signale l’erreur
au script d’essai. Les reçus d’injection sont destinés au journal d’essai.

Le [reçu INF-04](../results/inf-04/panne-l24.json) contient les deux transitions.
Avec des règles ICMP temporaires, A a reçu 3/3 réponses avant la coupure, 0/3
pendant et 3/3 après. B a reçu 3/3 réponses pendant la coupure. La bascule
automatique du contrôleur sera testée en intégration.

Référence sur [l’état des interfaces Open vSwitch](https://www.openvswitch.org/support/dist-docs/ovs-vswitchd.conf.db.5.html).
