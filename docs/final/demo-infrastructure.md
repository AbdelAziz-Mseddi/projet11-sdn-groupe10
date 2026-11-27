# Démonstration · Infrastructure et validation INT-01

Exécuter les commandes depuis la racine du dépôt dans la VM Ubuntu. Suivre
le [guide du laboratoire](../../lab/README.md) pour les prérequis.

## Démonstration de l’infrastructure

1. Lancer `sudo /usr/bin/python3 -m lab run`. Taper `nodes` puis `links` pour
   montrer les quatre hôtes, les quatre commutateurs et le losange. Indiquer
   les chemins A et B du service et le lien L24 du trafic de test.
2. Taper `exit`, puis lancer `sudo /usr/bin/python3 -m lab fault`. Dans le
   reçu JSON, montrer les deux ports de L24, leur passage de `up` à `down`,
   puis leur rétablissement et le retour du profil de 10 Mbit/s et 2 ms.
3. Lancer `sudo /usr/bin/python3 -m lab verify-clean`. Vérifier `"clean": true`.
   Pour montrer la reproductibilité, utiliser
   `sudo /usr/bin/python3 -m lab reproduce` et lire
   `"identical_inventories": true`.

Cette démonstration prouve le fonctionnement du laboratoire et de l’opération
de panne. La bascule automatique fait l’objet d’un essai distinct avec le
contrôleur.

## Validation avec Nour et Oussema

1. Oussema lance le contrôleur OS-Ken dans un autre terminal de la VM.
   Abdelaziz lance `sudo /usr/bin/python3 -m lab run --controller`. Oussema
   relève les quatre connexions OpenFlow 1.3 et les descriptions de ports,
   puis les compare au catalogue.
2. Nour utilise le mécanisme convenu pour installer les règles de référence de
   la branche A. Dans Mininet, lancer `h1 ping -c 3 10.11.0.12` et
   `h2 ping -c 3 10.11.0.11`. Relever les différences de compteurs des règles
   du service et leurs ports de sortie. Vérifier L12 et L24 dans les deux sens.
3. Maintenir un flux UDP de `h3` vers `h4` avec `iperf3` pendant que Nour
   sélectionne la branche B pour le service. Refaire les deux pings et vérifier
   L13 et L34 dans les deux sens. Vérifier sur les compteurs des règles du
   trafic fixe que le flux est toujours passé par L24.
4. Conserver la révision du code, la version du catalogue, les commandes,
   l’inventaire, le journal du contrôleur et les compteurs avant/après. Oussema
   et Nour relisent ces preuves avant de marquer INT-01 comme terminé.

La [connexion réelle d’OS-Ken aux quatre OVS](../../results/ctl-01/openflow-reel.json)
a déjà été vérifiée. Le test a aussi relevé les événements OpenFlow lors de la
coupure et du retour de L24.

La [prévalidation](../../results/int-01/prevalidation.json) est disponible
pour comparer les résultats. Elle a utilisé les plans de Nour installés
manuellement et ne remplace pas les observations avec OS-Ken.

## Rejouer la prévalidation sans contrôleur

Le [script de prévalidation](../../tests/integration/prevalidate_int01.py)
nécessite le module `controller/flow_manager/rules.py` de la branche de Nour
(`feat/FM-01-flow-manager`, révision testée `5256bba`). Dans une copie de
travail de la VM contenant le laboratoire et ce module, exécuter :

```bash
sudo env PYTHONPATH="$PWD" /usr/bin/python3 tests/integration/prevalidate_int01.py
```

Le script utilise les ports et commutateurs de la copie de test créée par
Mininet. Il lance le trafic, enregistre les compteurs et vérifie le nettoyage.

## Rejouer l’essai via OS-Ken

L’[essai via OS-Ken](../../results/int-01/essai-osken.json) utilise le
collecteur de la PR CTL-01 (révision `d8c4c10`), les plans de Nour
(`5256bba`) et un [adaptateur de test](../../tests/integration/int01_osken_adapter.py).
Dans une copie de travail dans la VM contenant ces fichiers, installer
OS-Ken dans un environnement virtuel Python avec
`python -m pip install -r controller/requirements.txt`.

Dans le premier terminal, depuis la racine de cette copie :

```bash
essai=$(mktemp -d)
printf 'Répertoire pour le second terminal : %s\n' "$essai"
P11_OSKEN_TEST_DIR="$essai" P11_INVENTORY_OUT="$essai/inventory.json" \
  PYTHONPATH="$PWD:$PWD/tests/integration" \
  .venv/bin/python -m controller.collector.run --extra-app int01_osken_adapter
```

Dans le second terminal, depuis la même copie, renseigner le chemin affiché :

```bash
essai=/tmp/chemin-affiche
sudo env PYTHONPATH="$PWD" P11_OSKEN_TEST_DIR="$essai" \
  /usr/bin/python3 tests/integration/prevalidate_int01.py
```

Le script demande l’installation des règles via OS-Ken, vérifie les réponses
aux barrières et mesure les chemins A, B et L24. Arrêter ensuite le contrôleur
avec Ctrl+C dans le premier terminal. L’adaptateur d’essai remplace uniquement
la catégorie du service au changement de branche. Les générations, le retour
arrière et la logique de routage restent du ressort du Flow Manager final.
