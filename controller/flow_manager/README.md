# controller/flow_manager

Responsable : Nour. Tâches : FM-01 à FM-05.

## Socle disponible

`rules.py` produit un plan de règles déterministe à partir de
`config/topology.json`, sans dépendre d'un contrôleur ou d'un réseau actif. Il
couvre le travail indépendant de FM-01 et FM-02 :

- les règles IPv4 TCP, UDP et ICMP de `h1 <-> h2` pour une branche A ou B ;
- les règles TCP et UDP de `h3 <-> h4`, toujours maintenues sur L24 ;
- les priorités de service (400), trafic fixe (250) et le rejet explicite par
  défaut (0), sans action `NORMAL` ;
- la validation des ports à partir du catalogue partagé.

Ce plan est une entrée testable pour le futur adaptateur OS-Ken. Il ne prétend
pas installer de règle dans OVS et ne remplace pas la validation avec les ports
réellement observés.

## Vérifier le socle

Depuis la racine du dépôt :

```bash
python -m unittest discover -s tests -p test_flow_manager_rules.py -v
```

## Dépendances avant l'intégration réseau

- FM-01 doit être confrontée à l'inventaire et aux connexions OpenFlow validés
  par INF-03 et CTL-01.
- Les règles de sondes sont réservées à CTL-03 ; leurs critères et leur cycle
  PacketOut/PacketIn ne sont pas devinés ici.
- FM-03 et FM-04 attendent `RouteDecision`, l'adaptateur OS-Ken, les barrières
  et les retours d'erreur réellement observables.
- FM-05 attend l'assemblage du contrôleur avec CTL-04 et RTE-05.
