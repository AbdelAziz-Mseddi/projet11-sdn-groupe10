# Clôture du projet 11

| Action | Responsable et relecture | Critère de clôture |
|---|---|---|
| INT-01 et COM-02 | Nour pour le suivi INT-01. Chaque membre pour COM-02. | Consigner INT-01 dans le suivi. Chaque membre confirme ses entrées, ses sorties et son vérificateur. |
| INT-02 | Oussema, relecture d’Ameni. | PR #35 fusionnée. Documenter la provenance du relevé antérieur à COM-01 et examiner la fenêtre où `flow_bps` dépasse `data_bps` de 12 à 18 %. Ces suivis restent distincts du gel du coût. |
| Reçus COM-01 | Abdelaziz pour INF-02 à INF-05. Oussema pour CTL-01. | Archiver l’inventaire, les profils, les transitions L24 et la reproductibilité sous `sha256:083f0d0cbb9c6c44`. Prouver les quatre connexions OpenFlow. |
| FM-05 et déploiement | Abdelaziz et un relecteur. | Suivre [le guide](../DEPLOIEMENT.md) dans un nouveau clone, puis archiver l’inventaire, le ping et le reçu de nettoyage. |
| Injecteurs et calibration | Abdelaziz et Ameni pour Mininet. Adem pour les détecteurs. | Valider chacun des six profils, puis mesurer les seuils de débit et de taille sur des traces étiquetées. Entraîner Isolation Forest sur les essais normaux et calibrer le modèle sur d’autres essais, hors campagne. |
| Coût QoS et INT-03 | Kallel et Seifeddine, avec les mesures d’Oussema. | Coût mesuré conservé pour la référence UDP à 2 Mbit/s. Les pilotes D et F12 vérifient la panne, la stabilité hors événement et la réaction à la dégradation. Le TCP à 5 Mbit/s reste un test de stress. |
| INT-04 | Kallel, relecture d’Adem et de Nour. | Validation technique terminée sur F12 en VM. Le [reçu INT-04](../results/int-04/README.md) relie détection, risque, décision, installation et récupération pour Q, R et RD30. |
| INT-05 | Ameni, relecture d’Adem et de Nour. | Geler seuils, modèle, λ, demi-vies, garde-fous, versions, profils et critères d’exclusion. |
| EVA-05 et EVA-04 | Ameni. | Réserver la VM, archiver les 150 essais, les exclusions et les traces nécessaires aux figures. Produire les captures TCP 6653, L24 et branche B, puis `control_overhead.csv`. |
| DOC-01 et DOC-02 | Adem pour la section détection. Nour assemble. Abdelaziz vérifie. | Compléter `docs/final/detection.md`, intégrer les résultats vérifiés et contrôler l’archive finale depuis un clone neuf avant dépôt. |

Le pilote TCP et les essais de calibration restent identifiés séparément
des 150 essais du plan final. Un reçu de pilote ou de test court peut
clôturer un contrôle technique avec sa portée documentée.
