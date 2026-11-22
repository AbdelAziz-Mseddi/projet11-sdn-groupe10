from project_data import TEAM,TASKS,GATES,REPO_URL
AUTHOR='Groupe 10 · GL3'
DATE='19 novembre 2026'
TITLE='Coordination de la réalisation · Projet 11'
SUBTITLE='Ingénierie des réseaux et protocoles · Remise définitive : 30 novembre 2026'
REFS={
 'GH':('Dépôt privé du Groupe 10',REPO_URL,''),
 'SHEET':('Ouvrir KHEDMET RIZOU','https://docs.google.com/spreadsheets/d/1zMvh7E9JHeXo_GDELhlQv41m12s3K0pMnY1HYnT3PIY/edit',''),
 'AIDE':('Créer une vue filtrée dans Sheets','https://support.google.com/docs/answer/3540681?hl=fr',''),
}
ORAL=[];PAGES=[]
def add(k,t,l,b):PAGES.append(dict(key=k,section='GROUPE 10 / COORDINATION DE LA RÉALISATION',title=t,lead=l,blocks=b))
def p(t):return ('p',t)
def h(t):return ('h',t)
def note(t):return ('note',t)
def table(head,rows,widths):return ('table',(head,rows,widths))
add('mode','Trois supports, une référence commune',
'Objectif : livrer une réalisation reproductible, des résultats réels et une démonstration pour le 30 novembre 2026. Aucun retard n’est accepté par l’enseignant.',[
table(['Support','Rôle et règle de mise à jour'],[['Ce PDF','Responsabilités, échanges, dépendances et critères de réussite. Modifier sa source après une décision commune ; conserver la version.'],['Google Sheet partagé','Un seul suivi des états : tâches, blocages, décisions et points de passage. Actualiser après une avancée ou un blocage.'],['Dépôt GitHub unique','Code, configurations, tests, instructions et preuves. Une branche de travail par tâche ; changements relus avant intégration.']],[.31,.69]),
p('Le dossier de conception déjà préparé est conservé dans docs/conception/. Ce plan organise la réalisation ; il ne remplace pas la conception et ne modifie pas son texte. Le dépôt est une base de collaboration : les modules réseau restent à développer.'),
h('Ce qui ne dépend pas des collègues'),p('Les fonctions de calcul, détecteurs, états, analyse et formats peuvent être développés sur des exemples synthétiques clairement marqués. Dès qu’une entrée réelle est disponible, le producteur et le consommateur réalisent une vérification commune.'),
note('Les dépendances indiquent ce qui est nécessaire pour valider une tâche. Elles n’interdisent pas de commencer à coder avec des exemples. Aucune durée par membre n’est imposée ; l’ordre d’intégration est piloté par des preuves observables.'),
('toc',[('suivi','Tutoriel Google Sheets'),('suivi-integration','Blocages et étapes d’intégration'),('responsabilites','Responsables et échanges'),('passages','Ordre d’intégration'),('integration','Responsables des validations'),('git','Travail dans le dépôt'),('nour','Les sept fiches de réalisation'),('evaluation','Mesures et remise finale')])])
add('suivi','Google Sheets · Suivre ses tâches',
'Après chaque avancée, ouvre l’onglet Tâches et mets à jour la ligne dont tu es responsable.',[
('refs',['SHEET']),
h('1. Afficher tes tâches'),
p('Vue équipe regroupe les tâches par responsable et par état. Pour filtrer dans Tâches, sélectionne A5:O49 et ouvre Données → Créer une vue filtrée. Dans Responsable, garde ton nom et, si besoin, Tous. Ferme la vue avec × pour retrouver la liste complète. Cette vue s’applique à ton affichage.'),
('capture',('taches-et-prerequis.png','Capture de l’export du Sheet. Responsable sert au filtre et Prérequis indique ce qui peut démarrer.',220)),
h('2. Mettre à jour une ligne'),
p('Dans la liste État, choisis En cours quand tu commences. Renseigne Prochaine action et, si besoin, Blocage. Ajoute le lien de preuve ou de PR, puis choisis À vérifier / intégrer. Passe à Terminé après relecture.'),
('capture',('mise-a-jour.png','De gauche à droite, État, Prérequis, Prochaine action, Blocage et Lien preuve / PR.',118)),
p('Ouvre le groupe de colonnes avec + pour consulter les détails et renseigner Dernière mise à jour.'),
('refs',['AIDE']),
])
add('suivi-integration','Google Sheets · Comprendre les calculs',
'Les membres déclarent l’avancement. Le tableau calcule les prérequis, les compteurs et l’état des étapes d’intégration.',[
h('3. Lire ce qui se recalcule'),
note('Quand COM-01 passe à Terminé, le prérequis de COM-02 passe à Prête. L’état de COM-02 reste À faire jusqu’à sa mise à jour par son responsable.'),
p('Laisse les formules dans Prérequis et État calculé. Un changement dans GitHub ne modifie pas les états du tableau.'),
h('4. Signaler un blocage qui demande une décision'),
p('Dans Blocages et décisions, ajoute une ligne de type Blocage, le sujet, les tâches concernées et la personne attendue. Indique ensuite la décision ou l’action convenue et actualise l’état de la ligne.'),
('capture',('journal.png','Capture de l’export du Sheet. Le journal conserve les décisions et les blocages qui concernent l’équipe.',78)),
h('5. Vérifier une étape d’intégration'),
p('Le responsable de chaque validation organise l’essai dès que ses prérequis sont remplis. Après relecture des tâches requises, l’étape passe à Prêt à vérifier. Dans Intégration finale, vérifie le critère et ajoute le lien vers la preuve.'),
('capture',('integration.png','Capture de l’export du Sheet. Chaque étape associe un état calculé, un critère et des tâches requises.',146)),
])
add('responsabilites','Chaque membre produit et vérifie',
'Le responsable développe sa partie ; le relecteur vérifie qu’elle peut être utilisée par le module suivant. Nour assure également une contribution technique complète.',[
table(['Membre','Module / dossier','Relecture principale'],[[n+' · '+g,role+'\n'+path,review] for n,g,role,path,review in TEAM],[.31,.43,.26]),
note('Une tâche devient terminée quand le résultat existe dans le dépôt, que la vérification annoncée passe et que son destinataire le confirme. « Mon code est écrit » correspond à « À vérifier / intégrer », pas à « Terminé ».')])
add('passages','Assembler par dépendances',
'Les étapes ci-dessous sont des points de passage, pas des plages de jours. Plusieurs membres peuvent travailler en parallèle.',[
('figure','dependencies'),
table(['Passage','Condition pour poursuivre'],[[id+' · '+title,criterion] for id,title,deps,criterion in GATES],[.35,.65]),
note('Si un point échoue, traiter la cause avant d’attribuer l’échec au module suivant. L’avancement d’un module seul ne vaut pas validation de la chaîne complète.')])
add('echanges','Les livraisons entre coéquipiers',
'Chaque échange doit avoir un format, un producteur, un consommateur et au moins un exemple vérifié.',[
table(['Producteur → destinataire','Livraison et vérification commune'],[['Abdelaziz → Nour / Oussema','Topologie, ports, capacités, opérations de panne et nettoyage ; catalogue attendu comparé à l’inventaire observé.'],['Oussema → Ghaleb / Kallel / Seifeddine','MetricSnapshot : données, flow_bps, qualité et validité ; observer les mêmes unités, arcs et durées.'],['Ghaleb → Kallel','AnomalySnapshot : score normalisé, confirmed et valid ; la mémoire ne reconfirme pas l’alerte.'],['Kallel → Seifeddine','Coût QoS, risque par arc et agrégats de transit ; exemples analytiques et fraîcheur.'],['Seifeddine → Nour','RouteDecision : même branche aller-retour, coûts conjoints, génération et raison.'],['Nour → Seifeddine / Ameni','InstallResult : chemins et génération réellement actifs, vérification, erreur ou retour arrière.'],['Ameni ↔ équipe','Runner et journaux. Les étiquettes d’injection restent réservées à l’analyse.']],[.35,.65]),
p('Le contrat partagé porte version, run_id et config_hash. Toute modification d’un champ doit être relue par ses producteurs et consommateurs avant fusion. Les schémas joints sont un point de départ issu de la conception : COM-01 les confronte au rapport déposé et résout les divergences avant code intégré.'),
note('L’incertitude se signale comme telle : null et indicateurs de validité pour une donnée absente. Les fichiers synthétiques ne doivent jamais être présentés comme résultats de réseau.')])
add('git','Une branche, une tâche, une relecture',
'Le dépôt GitHub est commun. La branche principale main contient les changements intégrés ; une branche est une copie de travail isolée dans le même dépôt.',[
('steps',[
'Récupérer main avant de commencer ; choisir une tâche du Sheet et la passer à En cours.',
'Créer une branche portant son ID : feat/INF-02-topologie, fix/CTL-04-validite ou docs/DOC-01-rapport.',
'Modifier les dossiers nécessaires. Éviter les changements de contrats, config et points de lancement sans prévenir les consommateurs.',
'Exécuter les vérifications adaptées et conserver la commande, la révision du code et une preuve lisible.',
'Ouvrir une pull request (PR, proposition de fusion), mentionner l’ID, le résultat et le relecteur. Passer la tâche à À vérifier / intégrer.',
'Le collègue concerné vérifie ; Nour coordonne la fusion. Après intégration et vérification du résultat, passer la tâche à Terminé et renseigner le lien.'
]),
p('Le Sheet est le seul tableau des états. Les PR contiennent la discussion du code et les preuves ; elles ne créent pas un deuxième suivi concurrent. Le lien de PR est ajouté dans la ligne correspondante.'),
note('Ne pas pousser directement sur main dans le fonctionnement courant. Une fusion ne doit pas effacer le travail d’un autre. En cas de conflit, le résoudre avec l’auteur concerné et refaire la vérification commune. Ces règles de travail ne supposent pas une protection de branche payante disponible.')])
add('depot','Où placer le travail et les preuves',
'Les noms de dossiers sont communs à toutes les fiches et aux liens du tableau.',[
table(['Dossier','Contenu'],[['lab/','Création du réseau, profils, inspection, coupures et nettoyage.'],['controller/','collector/, detector/, qos/, risk/, routing/, flow_manager/ ; application commune à intégrer.'],['contracts/ et config/','Formats communs, exemples synthétiques et catalogue de topologie ; changements relus ensemble.'],['evaluation/','Runner, gestion des données, calculs des indicateurs et figures.'],['tests/','Tests unitaires par module et scénarios d’intégration partagés.'],['results/','Seulement preuves sélectionnées et petits exemples. Gros fichiers bruts dans un espace partagé, avec manifeste dans le dépôt.'],['docs/','Conception déposée, instructions, environnement et rapport final.'],['coordination/','PDF, classeur initial, source du plan, tâches et registre des accès.']],[.35,.65]),
p('Un manifeste de preuve identifie run_id, révision Git, configuration, commande, environnement, fichiers et interprétation. Les captures longues et modèles volumineux ne sont pas poussés aveuglément dans Git. Ne pas inclure de secrets, mots de passe ou données personnelles inutiles.'),
('refs',['GH']),note('Le classeur versionné sert à initialiser le Google Sheet. Une fois le Sheet en service, c’est lui qui fait foi pour les états. Ne pas réimporter une nouvelle copie en écrasant les mises à jour de l’équipe.')])
roles=[('nour','Nour','Nour Chachia','FM','Flow Manager et intégration','Installer les règles et rapporter ce qui est réellement actif.','Nour pilote COM-01 et DOC-02 et coordonne les validations INT. Chaque responsable INT organise son essai et fournit la preuve.'),('abdelaziz','Abdelaziz','Abdelaziz Mseddi','INF','Infrastructure et environnement','Fournir un réseau reproductible, observable et réinitialisable.','Commencer par l’inventaire et le script réseau ; valider ports et profils avec Nour/Oussema.'),('oussema','Oussema','Oussema Ben Arfa','CTL','Collecte et sondes','Produire des mesures fiables qui distinguent vide, absence et panne.','Le lancement OS-Ken doit être vérifié avec Nour avant de figer les versions.'),('kallel','Kallel','Mohamed Amine Kallel','RSK','QoS et mémoire du risque','Fournir les coûts et risques selon les conventions communes.','Les calculs et états peuvent démarrer avec des exemples synthétiques sans attendre le réseau.'),('seifeddine','Seifeddine','Seifeddine Bhiri','RTE','Routage et stabilité','Choisir une branche commune et gérer son changement de manière explicite.','Convenir du format des décisions et des retours d’installation avec Nour avant l’intégration.'),('ghaleb','Ghaleb','Adem Ghaleb','DET','Détection à seuils et ML','Construire deux détecteurs comparables et une confirmation commune.','Développer d’abord sur exemples ; calibrer sur données réelles réservées au développement.'),('ameni','Ameni','Ameni Marzouki','EVA','Données, runner et évaluation','Rendre les essais reproductibles et leurs résultats vérifiables.','Les profils, formats et analyses peuvent être préparés avant l’intégration complète.')]
for key,owner,name,prefix,role,mission,first in roles:
 ts=[t for t in TASKS if t['id'].startswith(prefix+'-')]
 add(key,name+' · '+role,mission,[
 table(['Tâche / dépendances','Résultat à fournir','Vérification / relecteur'],[[t['id']+' · '+t['title']+'\nDépend de : '+(', '.join(t['deps']) or 'aucune'),t['deliver']+'\nDossier : '+t['path'],t['proof']+'\nRelecture : '+t['review']] for t in ts],[.32,.33,.35]),
 note(first),
 *[p(f"Validation {t['id']} à piloter. {t['title']}. Relecture avec {t['review']}.")
   for t in TASKS if t['id'].startswith('INT-') and t['owner']==owner],
 p('La tâche peut commencer avec des entrées de test si elles sont clairement identifiées. La validation finale utilise ensuite les sorties réelles des producteurs concernés.')])
