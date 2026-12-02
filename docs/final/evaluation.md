# Contribution Ameni — protocole d’évaluation SDN

**État :** protocole et outillage préparés; campagne non exécutée. Cette fiche décrit les méthodes et les conditions de validité. Elle ne présente aucun résultat expérimental.

## Périmètre

Le plan EVA-01 généré prévoit 150 essais uniques : B1 compare Q, R et RD30 (90 essais); B2 ajoute RDML30 (30 nouveaux essais); B3 ajoute RD15 et RD60 (30 nouveaux essais). Les essais RD30 de B1 servent de référence lorsque les conditions concordent; ils ne sont pas relancés pour B2/B3. Ces nombres et stratégies doivent rester alignés sur `evaluation/plan.json`. Les comparaisons appariées partagent la même `comparison_key` afin qu’un groupe de runs comparables reste dans le même sous-ensemble lors du découpage apprentissage/validation/test. Les profils B, F6, F12 et I nécessitent encore une définition et des injecteurs convenus; ils ne doivent pas être devinés à partir de leur nom.

Le manifeste inclut les identifiants d’essai, répétitions, hashes de campagne et configuration. Le `main` fourni porte `collective-1.1`; le hash de configuration du plan régénéré est `sha256:083f0d0cbb9c6c44` et son `campaign_hash` est `be475ac9aa6ff9882d4e55a4dbd1425fa21b7e7ad038959934dcc8ec989ffee2`. Recalculer les deux empreintes après tout changement de `config/topology.json` ou `config/benchmarks.json`. L’accord des consommateurs COM-01 doit rester consigné avant le gel P0/P5.

## Exécution et collecte

Chaque essai doit archiver son manifeste, la révision du code, la configuration, les commandes, les sorties et le statut, y compris en cas d’échec. Le runner s’appuie sur cinq hooks de cycle de vie; les hooks d’injection sont les seuls à recevoir le profil, afin que les étiquettes ne contaminent pas les entrées du détecteur.

Le scénario D doit couper L24 à 60 s puis la rétablir à 120 s dans le même réseau Mininet actif et conserver les reçus INF-04 aux deux extrémités. L’adaptateur persistant qui garantit la possession du même objet réseau est encore à intégrer. Le `main` fourni ne lit pas `P11_T0_MONOTONIC_S`; la convention d’horloge commune et sa prise en charge par le collecteur doivent être convenues avec le consommateur CTL avant de comparer ces journaux.

## Données et analyse

La préparation des variables utilise le `FeatureBuilder` DET et les fenêtres de métriques CTL triées par entité et horodatage. Les intervalles de vérité terrain sont annotés séparément, hors ligne; les profils injectés et les labels ne font pas partie des variables x1–x4. Les fenêtres invalides et non annotées sont exclues des métriques de classification.

L’analyse doit rapporter les métriques de délai, pertes et débit de service, ainsi que TP, FP, FN et TN avec leurs effectifs, séparément par rôle `active`/`observation` et `detector_id`. Le rétablissement est mesuré avec `RiskSnapshot.risk ≤ 0,15`, conformément à DEC-04, pas avec le score d’anomalie. Les dénominateurs nuls et les données absentes sont notés `null`. Les mesures de débit de flux sont distinguées du goodput reçu par l’hôte lorsque les compteurs sont pris à des points différents.

## Conditions préalables et limites

La campagne exige les revues et intégrations P1–P4, les journaux d’anomalie et de risque, les injecteurs validés, le pilote, puis le gel INT-05/P5. Le `main` fournit des preuves préparatoires CTL-01 et INT-01, mais les deux reçus portent l’ancien `config_hash` `sha256:d05ba9bb83908da7`, différent du hash courant `sha256:083f0d0cbb9c6c44`; ils ne valident donc pas la configuration de campagne actuelle. L’essai INT-01 emploie un installateur de règles de test et ne valide pas l’installateur final. Des captures de VM du 2026-11-28 montrent un rejeu INF-04, avec les deux transitions L24 et les profils affichés conformes. Elles ne montrent ni SHA Git ni hash de configuration; elles ne prouvent donc pas que le rejeu correspond aux derniers commits. Archiver un reçu et le SHA vérifiés avant de marquer INF-04 terminée. La cible de 150 × 300 s représente 12 h 30 de trafic, sans compter préparation, calibration, captures et reprises. Les données brutes restent hors Git; les exclusions, runs incomplets, versions de modèle et empreintes doivent être archivés.

Les seuils initiaux de détecteur et les paramètres de forêt sont des valeurs de départ, non une calibration. Les résultats synthétiques vérifient uniquement le traitement logiciel. Aucune performance, perte, précision ou récupération réseau ne peut être revendiquée avant l’exécution et la revue des traces réelles.
