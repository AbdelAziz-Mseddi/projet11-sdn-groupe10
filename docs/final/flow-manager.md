# Rapport final · Flow Manager et intégration du contrôleur

Contribution de Nour Chachia · Groupe 10 · Tâches FM-01 à FM-05

**État :** installateur de règles et point de lancement du contrôleur codés,
vérifiés par tests unitaires et exécutés dans la VM du laboratoire. Les règles
de référence A et B ont été vérifiées séparément sur le réseau émulé (INT-01).
Deux pilotes intégrés du profil D (EVA-02) ont installé des générations réelles
A → B → A dans une même session. La campagne complète n’est pas encore exécutée ; aucun
résultat de performance n’est présenté ici.

## Rôle du Flow Manager

Le routeur choisit une branche ; le Flow Manager la programme dans les
commutateurs puis rapporte ce qui est **réellement** actif. Il ne calcule aucun
coût et ne décide aucune bascule.

| Entrée ou sortie | Producteur → consommateur | Usage |
|---|---|---|
| `config/topology.json` | Catalogue → Flow Manager | Ports, DPID, adresses et chemins A/B |
| `RouteDecision` | Routeur → Flow Manager | Branche aller-retour demandée et génération |
| Messages OpenFlow 1.3 | Flow Manager ↔ OVS | `FlowMod`, `BarrierRequest/Reply`, `Error` |
| `InstallResult` | Flow Manager → routeur et évaluation | Statut, génération et chemins effectivement actifs |
| `install-results.jsonl` | Contrôleur → essai | Une ligne par résultat, dans le dossier brut de l’essai |

Le code se trouve dans [`controller/flow_manager/`](../../controller/flow_manager/) :

| Fichier | Contenu |
|---|---|
| `rules.py` | Plan de règles déterministe à partir du catalogue (FM-01, FM-02) |
| `openflow.py` | Traduction d’une règle en champs OpenFlow 1.3, sans OS-Ken |
| `transaction.py` | Génération coordonnée et contrats `InstallResult` (FM-03, FM-04), sans OS-Ken |
| `app.py` | Application OS-Ken : envoi, barrières, erreurs, rollback, nettoyage |

Le point de lancement commun (FM-05) est [`controller/run.py`](../../controller/run.py) ;
le câblage collecte → détection → risque → routage → installation est dans
[`controller/integration.py`](../../controller/integration.py) (pur, testable) et
[`controller/integration_app.py`](../../controller/integration_app.py) (adaptateur OS-Ken).

## Règles de référence et isolation (FM-01, FM-02)

Toutes les règles sont explicites : aucune action `NORMAL`, aucune diffusion,
et une règle de rejet par défaut sur chaque commutateur.

| Catégorie | Priorité | Cookie | Contenu |
|---|---|---|---|
| `service` | 400 | `0x1101` | `h1 ↔ h2` en IPv4 TCP, UDP et ICMP sur la branche A ou B |
| `probe` | 300 | `0x1103` | Réservé aux sondes CTL-03 (critères fournis par la collecte) |
| `fixed` | 250 | `0x1102` | `h3 ↔ h4` en TCP et UDP, toujours sur L24 |
| `default` | 0 | `0x1100` | Rejet (table-miss drop) |

| Branche / sens | Ports entrée → sortie |
|---|---|
| A aller / retour | s1 1→2 ; s2 1→2 ; s4 1→3 / s4 3→1 ; s2 2→1 ; s1 2→1 |
| B aller / retour | s1 1→3 ; s3 1→2 ; s4 2→3 / s4 3→2 ; s3 2→1 ; s1 3→1 |
| h3 ↔ h4 fixé | Aller : s2 3→2 ; s4 1→4. Retour : s4 4→1 ; s2 2→3 |

Les ports sont validés contre le catalogue partagé avant tout envoi. Les
critères des catégories sont disjoints : un changement de branche du service ne
touche ni le trafic fixé ni les sondes. Au démarrage, le Flow Manager attend les
quatre commutateurs attendus, installe le plan de la branche
`P11_REFERENCE_BRANCH` (A par défaut), puis attend une barrière de chacun avant
d’accepter une décision.

## Bascule coordonnée (FM-03)

OpenFlow 1.3 n’offre pas de transaction atomique entre commutateurs. Une
`RouteDecision` est donc appliquée en deux phases gardées par des barrières :

1. **Préparation.** Les règles de service aval de la nouvelle branche (transit
   et sorties vers h1/h2) sont ajoutées sur les commutateurs concernés ; une
   barrière est attendue sur chacun.
2. **Activation.** Les deux entrées du service sont remplacées : s1 port 1 pour
   l’aller, s4 port 3 pour le retour ; nouvelles barrières.
