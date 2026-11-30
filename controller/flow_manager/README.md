# controller/flow_manager

Responsable : Nour. Tâches : FM-01 à FM-05.

## Socle disponible

`rules.py` produit un plan de règles déterministe à partir de
`config/topology.json`. `openflow.py` préserve ses catégories et les traduit
en champs OpenFlow 1.3. `app.py` est l'adaptateur OS-Ken de référence. Ils
couvrent FM-01 et FM-02 :

- les règles IPv4 TCP, UDP et ICMP de `h1 <-> h2` pour une branche A ou B ;
- les règles TCP et UDP de `h3 <-> h4`, toujours maintenues sur L24 ;
- les priorités de service (400), trafic fixe (250) et le rejet explicite par
  défaut (0), sans action `NORMAL` ;
- des cookies distincts pour `service`, `fixed`, `probe` et `default` ;
- la validation des ports à partir du catalogue partagé.

Le contrôleur n'annonce pas un résultat d'installation vérifié : cette partie
attend FM-03 et FM-04. Le collecteur CTL-01 reste responsable de comparer les
ports attendus et observés avant l'essai réseau.

## Vérifier le socle

Depuis la racine du dépôt :

```bash
python -m unittest discover -s tests -p "test_flow_manager_*.py" -v
```

## Lancer dans la VM du laboratoire

Installer d'abord `controller/requirements.txt`, puis lancer le collecteur et
le Flow Manager dans le même processus :

```bash
P11_REFERENCE_BRANCH=A python -m controller.collector.run \
  --extra-app controller.flow_manager.app
```

Dans un second terminal, démarrer le laboratoire avec le contrôleur :

```bash
sudo /usr/bin/python3 -m lab run --controller
```

Le Flow Manager attend les quatre switches OpenFlow 1.3, installe les règles
de référence A (ou B) et attend une barrière de chaque switch. Pour passer de
A à B en cours d'essai, attendre FM-03 : la réinstallation directe n'est pas
une bascule coordonnée.

## Dépendances avant l'intégration réseau

- Les règles de sondes sont réservées à CTL-03 ; l'identifiant de cookie
  `probe` est déjà réservé, mais ses critères et son cycle PacketOut/PacketIn
  ne sont pas devinés ici.
- FM-03 et FM-04 attendent `RouteDecision`, les générations coordonnées, la
  vérification de service et les retours d'erreur réellement réconciliés.
- FM-05 attend l'assemblage du contrôleur avec CTL-04 et RTE-05.
