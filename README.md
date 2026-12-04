# Sentinelle · Routage adaptatif sensible au risque

**Projet 11 · Groupe 10 · GL3 · Ingénierie des réseaux et protocoles**
**150 essais validés · 150 séries de mesures par phase**

Sentinelle compare plusieurs façons de choisir le chemin d’un service quand un lien
se charge ou se dégrade. **Mininet** émule les hôtes et les liens sur Linux.
**Open vSwitch (OVS)** joue le rôle des commutateurs. En réseau **SDN** (*Software
Defined Networking*), un contrôleur décide des chemins et installe les règles
dans les commutateurs via **OpenFlow 1.3**. Le contrôleur intégré utilise OS-Ken.

[Déploiement](DEPLOIEMENT.md) · [Tableau de bord en direct](DEPLOIEMENT.md#6-suivre-la-démonstration-avec-le-tableau-de-bord) · [Résultats de la campagne](results/campaign-2026-12-04/) ·
[Dossier de conception](docs/conception/Groupe%2010%20-%20Dossier%20de%20conception.pdf) ·
[Suivi de l’équipe](coordination/ACCES.md)

## Résultats en bref

- **Panne L24.** Q et RD30 ont des débits proches pendant la coupure, sur cinq paires complètes.
- **Détection.** Sous F6 et F12, le détecteur à seuils obtient un F1 médian supérieur à Isolation Forest et moins de bascules médianes.
- **Mémoire du risque.** Sous F6, la récupération médiane prend 42 s avec une demi-vie de 15 s, 80 s avec 30 s et 160 s avec 60 s.

Le guide a été rejoué depuis un clone neuf en VM Ubuntu. Les 189 tests unitaires
de la révision livrée ont passé. La démonstration a connecté les quatre commutateurs,
obtenu trois réponses au ping et terminé un scénario de panne de 300 s avec
nettoyage du réseau. Le [reçu de déploiement](results/campaign-2026-12-04/verification-guide.json)
consigne les deux transitions de L24.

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

Les [contrats JSON](contracts/) sont la base des échanges entre modules. La version collective-1.1 sert de référence aux preuves de la campagne.

## Code et responsabilités

| Membre | Module |
|---|---|
| Abdelaziz Mseddi | [Infrastructure et validation du déploiement](lab/) |
| Oussema Ben Arfa | [Collecte et sondes](controller/collector/) |
| Adem Ghaleb | [Détection](controller/detector/) |
| Mohamed Amine Kallel | [Qualité de service](controller/qos/) et [risque](controller/risk/) |
| Seifeddine Bhiri | [Routage](controller/routing/) |
| Nour Chachia | [Gestionnaire de flux](controller/flow_manager/) |
| Ameni Marzouki | [Évaluation et analyse](evaluation/) |

## Vérifications et campagne

Depuis la racine du clone, le contrôle de cohérence et les tests unitaires se lancent ainsi.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r controller/requirements.txt -r requirements-dev.txt
.venv/bin/python tools/check_project.py
.venv/bin/python -m unittest discover -s tests/unit
```

Pour lancer Mininet et vérifier la bascule, suivre le [guide de déploiement](DEPLOIEMENT.md).
Les contrôles de structure et les tests unitaires sont exécutés par [GitHub Actions](.github/workflows/checks.yml).

| Campagne | Comparaison | Essais uniques |
|---|---|---:|
| B1 | Qualité de service seule (Q), risque sans décroissance (R), risque avec demi-vie de 30 s (RD30) | 90 |
| B2 | Détection par seuils ou par Isolation Forest, demi-vie de 30 s | 30 |
| B3 | Demi-vies de 15, 30 ou 60 s | 30 |

La campagne comprend **150 essais uniques de 300 s**. B2 et B3 réutilisent les
essais RD30 de B1 pour les conditions correspondantes. Le seuil **0,15**
sert à mesurer la récupération du score. Les scripts d’analyse et les preuves
d’exécution sont référencés dans [results/](results/).