3. **Résultat.** `InstallResult SUCCESS` n’est créé qu’après les barrières
   d’activation ; il porte la génération et les chemins actifs.
4. **Nettoyage ciblé.** Les règles de l’ancienne génération sont supprimées par
   leur cookie exact, puis confirmées par barrière.

Le cookie d’une règle de service place la génération dans ses 48 bits hauts et
la catégorie dans ses 16 bits bas. Une suppression par cookie exact retire donc
une génération sans toucher aux autres générations ni aux catégories `fixed`,
`probe` et `default`. Une seule génération peut être en cours ; une décision
reçue pendant une transaction est refusée. `NO_PATH` ne modifie aucun
commutateur et est acquitté par `InstallResult UNAVAILABLE`.

## Échecs, rollback et réconciliation (FM-04)

| Événement | Comportement |
|---|---|
| Décision invalide (schéma, flux, chemins hors catalogue, génération hors 48 bits) | Refus avant tout envoi (`FlowPlanError`) |
| Message `Error` OpenFlow pendant une transaction | Rollback, code `OPENFLOW_ERROR` |
| Barrières non reçues en 2 s | Rollback, code `BARRIER_TIMEOUT` |
| Rollback | Rétablir les règles aval puis les deux entrées de l’ancienne génération, supprimer le cookie de la génération échouée, barrières |
| Fin du rollback | `InstallResult ROLLED_BACK`, `verification_status = FAILED`, avec la génération et les chemins qui restent réellement actifs |

Un `ADD` sur une même correspondance et priorité peut avoir remplacé l’ancienne
règle aval même si la nouvelle génération n’a jamais été activée : c’est pourquoi
le rollback réécrit les règles aval de l’ancienne branche avant ses entrées. Le
Flow Manager n’annonce jamais `SUCCESS` sans barrières d’activation, et le
routeur ignore toute réponse d’une génération plus ancienne.

## Point de lancement du contrôleur (FM-05)

Un seul processus OS-Ken charge le collecteur (CTL-04), le Flow Manager et
l’adaptateur d’intégration. Dans la VM, après `pip install -r controller/requirements.txt` :

```bash
python -m controller.run --strategy Q --run-id pilote-001
sudo /usr/bin/python3 -m lab run --controller      # second terminal
```

| Option / variable | Rôle |
|---|---|
| `--strategy` | `Q`, `R`, `RD15`, `RD30`, `RD60` ou `RDML30` (λ, mémoire et détecteur actif) |
| `--run-id` / `P11_RUN_ID` | Identifiant commun à tous les enregistrements de l’essai |
| `--iforest-model` / `P11_IFOREST_MODEL` | Modèle Isolation Forest entraîné ; obligatoire pour `RDML30` |
| `P11_EVAL_OUTPUT_DIR` | Dossier brut de l’essai : anomalies, risques, décisions, résultats d’installation (JSONL) |
| `P11_METRICS_OUT` | Fichier des `MetricSnapshot` écrits par le collecteur |

À chaque fenêtre de 2 s, l’adaptateur reçoit les huit `MetricSnapshot`,
les passe au détecteur et au service QoS/risque, met à jour le routeur, puis
remet l’éventuelle `RouteDecision` au Flow Manager. L’`InstallResult`
asynchrone revient au routeur par un événement OS-Ken. Aucune fenêtre n’est
traitée avant la fin des barrières du plan de référence. Un lot qui mélange
`run_id` ou `config_hash` est rejeté. Le `config_hash` est l’empreinte SHA-256
courte de `config/topology.json` ; le dépôt force les fins de ligne LF
(`.gitattributes`) et le collecteur normalise les octets avant le calcul, pour que
cette empreinte soit identique sous Windows et dans la VM.

## Vérification

**Tests unitaires** (sans OS-Ken) :

```bash
python -m unittest discover -s tests -p "test_flow_manager_*.py" -v
python -m unittest tests.test_controller_integration tests.test_controller_run -v
```

22 tests réussis, 2 ignorés faute d’OS-Ken sur le poste de développement.
Ils couvrent : ports et priorités du plan A/B, disjonction des catégories,
encodage OpenFlow, ordre préparation → activation, refus de `SUCCESS` avant
barrières, format du cookie de génération, `UNAVAILABLE` pour `NO_PATH`,
rollback et contenu de `ROLLED_BACK`, et le câblage de la boucle FM-05.

**Réseau émulé · INT-01** ([results/int-01](../../results/int-01/README.md),
28 novembre 2026, branche FM-02 en `fa84f43`) :

| Session | Pings h1 → h2 et h2 → h1 | Chemin confirmé | h3 → h4 sur L24 |
|---|---|---|---|
| A | 3/3 dans chaque sens | L12 et L24 | 259 reçus, 0 perdu |
| B | 3/3 dans chaque sens | L13 et L34 | 259 reçus, 0 perdu |

