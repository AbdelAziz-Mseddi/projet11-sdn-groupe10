# Laboratoire Mininet

Responsable — Abdelaziz · INF-01 à INF-05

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

Les profils de liens et les voisins ARP sont traités dans INF-03. La
comparaison du catalogue observé fait partie de la validation INF-02 après
la revue d’INF-01 et l’accord sur les contrats de COM-01.
