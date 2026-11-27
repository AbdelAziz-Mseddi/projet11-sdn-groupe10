# INF-01 · Environnement du laboratoire SDN

**Responsable** — Abdelaziz Mseddi
**Relecteur** — Oussema Ben Arfa

Le laboratoire utilise une machine virtuelle Ubuntu Server. Mininet y crée les
hôtes et les liens virtuels. Open vSwitch (OVS) relie les hôtes et `iperf3`
servira à mesurer les débits des scénarios.

## Machine vérifiée

| Élément | Valeur observée le 22 novembre 2026 |
|---|---|
| Système invité | Ubuntu Server 24.04.5 LTS, x86-64 |
| Noyau invité | `6.8.0-147-generic` |
| Ressources de la VM | 2 processeurs virtuels, 4 Gio de RAM, disque virtuel de 20 Gio |
| Virtualisation | QEMU 8.2.2 avec accélération KVM sur Linux |
| Python | 3.12.3 |
| Mininet | 2.3.0 (paquet `2.3.0-1.1`) |
| Open vSwitch | 3.3.9 (paquet `3.3.9-0ubuntu0.24.04.1`) |
| iperf3 | 3.16 (paquet `3.16-1build2`) |
| `tc` | iproute2 6.1.0 |

## Reproduire l’installation

Créer une VM Linux avec les ressources ci-dessus et installer Ubuntu Server
24.04 LTS. Ouvrir un terminal **dans la VM**, puis exécuter :

```bash
sudo apt update
sudo apt install mininet openvswitch-switch iperf3
```

Si le paquet `iperf3` propose de se lancer en service permanent, choisir **Non**.
Les essais lanceront le serveur de débit à la demande dans un hôte Mininet.

Pour lancer le contrôleur lors de CTL-01, installer aussi les outils de
préparation (`sudo apt install git python3-venv`). Une fois la
[branche CTL-01](https://github.com/AbdelAziz-Mseddi/projet11-sdn-groupe10/pull/3)
disponible dans la copie de travail, créer un environnement virtuel et y
installer le contrôleur :

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r controller/requirements.txt
```

Relever le système et les versions. Des versions de paquets différentes peuvent
être installées par Ubuntu au fil des mises à jour. Les noter dans le compte
rendu de reproduction.

```bash
cat /etc/os-release
uname -r
nproc
free -h
df -h /
python3 --version
mn --version
ovs-vsctl --version
iperf3 --version
tc -V
dpkg-query -W mininet openvswitch-switch iperf3
systemctl is-active openvswitch-switch
```

Si Open vSwitch est inactif, le démarrer dans la VM avec
`sudo systemctl start openvswitch-switch`, puis refaire la dernière vérification.

## Vérifier le premier ping

```bash
sudo mn --switch ovsbr --controller none --test pingall
```

Mininet crée deux hôtes (`h1`, `h2`) et un commutateur (`s1`) en mode pont,
teste le ping dans les deux sens et arrête le réseau. Le 22 novembre, le test
a donné `*** Results: 0% dropped (2/2 received)`. Après le test,
`sudo ovs-vsctl list-br` ne listait aucun pont dans cette VM.

Ce résultat couvre la connectivité de base dans Mininet et OVS. La topologie
en losange relève d’**INF-02** et le démarrage du contrôleur d’**CTL-01**.

## Reproduction par un coéquipier

Oussema rejoue l’installation et le ping sur une autre machine. Consigner le
système, les versions observées et la ligne `Results` dans la pull request.
Le 27 novembre, Oussema a reproduit l’essai sur une autre installation Ubuntu
24.04.5 LTS. Les versions de Mininet, d’Open vSwitch, d’iperf3 et de Python
correspondaient à celles de la VM. Le ping a donné `0% dropped (2/2 received)`
et aucun pont ne restait après l’essai. Le noyau et les ressources différaient.
La [relecture INF-01](https://github.com/AbdelAziz-Mseddi/projet11-sdn-groupe10/pull/1)
détaille cette reproduction.

Si un arrêt anormal laisse un résidu du premier test, utiliser `sudo mn -c`
uniquement dans la VM dédiée et après avoir vérifié qu’aucun autre laboratoire
Mininet n’y tourne.