Les journaux OS-Ken montrent `controller.flow_manager.app` chargé dans les deux
sessions, avec la configuration `sha256:cd731d891fcf6c09`. Cet essai prouve
que FM-01 installe des routes fonctionnelles sur A et sur B, et que FM-02
maintient `h3 → h4` sur L24 dans les deux configurations. Chaque branche a été
testée dans une session distincte : il ne montre pas de bascule. L’essai
`essai-osken.json` du 27 novembre (adaptateur de test, `sha256:d05ba9bb83908da7`)
ne concerne pas le Flow Manager. Les bascules dans une même session sont
démontrées par les pilotes EVA-02 ci-dessous.

**Pilote intégré · EVA-02, profil D** ([results/eva-02/real-run-B1-Q-D-r03](../../results/eva-02/real-run-B1-Q-D-r03/README.md),
stratégie Q, configuration `sha256:cd731d891fcf6c09`, L24 coupé à 60,27 s et
rétabli à 120,49 s) :

| Génération | Raison | Décision (s) | Fin d’installation (s) | Durée | Chemin actif | Statut |
|---|---|---|---|---|---|---|
| 1 | `INIT` | 11,33 | 11,38 | 45 ms | A | `SUCCESS` / `PASSED` |
| 2 | `PHYS_FAILURE` | 61,33 | 61,41 | 59 ms | B | `SUCCESS` / `PASSED` |
| 3 | `OPTIM_GAIN` | 139,33 | 139,42 | 74 ms | A | `SUCCESS` / `PASSED` |

La bascule vers B est active environ 1,1 s après la coupure de L24. Aucun
rollback n’a été nécessaire. Ces durées viennent d’un seul essai et ne
constituent pas une mesure statistique.

**Pilote Q–D de 300 s sur `main`** ([results/eva-02/pilote-q-d-main](../../results/eva-02/pilote-q-d-main/README.md),
2 décembre 2026, révision `66d5fa9`, run `B1-Q-D-r01`, configuration
`sha256:cd731d891fcf6c09`) : 17 décisions, 17 installations.

| Génération | Raison | Décision (s) | Confirmation (s) | Branche | Compteurs OpenFlow ensuite |
|---|---|---|---|---|---|
| 5 | `OPTIM_GAIN` | 56,212 | 56,220 | A | — |
| 6 | `PHYS_FAILURE` (L24 coupé à 60,067 s) | 60,213 | 60,221 | B | Paquets sur `s3` dans les deux sens |
| 7 | `OPTIM_GAIN` (L24 rétabli à 120,063 s) | 128,212 | 128,221 | A | Paquets sur `s2` dans les deux sens |

Le chemin B est confirmé 0,15 s après la coupure, et chaque installation se
termine environ 9 ms après sa décision. Les compteurs OpenFlow lus après les
bascules confirment, de l’extérieur du Flow Manager, que le service emprunte
bien la branche annoncée. Le débit reçu par `iperf3` est de 4,999 Mbit/s en
moyenne sur l’essai.

## Limites et travail restant

- **Nombre de bascules du pilote de 300 s.** Sans trafic perturbateur, le
  routeur a demandé quatre bascules d’optimisation avant la coupure et dix
  après le rétablissement. Le Flow Manager les a installées comme demandé, mais
  ce nombre est élevé pour un profil sans perturbation : il reste à vérifier,
  avec le routage et la collecte, s’il persiste sur `main` après le correctif
  `flow_bps` de la PR #28 (postérieur à ce pilote).

- **Vérification du service.** `verification_status = PASSED` signifie que les
  barrières de préparation et d’activation ont été reçues. Le Flow Manager ne
  vérifie pas encore lui-même le passage du trafic dans les deux sens (compteurs
  ou sonde dédiée), comme le prévoit la conception (p. 28).
- **Drainage.** L’ancienne génération est supprimée dès le `SUCCESS`, sans
  délai de drainage des paquets en vol.
- **Perte de contrôle.** Une déconnexion de commutateur pendant une
  transaction n’est pas encore réconciliée après reconnexion ; les barrières de
  rollback et de nettoyage n’ont pas de délai propre.
- **Attribution des erreurs.** Tout message `Error` reçu pendant une
  transaction déclenche le rollback, sans rapprochement par `xid` : un choix
  prudent qui peut annuler une bascule pour une erreur sans rapport.
- **FM-04 sur le réseau émulé.** Le rollback est vérifié par tests unitaires ;
  une activation partielle provoquée en VM (port absent, barrière expirée)
  reste à documenter.
- **Preuve FM-05.** La fiche demande qu’un autre membre démarre le contrôleur à
  partir de ces instructions ; cette relecture (Abdelaziz) reste à consigner.