add('integration','Les tâches d’intégration sont explicites',
'Ces tâches ne remplacent pas celles des modules : elles vérifient leurs échanges et leur fonctionnement commun.',[
table(['Tâche / prérequis','Responsable','Test et relecture'],[[t['id']+'\n'+', '.join(t['deps']),t['owner'],t['title']+'\n'+t['proof']+'\nRelecture avec '+t['review']] for t in TASKS if t['id'].startswith('INT-')],[.25,.19,.56]),
p('Nour coordonne l’ordre des validations. Chaque responsable prépare l’essai, le réalise avec les membres concernés et dépose la preuve. Les relecteurs rejouent la commande ou examinent la trace. Si un échange échoue, son producteur et son consommateur cherchent la cause ensemble.'),
note('La configuration ne se fige pour les benchmarks qu’après INT-05. Une modification ultérieure est enregistrée ; les essais impactés ne sont pas mélangés sans justification.')])
add('evaluation','Mesures, rapport et démonstration',
'Le résultat final comporte du code utilisable, des mesures réellement produites et une interprétation des compromis.',[
table(['Comparaison','Essais uniques'],[['B1 : Q / R / RD-30','3 stratégies × 6 profils × 5 répétitions = 90.'],['B2 : RD-ML-30','6 profils × 5 répétitions = 30 ; réutiliser RD-30 de B1.'],['B3 : H=15/30/60','RD-15 et RD-60 × F6/F12/I × 5 = 30 ; RD-30 déjà disponible.']],[.37,.63]),
p('Total retenu : 150 essais de 300 s, soit 12,5 h de trafic hors remises à zéro, calibrations et captures. Vérifier au pilote que cette charge tient dans les ressources disponibles avant la remise. Tout changement de campagne doit être décidé et justifié avant le test final, pas masqué après coup.'),
('bullets',['Chaque module fournit ses commandes, cas limites et preuves ; les résultats attendus restent distincts des résultats mesurés.','Ameni conserve les fichiers bruts, effectifs, exclusions et valeurs non atteintes ; les figures sont régénérées par script.','Chaque membre rédige sa partie du rapport et prépare l’explication technique de sa contribution.','La démonstration montre le fonctionnement normal et au moins une panne ou dégradation ; tester les commandes de reprise.']),
note('Le 30 novembre est la date finale communiquée par le professeur. Le format précis de la démonstration n’a pas été détaillé dans son message ; conserver une procédure reproductible et des preuves en plus des supports de présentation.')])
add('remise','Contrôle avant la remise définitive',
'Le dossier doit permettre à un autre membre de comprendre, lancer et vérifier le projet sans explication orale préalable.',[
('bullets',['Le code et les configurations sont accessibles aux sept membres ; la révision finale est identifiée.','Les instructions d’installation indiquent les versions réellement vérifiées ; les commandes de lancement et nettoyage ont été répétées.','Le rapport distingue choix, résultats analytiques, mesures et limites. Les noms, groupe 10 et matière sont corrects.','Les résultats, graphiques et captures sont reliés aux essais et à la configuration ; aucune donnée synthétique n’est présentée comme mesure.','La démonstration nominale et la panne sont rejouables ; un plan de reprise est disponible.','Les liens du Sheet et des fichiers bruts sont accessibles aux personnes concernées.','DOC-02 est relu par une autre personne avant dépôt dans le dossier Drive du Groupe 10.']),
p('Le professeur demande la remise totale le 30 novembre, sans retard. Le dépôt GitHub sert au développement ; le dépôt Drive respecte le format demandé par l’enseignant. Le message initial de remise de conception ne vaut pas autorisation de modifier les dossiers des autres groupes.'),
note('Ce document et le Sheet coordonnent votre travail ; ils ne certifient pas l’implémentation. Les preuves de réalisation seront produites et validées par l’équipe au fil des tâches.')])
