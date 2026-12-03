# Projet 11 · Routage adaptatif sensible au risque

**Groupe 10 · GL3 · Ingénierie des réseaux et protocoles**
**Remise définitive le 30 novembre 2026**

Le projet compare plusieurs façons de choisir le chemin d’un service quand un lien
se charge ou se dégrade. **Mininet** émule les hôtes et les liens sur Linux.
**Open vSwitch (OVS)** joue le rôle des commutateurs. En réseau **SDN** (*Software
Defined Networking*), un contrôleur décide des chemins et installe les règles
dans les commutateurs via **OpenFlow 1.3**. OS-Ken est le cadre Python envisagé
pour ce contrôleur.

[Conception de référence](docs/conception/Groupe%2010%20-%20Dossier%20de%20conception.pdf) ·
[Plan de réalisation](coordination/Groupe%2010%20-%20Coordination%20de%20r%C3%A9alisation.pdf) ·
[Suivi Google Sheets](https://docs.google.com/spreadsheets/d/1zMvh7E9JHeXo_GDELhlQv41m12s3K0pMnY1HYnT3PIY/edit)

Pour installer et exécuter le projet de zéro dans la VM, suivre le [guide de déploiement](DEPLOIEMENT.md).

## Ce qui est déjà dans le dépôt

La version initiale contient le [catalogue réseau](config/topology.json), la
[matrice d’essais](config/benchmarks.json), [cinq schémas JSON](contracts/) qui
décrivent les données échangées, les documents du groupe et
[un contrôle automatique](tools/check_project.py). Les dossiers de modules
contiennent leurs responsabilités et les ID des tâches correspondantes. Les
implémentations réseau, les tests fonctionnels et les résultats restent à
produire.

## Topologie émulée

```mermaid
flowchart LR
    H1["h1 · Client"] --- S1["s1 · OVS"]
    S1 ---|"L12 · 2 ms"| S2["s2 · OVS"]
    S2 ---|"L24 · 2 ms"| S4["s4 · OVS"]
    S1 ---|"L13 · 5 ms"| S3["s3 · OVS"]
    S3 ---|"L34 · 5 ms"| S4
    S4 --- H2["h2 · Service"]
    H3["h3 · Générateur"] --- S2
    S4 --- H4["h4 · Récepteur"]
```

Le service entre **h1 et h2** emprunte la branche **A** via s2 ou la branche
**B** via s3. La branche choisie est commune à l’aller et au retour. Le trafic
de perturbation de **h3 vers h4** suit le chemin fixe via s2 et s4. Chaque lien
entre commutateurs offre 10 Mbit/s par sens. Le contrôleur surveille les huit
directions de ces quatre liens.

## Du relevé réseau à la bascule

```mermaid
flowchart TD
    OVS["Commutateurs OVS"] -->|"Compteurs et sondes"| Collect["Collecte et validité"]
    Collect -->|"MetricSnapshot"| Detect["Détection par seuils ou Isolation Forest"]
    Collect -->|"MetricSnapshot"| QoS["Coût de qualité de service"]
    Detect -->|"AnomalySnapshot"| Risk["Mémoire et agrégation du risque"]
    Risk -->|"RiskSnapshot"| Route["Choix de branche et stabilité"]
    QoS -->|"Coûts par arc"| Route
    Route -->|"RouteDecision"| Apply["Flow Manager"]
    Apply -->|"Règles OpenFlow 1.3"| OVS
    Apply -->|"InstallResult"| Route
```

1. **Mesurer.** La collecte agrège compteurs et sondes. Le calcul de qualité de
   service (QoS) retire la part du service du débit de données pour estimer la
   charge extérieure.
2. **Estimer le risque.** Selon le scénario, le détecteur utilise des seuils ou
   Isolation Forest, un modèle de détection d’anomalies. La mémoire conserve
   une trace des alertes et la fait décroître lorsque les mesures le permettent.
3. **Décider.** Le routage compare les coûts cumulés des deux sens sur chaque
   branche et applique les garde-fous de stabilité et de panne.
4. **Installer et vérifier.** Le Flow Manager applique les règles aller-retour
   d’une même génération. Le routage reçoit le résultat de la vérification avant
   de considérer la nouvelle branche comme installée.

Les [contrats JSON](contracts/) sont la base des échanges entre modules. La
tâche **COM-01** les fait relire par les membres qui produisent et utilisent ces
données.

## Où contribuer

| Responsable | Dossier | Résultat attendu |
|---|---|---|
| Abdelaziz Mseddi | [Infrastructure](lab/) | Topologie, profils réseau, panne et nettoyage |
| Oussema Ben Arfa | [Collecte](controller/collector/) | Compteurs, sondes et validité des mesures |
| Adem Ghaleb | [Détection](controller/detector/) | Seuils et Isolation Forest |
| Mohamed Amine Kallel | [QoS](controller/qos/) et [risque](controller/risk/) | Coût, agrégation et mémoire |
| Seifeddine Bhiri | [Routage](controller/routing/) | Choix bidirectionnel, stabilité et panne |
| Nour Chachia | [Flow Manager](controller/flow_manager/) | Règles, vérification et intégration |
| Ameni Marzouki | [Évaluation](evaluation/) | Exécution des scénarios, données et analyse |

Choisis une tâche dans le Sheet et ouvre sa [fiche détaillée](docs/taches.md)
pour connaître le résultat et la preuve attendus. Crée une branche depuis
`main`, puis relie ta pull request et ta preuve à la ligne correspondante.
[Procédure de contribution](CONTRIBUTING.md).

## Vérifications et campagne

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
make check
```

[GitHub Actions](.github/workflows/checks.yml) exécute `make check` sur les pull
requests et les pushes sur `main`. Le contrôle vérifie la cohérence de la topologie, des
schémas, des dépendances entre tâches et de la matrice d’essais. Il vérifie aussi
que les fichiers Python se compilent. Un essai Mininet nécessite un environnement
Linux et un point de lancement validés dans **INF-01** et **CTL-01**.

| Campagne | Comparaison | Essais uniques |
|---|---|---:|
| B1 | Qualité de service seule (Q), risque sans décroissance (R), risque avec demi-vie de 30 s (RD30) | 90 |
| B2 | Détection par seuils ou par Isolation Forest, demi-vie de 30 s | 30 |
| B3 | Demi-vies de 15, 30 ou 60 s | 30 |

La campagne prévoit **150 essais uniques de 300 s**. B2 et B3 réutilisent les
essais RD30 de B1 prévus pour les conditions correspondantes. Le seuil **0,15**
sert à mesurer la récupération du score. Les scripts d’analyse et les preuves
d’exécution sont référencés dans [results/](results/).
