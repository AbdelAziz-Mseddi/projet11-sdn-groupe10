# Contribution Ameni — protocole d’évaluation SDN

**État :** protocole et outillage préparés; campagne non exécutée. Cette fiche décrit les méthodes et les conditions de validité. Elle ne présente aucun résultat expérimental.

## Périmètre

Le protocole EVA prévoit 150 essais uniques organisés par stratégies Q, RDML30 et RDML15, avec profils de référence et profils de perturbation. Les comparaisons appariées partagent la même `comparison_key` afin qu’un groupe de runs comparables reste dans le même sous-ensemble lors du découpage apprentissage/validation/test. Les profils B, F6, F12 et I nécessitent encore une définition et des injecteurs convenus; ils ne doivent pas être devinés à partir de leur nom.

Le manifeste inclut les identifiants d’essai, répétitions, hashes de campagne et configuration. Le hash de configuration suit la convention CTL: `sha256:` suivi des 16 premiers caractères du SHA-256 calculé sur les octets exacts de `config/topology.json`. Le désaccord de contrat COM-01 (`collective-1.0` contre `collective-1.1`) doit être résolu avant gel.

## Exécution et collecte

Chaque essai doit archiver son manifeste, la révision du code, la configuration, les commandes, les sorties et le statut, y compris en cas d’échec. Le runner s’appuie sur cinq hooks de cycle de vie; les hooks d’injection sont les seuls à recevoir le profil, afin que les étiquettes ne contaminent pas les entrées du détecteur.

Le scénario D doit couper L24 à 60 s puis la rétablir à 120 s dans le même réseau Mininet actif et conserver les reçus INF-04 aux deux extrémités. L’adaptateur persistant qui garantit la possession du même objet réseau est encore à intégrer. L’adaptateur local de temps commun `P11_T0_MONOTONIC_S` est une proposition en attente de revue par le consommateur CTL.

## Données et analyse

La préparation des variables utilise le `FeatureBuilder` DET et les fenêtres de métriques CTL triées par entité et horodatage. Les intervalles de vérité terrain sont annotés séparément, hors ligne; les profils injectés et les labels ne font pas partie des variables x1–x4. Les fenêtres invalides et non annotées sont exclues des métriques de classification.

L’analyse doit rapporter les métriques de délai, pertes et débit de service, ainsi que TP, FP, FN et TN avec leurs effectifs. Le rétablissement est mesuré avec `RiskSnapshot.risk ≤ 0,15`, conformément à DEC-04, pas avec le score d’anomalie. Les dénominateurs nuls et les données absentes sont notés `null`. Les mesures de débit de flux sont distinguées du goodput reçu par l’hôte lorsque les compteurs sont pris à des points différents.

## Conditions préalables et limites

La campagne exige les revues et intégrations P1–P4, les journaux d’anomalie et de risque, les injecteurs validés, le pilote, puis le gel INT-05/P5. La cible de 150 × 300 s représente 12 h 30 de trafic, sans compter préparation, calibration, captures et reprises. Les données brutes restent hors Git; les exclusions, runs incomplets, versions de modèle et empreintes doivent être archivés.

Les seuils initiaux de détecteur et les paramètres de forêt sont des valeurs de départ, non une calibration. Les résultats synthétiques vérifient uniquement le traitement logiciel. Aucune performance, perte, précision ou récupération réseau ne peut être revendiquée avant l’exécution et la revue des traces réelles.
