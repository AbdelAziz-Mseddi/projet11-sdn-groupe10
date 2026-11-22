# Fiches des tâches · Groupe 10

Cette page décrit le résultat à livrer et la preuve attendue pour chaque tâche. Les états et blocages sont mis à jour dans le [Google Sheet](../coordination/ACCES.md). Le [dossier de conception](conception/Groupe%2010%20-%20Dossier%20de%20conception.pdf) décrit les choix techniques.

## Trouver une tâche

- **Coordination et contrats** · [COM-01](#com-01) · [COM-02](#com-02)
- **Infrastructure et environnement** · [INF-01](#inf-01) · [INF-02](#inf-02) · [INF-03](#inf-03) · [INF-04](#inf-04) · [INF-05](#inf-05)
- **Collecte et sondes** · [CTL-01](#ctl-01) · [CTL-02](#ctl-02) · [CTL-03](#ctl-03) · [CTL-04](#ctl-04) · [CTL-05](#ctl-05)
- **Détection** · [DET-01](#det-01) · [DET-02](#det-02) · [DET-03](#det-03) · [DET-04](#det-04) · [DET-05](#det-05)
- **Qualité de service et risque** · [RSK-01](#rsk-01) · [RSK-02](#rsk-02) · [RSK-03](#rsk-03) · [RSK-04](#rsk-04) · [RSK-05](#rsk-05)
- **Routage** · [RTE-01](#rte-01) · [RTE-02](#rte-02) · [RTE-03](#rte-03) · [RTE-04](#rte-04) · [RTE-05](#rte-05)
- **Installation des règles** · [FM-01](#fm-01) · [FM-02](#fm-02) · [FM-03](#fm-03) · [FM-04](#fm-04) · [FM-05](#fm-05)
- **Évaluation** · [EVA-01](#eva-01) · [EVA-02](#eva-02) · [EVA-03](#eva-03) · [EVA-04](#eva-04) · [EVA-05](#eva-05)
- **Validations d’intégration** · [INT-01](#int-01) · [INT-02](#int-02) · [INT-03](#int-03) · [INT-04](#int-04) · [INT-05](#int-05)
- **Rapport et remise** · [DOC-01](#doc-01) · [DOC-02](#doc-02)

## Coordination et contrats

### COM-01

**Figer les contrats et conventions du dépôt**

- **Responsable** — Nour
- **Prérequis** — Aucun
- **Résultat attendu** — Contrats communs + exemples valides/invalides + noms de champs.
- **Preuve à fournir** — Tous les producteurs/consommateurs relisent ; une modification est consignée.
- **Relecture** — Tous
- **Emplacement** — [contracts](../contracts)

### COM-02

**Valider la base des sept contributions**

- **Responsable** — Tous
- **Prérequis** — [COM-01](#com-01)
- **Résultat attendu** — Répartition et points d’entrée communs ; choix à confirmer marqués.
- **Preuve à fournir** — Chaque membre retrouve ses entrées, sorties et vérificateur.
- **Relecture** — Nour
- **Emplacement** — [docs](../docs)

## Infrastructure et environnement

### INF-01

**Documenter la machine et les versions**

- **Responsable** — Abdelaziz
- **Prérequis** — Aucun
- **Résultat attendu** — Fiche Linux/VM, versions, ressources et installation.
- **Preuve à fournir** — Une autre machine reproduit les vérifications de versions.
- **Relecture** — Oussema
- **Emplacement** — `lab/ENVIRONNEMENT.md`

### INF-02

**Créer la topologie à ports explicites**

- **Responsable** — Abdelaziz
- **Prérequis** — [COM-01](#com-01), [INF-01](#inf-01)
- **Résultat attendu** — 4 hôtes, 4 OVS, 8 liens ; catalogue observé.
- **Preuve à fournir** — IP/MAC/DPID/ofport correspondent à config/topology.json.
- **Relecture** — Nour
- **Emplacement** — [lab](../lab)

### INF-03

**Appliquer les profils tc et les voisins ARP**

- **Responsable** — Abdelaziz
- **Prérequis** — [INF-02](#inf-02)
- **Résultat attendu** — Capacités, délais, files, MTU, confinement et ARP statique.
- **Preuve à fournir** — Profils inspectés dans les deux sens, sans délai doublé.
- **Relecture** — Oussema
- **Emplacement** — [lab](../lab)

### INF-04

**Couper et rétablir L24 proprement**

- **Responsable** — Abdelaziz
- **Prérequis** — [INF-03](#inf-03)
- **Résultat attendu** — Opération de panne/retour + reçu d’événement par extrémité.
- **Preuve à fournir** — Les deux extrémités et les profils retrouvent leur état prévu.
- **Relecture** — Ameni
- **Emplacement** — [lab](../lab)

### INF-05

**Fournir démarrage, inspection et nettoyage**

- **Responsable** — Abdelaziz
- **Prérequis** — [INF-04](#inf-04)
- **Résultat attendu** — Commandes du laboratoire + fiche d’utilisation.
- **Preuve à fournir** — Deux créations successives donnent le même inventaire ; aucun processus résiduel.
- **Relecture** — Nour
- **Emplacement** — [lab](../lab)

## Collecte et sondes

### CTL-01

**Valider OS-Ken et la connexion des switches**

- **Responsable** — Oussema
- **Prérequis** — [INF-01](#inf-01), [INF-02](#inf-02)
- **Résultat attendu** — Point de lancement vérifié et événements des 4 switches.
- **Preuve à fournir** — Connexion OF1.3 et lecture des descriptions de ports.
- **Relecture** — Nour
- **Emplacement** — [controller/collector](../controller/collector)

### CTL-02

**Produire les compteurs de trafic et flow_bps**

- **Responsable** — Oussema
- **Prérequis** — [FM-02](#fm-02)
- **Résultat attendu** — Mesures par arc hors sondes + débit propre du service.
- **Preuve à fournir** — Deltas, unités et source des octets vérifiés ; pas de double compte.
- **Relecture** — Kallel
- **Emplacement** — [controller/collector](../controller/collector)

### CTL-03

**Programmer et calibrer les sondes**

- **Responsable** — Oussema
- **Prérequis** — [FM-02](#fm-02)
- **Résultat attendu** — Sondes par arc, numéros, délai corrigé et pertes.
- **Preuve à fournir** — Les branches inutilisées sont sondées ; comparaison aux profils connus.
- **Relecture** — Abdelaziz
- **Emplacement** — [controller/collector](../controller/collector)

### CTL-04

**Publier MetricSnapshot et gérer la validité**

- **Responsable** — Oussema
- **Prérequis** — [CTL-02](#ctl-02), [CTL-03](#ctl-03), [COM-01](#com-01)
- **Résultat attendu** — Snapshots à 2 s, fenêtres vides, invalidité et péremption.
- **Preuve à fournir** — Vide, compteur remplacé et silence ne sont pas confondus.
- **Relecture** — Ghaleb
- **Emplacement** — [controller/collector](../controller/collector)

### CTL-05

**Valider la collecte face à la panne**

- **Responsable** — Oussema
- **Prérequis** — [CTL-04](#ctl-04), [INF-04](#inf-04)
- **Résultat attendu** — Trace de L24 coupé et des autres arcs en service.
- **Preuve à fournir** — Panne attendue distinguée d’une collecte globalement défaillante.
- **Relecture** — Ameni
- **Emplacement** — [tests/integration](../tests/integration)

## Détection

### DET-01

**Construire les variables et exemples de données**

- **Responsable** — Ghaleb
- **Prérequis** — [COM-01](#com-01)
- **Résultat attendu** — Variables x1–x4, fenêtre vide et état initial.
- **Preuve à fournir** — Aucun label d’injection, IP ou identité de h3 utilisé en variable.
- **Relecture** — Oussema
- **Emplacement** — [controller/detector](../controller/detector)

### DET-02

**Coder le détecteur à seuils**

- **Responsable** — Ghaleb
- **Prérequis** — [DET-01](#det-01)
- **Résultat attendu** — Formule, calibration préparée et confirmation stricte >0,6.
- **Preuve à fournir** — Deux fenêtres requises ; tests de seuil exact et de vide.
- **Relecture** — Kallel
- **Emplacement** — [controller/detector](../controller/detector)

### DET-03

**Publier AnomalySnapshot avec rôle actif**

- **Responsable** — Ghaleb
- **Prérequis** — [DET-02](#det-02), [COM-01](#com-01)
- **Résultat attendu** — Score, confirmed, valid, version et rôle.
- **Preuve à fournir** — Une seule sortie active alimente la mémoire ; invalidité explicite.
- **Relecture** — Kallel
- **Emplacement** — [controller/detector](../controller/detector)

### DET-04

**Entraîner et calibrer Isolation Forest**

- **Responsable** — Ghaleb
- **Prérequis** — [DET-01](#det-01), [EVA-03](#eva-03)
- **Résultat attendu** — Modèle figé, bornes de score, graine et métadonnées.
- **Preuve à fournir** — Budget de faux positifs mesuré ; aucun réglage sur le test final.
- **Relecture** — Ameni
- **Emplacement** — [controller/detector](../controller/detector)

### DET-05

**Brancher les deux détecteurs sur les mêmes fenêtres**

- **Responsable** — Ghaleb
- **Prérequis** — [DET-03](#det-03), [DET-04](#det-04), [CTL-04](#ctl-04)
- **Résultat attendu** — Rôles actif/observation et scores des deux variantes.
- **Preuve à fournir** — La variante active seule modifie le risque ; temps d’étapes journalisés.
- **Relecture** — Ameni
- **Emplacement** — [controller/detector](../controller/detector)

## Qualité de service et risque

### RSK-01

**Coder le coût QoS avec retrait du service**

- **Responsable** — Kallel
- **Prérequis** — [COM-01](#com-01)
- **Résultat attendu** — Fonction pure de coût et exemples du rapport.
- **Preuve à fournir** — Exemples manuels concordants ; aucune valeur absente changée en zéro.
- **Relecture** — Seifeddine
- **Emplacement** — [controller/qos](../controller/qos)

### RSK-02

**Coder la mémoire persistante et décroissante**

- **Responsable** — Kallel
- **Prérequis** — [COM-01](#com-01)
- **Résultat attendu** — États par arc ; H configurable ; reset et gel.
- **Preuve à fournir** — 0,8→0,4 après H secondes valides ; silence sans oubli rétroactif.
- **Relecture** — Ghaleb
- **Emplacement** — [controller/risk](../controller/risk)

### RSK-03

**Agréger le risque des transits**

- **Responsable** — Kallel
- **Prérequis** — [RSK-02](#rsk-02)
- **Résultat attendu** — Agrégation des 8 arcs de transit + RiskSnapshot.
- **Preuve à fournir** — s2 et s3 utilisent les arcs prévus, accès exclus.
- **Relecture** — Seifeddine
- **Emplacement** — [controller/risk](../controller/risk)

### RSK-04

**Brancher mesures et alertes réelles**

- **Responsable** — Kallel
- **Prérequis** — [CTL-04](#ctl-04), [DET-03](#det-03), [RSK-01](#rsk-01), [RSK-03](#rsk-03)
- **Résultat attendu** — Adaptateurs de contrats et fraîcheur des états.
- **Preuve à fournir** — Les données réelles reproduisent les conventions des exemples.
- **Relecture** — Oussema
- **Emplacement** — [controller/risk](../controller/risk)

### RSK-05

**Vérifier risque et retour avec le routage**

- **Responsable** — Kallel
- **Prérequis** — [RSK-04](#rsk-04), [RTE-02](#rte-02)
- **Résultat attendu** — Traces Q/R/RD-30 et variantes H.
- **Preuve à fournir** — Le retour dépend du coût ; 0,15 reste un indicateur de récupération.
- **Relecture** — Seifeddine
- **Emplacement** — [tests/integration](../tests/integration)

## Routage

### RTE-01

**Coder le choix de branche aller-retour**

- **Responsable** — Seifeddine
- **Prérequis** — [RSK-01](#rsk-01), [COM-01](#com-01)
- **Résultat attendu** — Coût conjoint J(A)/J(B), égalités et absence de chemin.
- **Preuve à fournir** — Même branche dans les deux sens, coûts calculés au même instant.
- **Relecture** — Kallel
- **Emplacement** — [controller/routing](../controller/routing)

### RTE-02

**Coder gain, confirmation et attente**

- **Responsable** — Seifeddine
- **Prérequis** — [RTE-01](#rte-01)
- **Résultat attendu** — Garde-fous : 10 %, 2 fenêtres, 10 s.
- **Preuve à fournir** — Fluctuations et données invalides n’entraînent pas une fausse bascule.
- **Relecture** — Kallel
- **Emplacement** — [controller/routing](../controller/routing)

### RTE-03

**Traiter panne, retour et mode dégradé**

- **Responsable** — Seifeddine
- **Prérequis** — [RTE-02](#rte-02), [INF-04](#inf-04)
- **Résultat attendu** — Transitions de panne et réadmission du lien.
- **Preuve à fournir** — La panne contourne les garde-fous ordinaires ; pas de chemin déclaré explicitement.
- **Relecture** — Nour
- **Emplacement** — [controller/routing](../controller/routing)

### RTE-04

**Émettre RouteDecision et journaliser les attentes**

- **Responsable** — Seifeddine
- **Prérequis** — [COM-01](#com-01), [RTE-01](#rte-01)
- **Résultat attendu** — Décision typée, génération unique et raisons.
- **Preuve à fournir** — Une décision ne devient pas un succès avant InstallResult.
- **Relecture** — Nour
- **Emplacement** — [controller/routing](../controller/routing)

### RTE-05

**Réconcilier décisions et installations**

- **Responsable** — Seifeddine
- **Prérequis** — [RTE-03](#rte-03), [RTE-04](#rte-04), [FM-04](#fm-04)
- **Résultat attendu** — Boucle de retour, délais et réponses tardives.
- **Preuve à fournir** — Une réponse ancienne ne valide pas une nouvelle tentative.
- **Relecture** — Nour
- **Emplacement** — [controller/routing](../controller/routing)

## Installation des règles

### FM-01

**Installer les règles de référence A et B**

- **Responsable** — Nour
- **Prérequis** — [CTL-01](#ctl-01), [INF-03](#inf-03)
- **Résultat attendu** — Règles explicites aller/retour et rejet par défaut.
- **Preuve à fournir** — h1↔h2 fonctionne séparément sur A puis B.
- **Relecture** — Abdelaziz
- **Emplacement** — [controller/flow_manager](../controller/flow_manager)

### FM-02

**Isoler service, perturbation et sondes**

- **Responsable** — Nour
- **Prérequis** — [FM-01](#fm-01)
- **Résultat attendu** — Règles/cookies de catégories séparées ; h3↔h4 fixé.
- **Preuve à fournir** — Le trafic perturbateur reste sur L24 quand le service change de branche.
- **Relecture** — Oussema
- **Emplacement** — [controller/flow_manager](../controller/flow_manager)

### FM-03

**Installer une nouvelle génération coordonnée**

- **Responsable** — Nour
- **Prérequis** — [FM-02](#fm-02), [RTE-04](#rte-04)
- **Résultat attendu** — Préparation aval, barrières et activation des deux entrées.
- **Preuve à fournir** — La génération réellement active est rapportée dans InstallResult.
- **Relecture** — Seifeddine
- **Emplacement** — [controller/flow_manager](../controller/flow_manager)

### FM-04

**Gérer échecs, rollback et nettoyage ciblé**

- **Responsable** — Nour
- **Prérequis** — [FM-03](#fm-03)
- **Résultat attendu** — Erreurs FlowMod, délais, retour arrière et réconciliation.
- **Preuve à fournir** — Ni succès fictif, ni suppression des sondes ou du trafic fixé.
- **Relecture** — Oussema
- **Emplacement** — [controller/flow_manager](../controller/flow_manager)

### FM-05

**Intégrer et documenter le lancement du contrôleur**

- **Responsable** — Nour
- **Prérequis** — [FM-04](#fm-04), [CTL-04](#ctl-04), [RTE-05](#rte-05)
- **Résultat attendu** — Point de lancement réel des modules et journal d’intégration.
- **Preuve à fournir** — Un autre membre démarre le contrôleur depuis les instructions du dépôt.
- **Relecture** — Abdelaziz
- **Emplacement** — [controller](../controller)

## Évaluation

### EVA-01

**Préparer profils, identifiants et fichiers**

- **Responsable** — Ameni
- **Prérequis** — [COM-01](#com-01)
- **Résultat attendu** — Scénarios et formats des journaux + matrice 150 essais.
- **Preuve à fournir** — Un run_id identifie configuration, répétition et comparaison.
- **Relecture** — Ghaleb
- **Emplacement** — [evaluation](../evaluation)

### EVA-02

**Coder le runner et les remises à zéro**

- **Responsable** — Ameni
- **Prérequis** — [INF-05](#inf-05), [EVA-01](#eva-01)
- **Résultat attendu** — Lancement, timeline 300 s, arrêt et archivage.
- **Preuve à fournir** — Un essai échoué reste archivé ; aucune injection révélée au détecteur.
- **Relecture** — Abdelaziz
- **Emplacement** — [evaluation/runner](../evaluation/runner)

### EVA-03

**Préparer les lots de développement et validation**

- **Responsable** — Ameni
- **Prérequis** — [EVA-02](#eva-02), [CTL-04](#ctl-04)
- **Résultat attendu** — Mesures étiquetées hors ligne et séparation par essais entiers.
- **Preuve à fournir** — Aucune fuite entre apprentissage, validation et test.
- **Relecture** — Ghaleb
- **Emplacement** — [evaluation/datasets](../evaluation/datasets)

### EVA-04

**Calculer les métriques et les figures**

- **Responsable** — Ameni
- **Prérequis** — [EVA-01](#eva-01)
- **Résultat attendu** — Scripts d’analyse, exemples de sortie et figures.
- **Preuve à fournir** — Dénominateurs, pertes, faux positifs et valeurs non atteintes vérifiés.
- **Relecture** — Oussema
- **Emplacement** — [evaluation/analysis](../evaluation/analysis)

### EVA-05

**Exécuter la campagne sur configuration figée**

- **Responsable** — Ameni
- **Prérequis** — [INT-05](#int-05), [EVA-04](#eva-04)
- **Résultat attendu** — 150 essais uniques, synthèses, exclusions et captures dédiées.
- **Preuve à fournir** — Résultats reconstruits depuis les fichiers bruts ; essais invalides expliqués.
- **Relecture** — Tous
- **Emplacement** — [results](../results)

## Validations d’intégration

### INT-01

**Valider le réseau et le trafic fixé**

- **Responsable** — Abdelaziz
- **Prérequis** — [INF-05](#inf-05), [FM-02](#fm-02), [CTL-01](#ctl-01)
- **Résultat attendu** — Preuves du point de passage P1.
- **Preuve à fournir** — A/B aller-retour et h3↔h4 vérifiés ensemble.
- **Relecture** — Oussema, Nour
- **Emplacement** — [tests/integration](../tests/integration)

### INT-02

**Valider la collecte intégrée**

- **Responsable** — Oussema
- **Prérequis** — [INT-01](#int-01), [CTL-05](#ctl-05), [EVA-02](#eva-02)
- **Résultat attendu** — Preuves P2 et première trace d’essai.
- **Preuve à fournir** — 8 arcs publiés, sondes séparées, collecte valable hors lien coupé.
- **Relecture** — Ameni, Nour
- **Emplacement** — [tests/integration](../tests/integration)

### INT-03

**Valider la boucle QoS et la panne**

- **Responsable** — Seifeddine
- **Prérequis** — [INT-02](#int-02), [RTE-05](#rte-05), [FM-04](#fm-04)
- **Résultat attendu** — Bascule Q et panne documentées.
- **Preuve à fournir** — Décision, installation et chemin observé concordent.
- **Relecture** — Kallel, Nour
- **Emplacement** — [tests/integration](../tests/integration)

### INT-04

**Valider seuils, mémoire et décroissance**

- **Responsable** — Kallel
- **Prérequis** — [INT-03](#int-03), [RSK-05](#rsk-05), [FM-05](#fm-05)
- **Résultat attendu** — Boucle complète Q/R/RD-30.
- **Preuve à fournir** — Détection → risque → décision → installation → récupération traçables.
- **Relecture** — Ghaleb, Nour
- **Emplacement** — [tests/integration](../tests/integration)

### INT-05

**Valider ML et geler la configuration finale**

- **Responsable** — Ameni
- **Prérequis** — [INT-04](#int-04), [DET-05](#det-05), [EVA-04](#eva-04)
- **Résultat attendu** — Révision de référence et configuration figée.
- **Preuve à fournir** — Modèle, seuils, profils et critères d’exclusion gelés avant campagne.
- **Relecture** — Ghaleb, Nour
- **Emplacement** — [config](../config)

## Rapport et remise

### DOC-01

**Contribuer au rapport et à la démonstration**

- **Responsable** — Tous
- **Prérequis** — [INT-04](#int-04)
- **Résultat attendu** — Chaque membre explique son module, ses preuves et ses limites.
- **Preuve à fournir** — Aucun résultat inventé ; démonstration nominale et panne répétable.
- **Relecture** — Nour
- **Emplacement** — [docs/final](../docs/final)

### DOC-02

**Assembler et vérifier la remise définitive**

- **Responsable** — Nour
- **Prérequis** — [EVA-05](#eva-05), [DOC-01](#doc-01)
- **Résultat attendu** — Rapport, code, instructions, résultats et supports de démonstration.
- **Preuve à fournir** — Un autre membre vérifie l’archive et l’accès Drive Groupe 10 avant dépôt.
- **Relecture** — Abdelaziz
- **Emplacement** — [docs/final](../docs/final)
