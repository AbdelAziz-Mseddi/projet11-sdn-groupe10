# Contribution Ameni — protocole d’évaluation SDN

**État :** protocole et outillage préparés; campagne non exécutée. Cette fiche décrit les méthodes et les conditions de validité. Elle ne présente aucun résultat expérimental.

## Périmètre

Le plan EVA-01 généré prévoit 150 essais uniques : B1 compare Q, R et RD30 (90 essais); B2 ajoute RDML30 (30 nouveaux essais); B3 ajoute RD15 et RD60 (30 nouveaux essais). Les essais RD30 de B1 servent de référence lorsque les conditions concordent; ils ne sont pas relancés pour B2/B3. Ces nombres et stratégies doivent rester alignés sur `evaluation/plan.json`. Les comparaisons appariées partagent la même `comparison_key` afin qu’un groupe de runs comparables reste dans le même sous-ensemble lors du découpage apprentissage/validation/test. Les profils N, B, F6, F12, I et D suivent le dossier de conception. Le mode campagne du runner implémente le trafic de service UDP et les injections. Les pilotes de validation sont séparés de la campagne finale.

Le manifeste inclut les identifiants d’essai, répétitions, hashes de campagne et configuration. Le `main` fourni porte `collective-1.1`; l’empreinte de configuration du plan régénéré est `sha256:083f0d0cbb9c6c44` et son `campaign_hash` est `be475ac9aa6ff9882d4e55a4dbd1425fa21b7e7ad038959934dcc8ec989ffee2`. Recalculer les deux empreintes après tout changement de `config/topology.json` ou `config/benchmarks.json`. L’accord des consommateurs COM-01 doit rester consigné avant le gel P0/P5.

## Exécution et collecte

Chaque essai doit archiver son manifeste, la révision du code, la configuration, les commandes, les sorties et le statut, y compris en cas d’échec. Le runner s’appuie sur cinq hooks de cycle de vie; les hooks d’injection sont les seuls à recevoir le profil, afin que les étiquettes ne contaminent pas les entrées du détecteur.

Le scénario D coupe L24 à 60 s puis le rétablit à 120 s dans le même réseau Mininet actif. L’adaptateur persistant et le collecteur utilisent l’origine commune `P11_T0_MONOTONIC_S`. Le mode campagne utilise le service UDP à 2 Mbit/s avec une charge utile de 1 200 octets, ainsi qu’un ping de service à 5 requêtes/s. Les injections UDP de B, F6, F12 et I produisent des reçus utilisés pour l’annotation hors ligne. Le pilote TCP à 5 Mbit/s reste disponible comme diagnostic séparé.

## Données et analyse

La préparation des variables utilise le `FeatureBuilder` DET et les fenêtres de métriques CTL triées par entité et horodatage. Les intervalles de vérité terrain sont annotés séparément, hors ligne; les profils injectés et les labels ne font pas partie des variables x1–x4. Les fenêtres invalides et non annotées sont exclues des métriques de classification.

L’analyse doit rapporter les métriques de délai, pertes et débit de service, ainsi que TP, FP, FN et TN avec leurs effectifs, séparément par rôle `active`/`observation` et `detector_id`. Le rétablissement est mesuré avec `RiskSnapshot.risk ≤ 0,15`, conformément à DEC-04, pas avec le score d’anomalie. Les dénominateurs nuls et les données absentes sont notés `null`. Les mesures de débit de flux sont distinguées du goodput reçu par l’hôte lorsque les compteurs sont pris à des points différents.

## Conditions préalables et limites

Deux essais INT-01 sont archivés. Le 27 novembre, `essai-osken.json` a utilisé un adaptateur de test sous `sha256:d05ba9bb83908da7`. Le 28 novembre, [`essai-fm02-guide.json`](../../results/int-01/essai-fm02-guide.json) a utilisé l’installateur FM-02 à `fa84f43`, sous `sha256:cd731d891fcf6c09`, pour deux sessions stables A et B. Les empreintes d’origine restent dans les reçus. [INT-02](../../results/int-02/README.md) documente la collecte sur un pilote en VM.

Le choix QoS conserve le délai mesuré et prend le service UDP à 2 Mbit/s comme référence. La [validation INT-04](../../results/int-04/README.md) couvre la boucle réelle Q/R/RD30 sous F12. Les prochains prérequis de campagne sont la calibration des seuils et d’Isolation Forest, puis le gel INT-05. Le gel comprend la configuration, les seuils, le modèle, λ, les demi-vies, les garde-fous et les exclusions. Les 150 essais de 300 s représentent 12 h 30 de trafic, hors installation, calibration, captures et reprises. Prévoir environ 15 h de VM pour la campagne. Les données brutes restent hors Git.

Ameni fournit le bilan et les figures après exécution. Les captures du contrôle TCP 6653, de L24 et de la branche B doivent être rattachées au run correspondant. Le coût du contrôle doit être consigné dans `control_overhead.csv` avec les octets et messages OpenFlow par seconde et les métriques de calcul du contrôleur, accompagnés des dénominateurs et de la méthode de comptage.

Les seuils initiaux de détecteur et les paramètres de forêt sont des valeurs de départ, non une calibration. Les résultats synthétiques vérifient uniquement le traitement logiciel. Aucune performance, perte, précision ou récupération réseau ne peut être revendiquée avant l’exécution et la revue des traces réelles.

## Pilotes après COM-01

| Service | Optimisations avant / pendant / après L24 | Observation |
|---|---:|---|
| TCP historique à 5 Mbit/s, après #35 | 3 / 0 / 12 | Le service était déjà sur B à la coupure. |
| UDP prévu à 2 Mbit/s | 0 / 0 / 1 | A → B sur panne, puis B → A après le rétablissement. |

Ces [deux essais de 300 s](../../results/eva-02/validation-service-com01.json)
ont utilisé l’empreinte COM-01 et ont passé le contrôle CTL-05. Ils servent
au diagnostic. Les deux modes changent à la fois le protocole et le
débit offert. La comparaison ne permet pas d’isoler l’effet de chacun ni
de conclure que la stabilité est acquise pour tous les profils.
