# Déployer et exécuter Sentinelle

## 1. Préparer la VM

Créer une VM Ubuntu Server 24.04 LTS et se connecter à son terminal. Le
dimensionnement prévu est de 4 vCPU, 8 Gio de RAM et 20 Gio de disque. Les
premiers pilotes ont aussi tourné sur une VM de 2 vCPU et 4 Gio. Prévoir un
emplacement pour les résultats bruts si plusieurs essais doivent être archivés.

Les versions observées dans la VM sont Python 3.12.3, Mininet 2.3.0,
Open vSwitch 3.3.9, OS-Ken 5.0.0 et iperf3 3.16. Tout le laboratoire tourne
dans cette VM. Le contrôleur écoute sur la boucle locale, au port TCP 6653.

```bash
sudo apt update
sudo apt install -y git make python3 python3-venv mininet openvswitch-switch \
  ethtool iproute2 iputils-ping iperf3 tcpdump
sudo systemctl enable --now openvswitch-switch
```

Cloner le dépôt public. Pour reproduire la vérification archivée, sélectionner
la révision de rejeu indiquée ci-dessous.

```bash
git clone https://github.com/AbdelAziz-Mseddi/projet11-sdn-groupe10.git
cd projet11-sdn-groupe10
git checkout --detach 97981ce239d7471ad2732a5b6a7488c164dcb482
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r controller/requirements.txt -r requirements-dev.txt
.venv/bin/python -c 'import mininet, os_ken, joblib, numpy, sklearn, jsonschema'
```

Si la création du venv signale que `ensurepip` manque sur Ubuntu 24.04, installer `python3.12-venv`.

`--system-site-packages` donne accès au module Mininet installé par Ubuntu.
Exécuter la suite depuis la racine de ce clone.

## 2. Vérifier l’installation

```bash
make check
.venv/bin/python -m unittest discover -s tests/unit
sudo /usr/bin/python3 -m lab verify-clean
```

Le dernier contrôle doit imprimer `{"clean": true}` (la présentation peut
tenir sur plusieurs lignes). L’empreinte de référence après COM-01 est
`sha256:083f0d0cbb9c6c44`. On peut la recalculer depuis les octets du catalogue.

```bash
python3 -c 'import hashlib; from pathlib import Path; print("sha256:"+hashlib.sha256(Path("config/topology.json").read_bytes()).hexdigest()[:16])'
```

## 3. Démarrer le contrôleur et vérifier les quatre commutateurs

Dans un premier terminal VM, créer le dossier d’observation et démarrer le
contrôleur. Laisser ce terminal ouvert.

```bash
out="$HOME/p11-manuel"
mkdir -p "$out"
P11_EVAL_OUTPUT_DIR="$out" \
P11_METRICS_OUT="$out/metrics.jsonl" \
P11_INVENTORY_OUT="$out/inventory.json" \
P11_EVENTS_OUT="$out/events.jsonl" \
.venv/bin/python -m controller.run --strategy Q --run-id verification-manuelle
```

Les stratégies disponibles sont `Q`, `R`, `RD15`, `RD30`, `RD60` et
`RDML30`. Pour `RDML30`, fournir un modèle de confiance entraîné et calibré
avec `--iforest-model /chemin/modele.joblib`. Pour un essai manuel,
`P11_PROBE_OFFSETS_MS` peut désigner le fichier de calibration des sondes.
Le runner règle automatiquement les variables d’horloge et les chemins
d’export.

Dans un deuxième terminal, depuis le même clone, lancer le laboratoire.

```bash
sudo /usr/bin/python3 -m lab run --controller
```

La commande attend les quatre connexions OpenFlow. À l’invite `mininet>`,
vérifier `nodes`, `links` et `h1 ping -c 3 h2`. Si la première règle du
service vient d’être installée, attendre quelques secondes et refaire le ping.
Dans un autre terminal, vérifier que le contrôleur a enregistré les quatre
commutateurs et `"ok": true`.

```bash
python3 -m json.tool "$HOME/p11-manuel/inventory.json"
```

