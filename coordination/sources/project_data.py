from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
DEADLINE='2026-11-30'
REPO_URL='https://github.com/AbdelAziz-Mseddi/projet11-sdn-groupe10'
TEAM=[
 ('Nour Chachia','GL3/1','Flow Manager et intégration','controller/flow_manager','Seifeddine, Oussema'),
 ('Abdelaziz Mseddi','GL3/1','Infrastructure et environnement','lab','Oussema, Nour'),
 ('Oussema Ben Arfa','GL3/2','Collecte et sondes','controller/collector','Abdelaziz, Ghaleb'),
 ('Mohamed Amine Kallel','GL3/1','QoS et mémoire du risque','controller/risk','Seifeddine'),
 ('Seifeddine Bhiri','GL3/2','Routage et stabilité','controller/routing','Kallel, Nour'),
 ('Adem Ghaleb','GL3/2','Détection à seuils et ML','controller/detector','Oussema, Ameni'),
 ('Ameni Marzouki','GL3/2','Runner, données et évaluation','evaluation','Ghaleb, Abdelaziz')]
TASKS=[]
def task(id,owner,title,deps,deliver,proof,review,path,gate):
 TASKS.append(dict(id=id,owner=owner,title=title,deps=deps.split() if deps else [],deliver=deliver,proof=proof,review=review,path=path,gate=gate,status='À faire',blocker='',link=''))
