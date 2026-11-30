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

`transaction.py` couvre le coeur testable de FM-03 : une `RouteDecision`
valide prépare les règles aval, attend les barrières, puis active les deux
entrées du service. Un `InstallResult SUCCESS` ne peut être créé qu'après les
barrières d'activation. Les erreurs, rollback et réconciliation restent FM-04.

FM-03 ne modifie que la catégorie `service`. Les règles `fixed`, `probe` et
`default` sont préservées. Le cookie de génération conserve la catégorie dans
ses 16 bits bas et place la génération dans les 48 bits hauts, afin que FM-04
puisse nettoyer une génération sans supprimer les autres catégories.

FM-04 intercepte les erreurs OpenFlow et un délai de 2 s sur les barrières.
Lors d'un échec de préparation, seul le cookie de la nouvelle génération est
supprimé. Lors d'un échec d'activation, les deux entrées de la génération
précédente sont rétablies avant ce nettoyage. Le résultat est alors
`ROLLED_BACK`, avec le chemin et la génération qui restent réellement actifs.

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
A à B en cours d'essai, `FlowManagerApp.submit_route_decision(decision)`
accepte la décision RTE-04 et réalise les phases FM-03. Le point de lancement
FM-05 devra appeler cette méthode puis transmettre son `InstallResult` au
routeur ; la réinstallation directe de référence n'est pas une bascule
coordonnée.

## Dépendances avant l'intégration réseau

- Les règles de sondes sont réservées à CTL-03 ; l'identifiant de cookie
  `probe` est déjà réservé, mais ses critères et son cycle PacketOut/PacketIn
  ne sont pas devinés ici.
- FM-03 et FM-04 attendent `RouteDecision`, les générations coordonnées, la
  vérification de service et les retours d'erreur réellement réconciliés.
- FM-05 attend l'assemblage du contrôleur avec CTL-04 et RTE-05.
