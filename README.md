# Projet 11 — Groupe 10

Routage adaptatif sensible au risque dans un réseau SDN émulé.
Ingénierie des réseaux et protocoles · GL3 · 2026/2027.
**Remise totale : 30 novembre 2026, sans retard.**

Ce dépôt est la base commune des sept contributions. Le code réseau reste à
implémenter : les contrôles ci-dessous vérifient la cohérence du squelette, pas
le fonctionnement de Mininet ou du contrôleur.

## Commencer

1. Lire [le plan de réalisation](coordination/Groupe%2010%20-%20Coordination%20de%20réalisation.pdf).
2. Lire la [conception de référence](docs/conception/Groupe%2010%20-%20Dossier%20de%20conception.pdf).
3. Consulter le [suivi et ses accès](coordination/ACCES.md).
4. Choisir son ID de tâche et suivre [la procédure de contribution](CONTRIBUTING.md).

## Les trois supports

- **PDF de coordination** : responsabilités, interfaces et ordre d’intégration.
- **Google Sheet unique** : états des tâches, blocages et décisions. Le classeur
  `coordination/Groupe 10 - Suivi de réalisation.xlsx` sert à son initialisation.
- **Ce dépôt** : code, configurations, vérifications et preuves.

Les PR discutent le code et renvoient aux ID du Sheet. Ne pas créer un deuxième
suivi des états dans des tickets concurrents. Le dossier de conception déposé
reste inchangé ; tout changement de spécification est enregistré dans le Sheet
puis dans les fichiers concernés.

## Contrôles du squelette

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
make check
```

Ces contrôles n’installent pas Mininet, OVS ou OS-Ken. Le choix de leurs versions
et le vrai point de lancement font partie de INF-01 et CTL-01. Les fonctions de
calcul peuvent être développées sans le réseau. Les opérations système du
laboratoire seront réalisées sur Linux avec les droits appropriés.

## Organisation

| Dossier | Usage |
|---|---|
| `lab/` | Réseau, profils, inspection, panne et nettoyage — Abdelaziz |
| `controller/collector/` | Mesures et sondes — Oussema |
| `controller/detector/` | Seuils et Isolation Forest — Adem |
| `controller/qos/`, `controller/risk/` | Coût et mémoire — Kallel |
| `controller/routing/` | Décisions et stabilité — Seifeddine |
| `controller/flow_manager/` | Règles, générations, résultats — Nour |
| `evaluation/` | Runner, données et analyse — Ameni |
| `contracts/` | Schémas de départ et conventions à figer par COM-01 |
| `config/` | Topologie et paramètres communs |
| `tests/` | Vérifications des modules et de leur intégration |
| `results/` | Petites preuves sélectionnées et manifestes |
| `docs/` | Référence et rapport final |
| `coordination/` | PDF, tableau initial et sources de génération |

## Conditions de départ retenues

Quatre hôtes et quatre switches OVS en losange. Huit arcs de transit surveillés.
Même branche pour les deux sens du service ; coût conjoint aller-retour.
Trois benchmarks : Q/R/RD, seuils/ML, demi-vies 15/30/60 secondes.
150 essais uniques de 300 secondes, hors développement et calibration.
Le seuil 0,15 mesure la récupération du score ; il ne commande pas le retour.

## Équipe

| Membre | Contribution |
|---|---|
| Nour Chachia | Flow Manager et intégration |
| Abdelaziz Mseddi | Infrastructure et environnement |
| Oussema Ben Arfa | Collecte et sondes |
| Mohamed Amine Kallel | QoS et mémoire |
| Seifeddine Bhiri | Routage et stabilité |
| Adem Ghaleb | Détection à seuils et ML |
| Ameni Marzouki | Runner, données et évaluation |

Les contributions respectent les dossiers et contrats communs. Les preuves
synthétiques sont marquées comme telles ; aucun exemple n’est un résultat réseau.