Taper `exit` dans Mininet, puis arrêter le contrôleur avec Ctrl+C dans le
premier terminal. Le runner lance son propre contrôleur et son propre réseau.

## 4. Exécuter le scénario D de 300 secondes

Le scénario coupe L24 à 60 s et le rétablit à 120 s. Le mode historique du
pilote utilise un service TCP à 5 Mbit/s. La commande ci-dessous choisit
`--campaign-traffic` pour le service UDP du protocole d’évaluation. Utiliser
un dossier de résultats neuf pour chaque exécution.

```bash
out=$(mktemp -d "$HOME/p11-rejeu.XXXXXX")
printf 'Dossier de résultats : %s\n' "$out"
python_vm="$PWD/.venv/bin/python"
adapter="'$python_vm' -m evaluation.runner.mininet_d_adapter"
sudo env "PYTHONPATH=$PWD" "$python_vm" -m evaluation.runner.run \
  --campaign-traffic --plan evaluation/plan.json --run-id B1-Q-D-r01 \
  --results "$out" \
  --prepare-command "$adapter prepare" --start-command "$adapter start" \
  --inject-command "$adapter inject" --recover-command "$adapter recover" \
  --stop-command "$adapter stop"
```

Pour la variante de pilote TCP, retirer `--campaign-traffic`. Le chemin du
Python est transmis explicitement à `sudo` et aux cinq commandes du runner.
Pour RDML30 en mode runner, passer `--model /chemin/modele.joblib`.

## 5. Lire le reçu et contrôler le nettoyage

```bash
run="$out/B1-Q-D-r01"
python3 -m json.tool "$run/manifest.json"
python3 tests/integration/ctl05_check.py "$run/raw/metrics.jsonl" \
  --events "$run/raw/events.jsonl" --summary-out "$out/ctl05-summary.json"
sudo /usr/bin/python3 -m lab verify-clean
ss -ltnH 'sport = :6653'
```

Le manifeste doit afficher `completed`, le SHA Git utilisé et la même
empreinte que le plan. Pour le scénario D, `ctl05_check.py` doit conclure
`expected_failure` si la collecte a vu la coupure, les autres directions
sont restées mesurables et L24 est redevenu valide. Une sortie vide de
`ss` après l’arrêt confirme que le contrôleur a libéré son port.

Les métriques du collecteur sont dans `raw/metrics.jsonl`. Les
bascules et leurs résultats sont dans `raw/route-decisions.jsonl` et
`raw/install-results.jsonl`. Les reçus sont dans `raw/lab-link-events.jsonl`.
Les scores et le risque sont dans `raw/anomalies.jsonl` et `raw/risk.jsonl`.
Pour un problème de lancement, lire `start.log`, `stop.log`,
`raw/controller.log` et `raw/mininet-adapter.log`.

## 6. Suivre la démonstration avec le tableau de bord

Le tableau de bord Sentinelle affiche les journaux du contrôleur en lecture seule. Il est testé sur l’essai de panne `B1-Q-D-r01`. La révision de démonstration est `2e6c72925884bedaa0845518c43fa09f078999db`. Le dossier `Code/` et son bundle de vérification à la section 1 reproduisent la révision historique de la campagne.

### Préparer le clone dans la VM et sur l’hôte

Le ZIP fournit `Demonstration/sentinelle-demonstration.bundle`. Copiez ce fichier dans la VM par le moyen habituel de transfert vers votre VM. Dans chaque environnement où vous faites le clone, remplacez le chemin ci-dessous par celui du bundle local.

```bash
git clone /chemin/vers/sentinelle-demonstration.bundle sentinelle-demo
cd sentinelle-demo
git checkout --detach 2e6c72925884bedaa0845518c43fa09f078999db
git rev-parse --short HEAD
```

Si le bundle est indisponible, la première commande peut être remplacée par `git clone https://github.com/AbdelAziz-Mseddi/projet11-sdn-groupe10.git sentinelle-demo`. Les trois commandes suivantes restent les mêmes.