T=task
T('COM-01','Nour','Figer les contrats et conventions du dépôt','','Contrats communs + exemples valides/invalides + noms de champs.','Tous les producteurs/consommateurs relisent ; une modification est consignée.','Tous','contracts/','P0')
T('COM-02','Tous','Valider la base des sept contributions','COM-01','Répartition et points d’entrée communs ; choix à confirmer marqués.','Chaque membre retrouve ses entrées, sorties et vérificateur.','Nour','docs/','P0')
T('INF-01','Abdelaziz','Documenter la machine et les versions','','Fiche Linux/VM, versions, ressources et installation.','Une autre machine reproduit les vérifications de versions.','Oussema','lab/ENVIRONNEMENT.md','P1')
T('INF-02','Abdelaziz','Créer la topologie à ports explicites','COM-01 INF-01','4 hôtes, 4 OVS, 8 liens ; catalogue observé.','IP/MAC/DPID/ofport correspondent à config/topology.json.','Nour','lab/','P1')
T('INF-03','Abdelaziz','Appliquer les profils tc et les voisins ARP','INF-02','Capacités, délais, files, MTU, confinement et ARP statique.','Profils inspectés dans les deux sens, sans délai doublé.','Oussema','lab/','P1')
T('INF-04','Abdelaziz','Couper et rétablir L24 proprement','INF-03','Opération de panne/retour + reçu d’événement par extrémité.','Les deux extrémités et les profils retrouvent leur état prévu.','Ameni','lab/','P1')
T('INF-05','Abdelaziz','Fournir démarrage, inspection et nettoyage','INF-04','Commandes du laboratoire + fiche d’utilisation.','Deux créations successives donnent le même inventaire ; aucun processus résiduel.','Nour','lab/','P1')
T('CTL-01','Oussema','Valider OS-Ken et la connexion des switches','INF-01 INF-02','Point de lancement vérifié et événements des 4 switches.','Connexion OF1.3 et lecture des descriptions de ports.','Nour','controller/collector/','P1')
T('FM-01','Nour','Installer les règles de référence A et B','CTL-01 INF-03','Règles explicites aller/retour et rejet par défaut.','h1↔h2 fonctionne séparément sur A puis B.','Abdelaziz','controller/flow_manager/','P1')
T('FM-02','Nour','Isoler service, perturbation et sondes','FM-01','Règles/cookies de catégories séparées ; h3↔h4 fixé.','Le trafic perturbateur reste sur L24 quand le service change de branche.','Oussema','controller/flow_manager/','P1')
T('CTL-02','Oussema','Produire les compteurs de trafic et flow_bps','FM-02','Mesures par arc hors sondes + débit propre du service.','Deltas, unités et source des octets vérifiés ; pas de double compte.','Kallel','controller/collector/','P2')
T('CTL-03','Oussema','Programmer et calibrer les sondes','FM-02','Sondes par arc, numéros, délai corrigé et pertes.','Les branches inutilisées sont sondées ; comparaison aux profils connus.','Abdelaziz','controller/collector/','P2')
T('CTL-04','Oussema','Publier MetricSnapshot et gérer la validité','CTL-02 CTL-03 COM-01','Snapshots à 2 s, fenêtres vides, invalidité et péremption.','Vide, compteur remplacé et silence ne sont pas confondus.','Ghaleb','controller/collector/','P2')
T('CTL-05','Oussema','Valider la collecte face à la panne','CTL-04 INF-04','Trace de L24 coupé et des autres arcs en service.','Panne attendue distinguée d’une collecte globalement défaillante.','Ameni','tests/integration/','P2')
T('RSK-01','Kallel','Coder le coût QoS avec retrait du service','COM-01','Fonction pure de coût et exemples du rapport.','Exemples manuels concordants ; aucune valeur absente changée en zéro.','Seifeddine','controller/qos/','P3')
T('RSK-02','Kallel','Coder la mémoire persistante et décroissante','COM-01','États par arc ; H configurable ; reset et gel.','0,8→0,4 après H secondes valides ; silence sans oubli rétroactif.','Ghaleb','controller/risk/','P4')
T('RSK-03','Kallel','Agréger le risque des transits','RSK-02','Agrégation des 8 arcs de transit + RiskSnapshot.','s2 et s3 utilisent les arcs prévus, accès exclus.','Seifeddine','controller/risk/','P4')
T('RSK-04','Kallel','Brancher mesures et alertes réelles','CTL-04 DET-03 RSK-01 RSK-03','Adaptateurs de contrats et fraîcheur des états.','Les données réelles reproduisent les conventions des exemples.','Oussema','controller/risk/','P4')
T('RSK-05','Kallel','Vérifier risque et retour avec le routage','RSK-04 RTE-02','Traces Q/R/RD-30 et variantes H.','Le retour dépend du coût ; 0,15 reste un indicateur de récupération.','Seifeddine','tests/integration/','P4')
T('RTE-01','Seifeddine','Coder le choix de branche aller-retour','RSK-01 COM-01','Coût conjoint J(A)/J(B), égalités et absence de chemin.','Même branche dans les deux sens, coûts calculés au même instant.','Kallel','controller/routing/','P3')
T('RTE-02','Seifeddine','Coder gain, confirmation et attente','RTE-01','Garde-fous : 10 %, 2 fenêtres, 10 s.','Fluctuations et données invalides n’entraînent pas une fausse bascule.','Kallel','controller/routing/','P3')
T('RTE-03','Seifeddine','Traiter panne, retour et mode dégradé','RTE-02 INF-04','Transitions de panne et réadmission du lien.','La panne contourne les garde-fous ordinaires ; pas de chemin déclaré explicitement.','Nour','controller/routing/','P3')
T('RTE-04','Seifeddine','Émettre RouteDecision et journaliser les attentes','COM-01 RTE-01','Décision typée, génération unique et raisons.','Une décision ne devient pas un succès avant InstallResult.','Nour','controller/routing/','P3')
T('FM-03','Nour','Installer une nouvelle génération coordonnée','FM-02 RTE-04','Préparation aval, barrières et activation des deux entrées.','La génération réellement active est rapportée dans InstallResult.','Seifeddine','controller/flow_manager/','P3')
T('FM-04','Nour','Gérer échecs, rollback et nettoyage ciblé','FM-03','Erreurs FlowMod, délais, retour arrière et réconciliation.','Ni succès fictif, ni suppression des sondes ou du trafic fixé.','Oussema','controller/flow_manager/','P3')
T('RTE-05','Seifeddine','Réconcilier décisions et installations','RTE-03 RTE-04 FM-04','Boucle de retour, délais et réponses tardives.','Une réponse ancienne ne valide pas une nouvelle tentative.','Nour','controller/routing/','P3')
T('FM-05','Nour','Intégrer et documenter le lancement du contrôleur','FM-04 CTL-04 RTE-05','Point de lancement réel des modules et journal d’intégration.','Un autre membre démarre le contrôleur depuis les instructions du dépôt.','Abdelaziz','controller/','P4')
T('DET-01','Ghaleb','Construire les variables et exemples de données','COM-01','Variables x1–x4, fenêtre vide et état initial.','Aucun label d’injection, IP ou identité de h3 utilisé en variable.','Oussema','controller/detector/','P2')
T('DET-02','Ghaleb','Coder le détecteur à seuils','DET-01','Formule, calibration préparée et confirmation stricte >0,6.','Deux fenêtres requises ; tests de seuil exact et de vide.','Kallel','controller/detector/','P4')
T('DET-03','Ghaleb','Publier AnomalySnapshot avec rôle actif','DET-02 COM-01','Score, confirmed, valid, version et rôle.','Une seule sortie active alimente la mémoire ; invalidité explicite.','Kallel','controller/detector/','P4')
T('EVA-01','Ameni','Préparer profils, identifiants et fichiers','COM-01','Scénarios et formats des journaux + matrice 150 essais.','Un run_id identifie configuration, répétition et comparaison.','Ghaleb','evaluation/','P0')
T('EVA-02','Ameni','Coder le runner et les remises à zéro','INF-05 EVA-01','Lancement, timeline 300 s, arrêt et archivage.','Un essai échoué reste archivé ; aucune injection révélée au détecteur.','Abdelaziz','evaluation/runner/','P2')
T('EVA-03','Ameni','Préparer les lots de développement et validation','EVA-02 CTL-04','Mesures étiquetées hors ligne et séparation par essais entiers.','Aucune fuite entre apprentissage, validation et test.','Ghaleb','evaluation/datasets/','P5')
T('DET-04','Ghaleb','Entraîner et calibrer Isolation Forest','DET-01 EVA-03','Modèle figé, bornes de score, graine et métadonnées.','Budget de faux positifs mesuré ; aucun réglage sur le test final.','Ameni','controller/detector/','P5')
T('DET-05','Ghaleb','Brancher les deux détecteurs sur les mêmes fenêtres','DET-03 DET-04 CTL-04','Rôles actif/observation et scores des deux variantes.','La variante active seule modifie le risque ; temps d’étapes journalisés.','Ameni','controller/detector/','P5')
T('EVA-04','Ameni','Calculer les métriques et les figures','EVA-01','Scripts d’analyse, exemples de sortie et figures.','Dénominateurs, pertes, faux positifs et valeurs non atteintes vérifiés.','Oussema','evaluation/analysis/','P5')
T('EVA-05','Ameni','Exécuter la campagne sur configuration figée','INT-05 EVA-04','150 essais uniques, synthèses, exclusions et captures dédiées.','Résultats reconstruits depuis les fichiers bruts ; essais invalides expliqués.','Tous','results/','P6')
T('INT-01','Abdelaziz','Valider le réseau et le trafic fixé','INF-05 FM-02 CTL-01','Preuves du point de passage P1.','A/B aller-retour et h3↔h4 vérifiés ensemble.','Oussema, Nour','tests/integration/','P1')
T('INT-02','Oussema','Valider la collecte intégrée','INT-01 CTL-05 EVA-02','Preuves P2 et première trace d’essai.','8 arcs publiés, sondes séparées, collecte valable hors lien coupé.','Ameni, Nour','tests/integration/','P2')
T('INT-03','Seifeddine','Valider la boucle QoS et la panne','INT-02 RTE-05 FM-04','Bascule Q et panne documentées.','Décision, installation et chemin observé concordent.','Kallel, Nour','tests/integration/','P3')
T('INT-04','Kallel','Valider seuils, mémoire et décroissance','INT-03 RSK-05 FM-05','Boucle complète Q/R/RD-30.','Détection → risque → décision → installation → récupération traçables.','Ghaleb, Nour','tests/integration/','P4')
T('INT-05','Ameni','Valider ML et geler la configuration finale','INT-04 DET-05 EVA-04','Révision de référence et configuration figée.','Modèle, seuils, profils et critères d’exclusion gelés avant campagne.','Ghaleb, Nour','config/','P5')
T('DOC-01','Tous','Contribuer au rapport et à la démonstration','INT-04','Chaque membre explique son module, ses preuves et ses limites.','Aucun résultat inventé ; démonstration nominale et panne répétable.','Nour','docs/final/','P6')
T('DOC-02','Nour','Assembler et vérifier la remise définitive','EVA-05 DOC-01','Rapport, code, instructions, résultats et supports de démonstration.','Un autre membre vérifie l’archive et l’accès Drive Groupe 10 avant dépôt.','Abdelaziz','docs/final/','P6')
GATES=[
 ('P0','Contrats communs','COM-01 COM-02 EVA-01','Formats, responsabilités et journaux compris par tous.'),
 ('P1','Réseau et contrôle','INT-01','Deux chemins aller-retour et perturbation fixée vérifiés.'),
 ('P2','Mesures utilisables','INT-02','Mesures valides, absence traitée et premier essai archivé.'),
 ('P3','QoS et bascule','INT-03','Décision et chemin installé concordants ; panne maîtrisée.'),
 ('P4','Chaîne à risque complète','INT-04','Seuils, mémoire et décroissance intégrés avec preuves.'),
 ('P5','ML et gel expérimental','INT-05','Comparaison des détecteurs possible ; configuration figée.'),
 ('P6','Résultats et remise finale','DOC-02','Livrables vérifiés pour le 30 novembre, sans retard.')]
# Noms normalisés pour filtres et listes déroulantes du classeur.
OWNERS=['Nour','Abdelaziz','Oussema','Kallel','Seifeddine','Ghaleb','Ameni','Tous']