Dans la VM, installez les paquets Ubuntu de la section 1. Depuis ce **nouveau clone**, créez son environnement Python et vérifiez l’installation.

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r controller/requirements.txt -r requirements-dev.txt
make check
sudo /usr/bin/python3 -m lab verify-clean
```

Sur l’hôte, depuis le dossier parent du clone, préparez l’interface avant de déclencher l’essai. La compilation a été vérifiée avec Node.js 24.14.0 et npm 11.9.0. Laissez ce terminal ouvert.

```bash
cd sentinelle-demo/frontend
npm ci
npm run build
npm run preview -- --host 127.0.0.1 --port 5177 --strictPort
```

### Lancer l’essai et le pont

1. Dans un terminal de la VM, depuis la racine de `sentinelle-demo`, lancez le scénario D de la section 4. Le terminal affiche le dossier de résultats à conserver.
2. Dans un deuxième terminal de la VM, depuis le même clone, remplacez le chemin d’exemple par celui affiché par le premier terminal. Attendez la création du dossier `raw` avant de démarrer le pont.

```bash
out=/chemin/affiche/par/le/premier/terminal
raw="$out/B1-Q-D-r01/raw"
while [ ! -d "$raw" ]; do sleep 1; done
.venv/bin/python -m tools.dashboard_api --live --run-dir "$raw"
```

3. Depuis l’hôte, ouvrez un tunnel vers le pont qui écoute dans la VM. Remplacez `utilisateur@adresse-de-la-vm` par votre accès SSH. Si la VM QEMU est joignable par un port SSH local redirigé, utilisez par exemple `ssh -N -p 2222 -L 8011:127.0.0.1:8011 ubuntu@127.0.0.1`.

```bash
ssh -N -L 8011:127.0.0.1:8011 utilisateur@adresse-de-la-vm
```

4. Dans un autre terminal hôte, vérifiez que le pont répond. Ouvrez ensuite [le tableau de bord](http://127.0.0.1:5177) dans le navigateur.

```bash
curl --fail --silent http://127.0.0.1:8011/api/health
```

### Lire le direct et terminer

Dans **Network Topology**, attendez le badge **LIVE** et l’identifiant `B1-Q-D-r01`. L’horloge et les mesures avancent pendant l’essai. Si la page a été ouverte avant le pont, le bouton **Retry** reconnecte l’interface.

- Au début, la branche A est active. Vers 60 s, L24 est marqué **DOWN** dans les deux sens et le contrôleur installe B.
- Vers 120 s, le lien est rétabli. Attendez la confirmation du retour sur A. L’onglet **Event History** affiche les deux événements L24.
- À la fin, appliquez les contrôles de la section 5. L’horloge du tableau de bord se fige sur le dernier relevé tant que le pont répond. Arrêtez le pont, le tunnel SSH et le serveur frontal avec Ctrl+C dans leurs terminaux respectifs.

Les captures et le relevé du test en VM figurent dans `Preuves/Tableau-de-bord/` dans le ZIP.

## Dépannage

| Symptôme | Vérification |
|---|---|
| Empreinte différente sous Windows | Le dépôt force les fins de ligne LF. Faire un clone neuf dans la VM, dans un autre dossier. Une copie Windows existante peut encore contenir des fichiers CRLF. |
| `No module named mininet` | Vérifier le paquet Ubuntu et recréer le venv avec `--system-site-packages` dans un dossier distinct si nécessaire. |
| `No module named os_ken`, `joblib` ou `sklearn` | Réinstaller les deux fichiers de dépendances avec le Python du venv et passer ce même chemin absolu à `sudo`. |
| 6653 déjà utilisé | Lancer `sudo ss -ltnp 'sport = :6653'` et arrêter le contrôleur précédent dans son terminal. |
| Ponts `s1` à `s4` ou interfaces déjà présents | Sortir du laboratoire précédent, puis relancer `lab verify-clean`. Dans la VM dédiée, `sudo mn -c` permet une récupération en dernier recours, après arrêt des contrôleurs et des autres expériences Mininet. |
| Dossier de résultats déjà présent | Créer un autre dossier avec `mktemp -d`. Le runner conserve les traces des essais précédents. |
