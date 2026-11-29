# Rapport final · Routage adaptatif et stabilité

Contribution de Seifeddine Bhiri · Groupe 10 · Tâches RTE-01 à RTE-05, INT-03

**État :** module de décision codé et vérifié par tests unitaires sur les
exemples analytiques du dossier de conception. La boucle détection → risque →
décision → installation a été prévalidée hors ligne (INT-03), avec un Flow
Manager simulé. La boucle complète sur le réseau émulé n’est pas encore exécutée.
Cette section ne présente aucune mesure réseau.

## Rôle du routeur

Le routeur choisit le chemin du service `h1 ↔ h2` : branche **A**
(`s1–s2–s4`) ou branche **B** (`s1–s3–s4`). La même branche est imposée à
l’aller et au retour. Le routeur calcule et décide ; il ne programme pas les
commutateurs. Le Flow Manager installe les règles OpenFlow puis renvoie un
`InstallResult`. Une branche n’est considérée active qu’après ce retour vérifié.

| Entrée ou sortie | Producteur → consommateur | Usage |
|---|---|---|
| `MetricSnapshot` | Collecte → routeur | Délai, pertes, `data_bps` et `flow_bps` par arc |
| `RiskSnapshot` (liens) | Mémoire du risque → routeur | Risque `R` par arc ; valeur invalide ou périmée = inconnue |
| Événement de port | Contrôleur → routeur | Lien de transit coupé ou rétabli |
| `RouteDecision` | Routeur → Flow Manager | Nouvelle génération aller-retour, coûts et raison |
| `InstallResult` | Flow Manager → routeur | Génération et chemins réellement actifs |
| `routing_log.jsonl` | Routeur → évaluation | Une ligne par fenêtre : coûts, candidat, confirmations, attente, action |

Le code se trouve dans [`controller/routing/`](../../controller/routing/). Il ne
dépend pas d’OS-Ken, ce qui permet de le tester sans Mininet. Les coûts d’arc et
les risques sont lus dans le `RiskQosView` du module QoS/risque de Mohamed Amine
Kallel ([section QoS et risque](qos-risque.md)) ; le routeur ne les recalcule
pas.

## Coût d’une branche

Le coût de chaque arc de transit reprend la formule de conception :

```
u_ext = clip((data_bps − flow_bps) / capacity_bps)
d = clip(delay_ms / 20) ; p = clip(loss_ratio / 0,05)
q_e = 0,001 + 0,4·d + 0,3·u_ext + 0,3·p
w_e = q_e + λ·r_e
J(X) = C(aller X) + C(retour X)
```

Le débit propre du service `flow_bps` est retiré pour ne pas pénaliser la
branche par son propre trafic. Le risque d’un arc qui entre dans `s2` ou `s3`
prend le maximum entre son risque propre et celui du commutateur de transit.
λ vaut 0 pour la stratégie Q et 0,5 pour les stratégies à risque.

Les coûts aller et retour sont pris sur la même fenêtre de mesure. Ils sont
arrondis à 10⁻⁶ et comparés avec une tolérance de 10⁻⁹. En cas d’égalité, la
branche courante est conservée ; au démarrage, A est préférée. Une valeur
absente n’est jamais remplacée par zéro : la branche est alors déclarée non
mesurable.

## Garde-fous de stabilité

| Règle | Valeur |
|---|---|
| Gain minimal `(J_courant − J_candidat) / J_courant` | 10 % |
| Confirmation | Même candidat sur 2 fenêtres consécutives valides de 2 s |
| Temporisation | 10 s depuis la dernière bascule installée avec succès |
| Installation en cours | Une seule génération en attente |
| Lien revenu | Réadmis après 2 fenêtres où ses deux arcs sont mesurés |

Une fenêtre invalide, un risque périmé ou un écart de plus de 3 s entre deux
fenêtres remet la confirmation à zéro. Une fluctuation isolée ne provoque donc
pas de bascule.

## Panne, mode dégradé et décisions

| Situation | Décision |
|---|---|
| Démarrage | `INIT` : meilleure branche mesurable, sinon A en mode dégradé |
| Gain stable | `OPTIM_GAIN` après les trois garde-fous |
| Chemin actif coupé | `PHYS_FAILURE` immédiat, sans attendre gain, confirmation ni temporisation |
| Chemin coupé et branche restante sans mesure fiable | `STALE_FALLBACK`, coûts `null`, `degraded = true` |
| Aucune branche disponible | `NO_PATH`, `new_path` et coûts `null`, émis une seule fois |
| Retour après indisponibilité | `RECOVERY` |

Chaque décision porte un numéro de génération unique et suit le schéma
`collective-1.1` de [`RouteDecision`](../../contracts/RouteDecision.schema.json).

## Réconciliation avec le Flow Manager

- Une décision devient active seulement si l’`InstallResult` de la même
  génération indique `SUCCESS`, une vérification `PASSED` et les chemins
  attendus.
- Une réponse d’une génération plus ancienne est ignorée : elle ne valide
  jamais une nouvelle tentative.
- En cas d’échec, le routeur reprend la branche réellement active rapportée par
  le Flow Manager. Il retente après 10 s.
- Sans réponse après 2 s, l’ancien chemin n’est pas supposé actif. Une réponse
  tardive sert uniquement à retrouver l’état réel.
- Après 3 échecs consécutifs, le routeur reste en erreur et n’émet plus de
  décision jusqu’à un succès réconcilié.

## Vérification

Commande : `python -m unittest tests.unit.test_routing -v` (31 tests réussis
en local avec Python 3.9). Les coûts et risques d’arc des tests sont produits par
`controller.qos` et `controller.risk`, puis passent par l’adaptateur du routeur. Les valeurs viennent des exemples analytiques du dossier
(p. 22-26) ; ce sont des contrôles de calcul, pas des performances mesurées.

| Cas vérifié | Résultat obtenu |
|---|---|
| Normal, charge extérieure nulle | J(A) = 0,164 ; J(B) = 0,404 ; A conservée |
| F6 sans risque | J(A) = 0,364 ; J(B) = 0,404 ; A conservée grâce au coût conjoint |
| F12 | J(A) = 1,084 ; gain de B = 62,7 % ; bascule après 2 fenêtres et 10 s |
| F6 avec R = 0,8 sur `s2→s4`, λ = 0,5 | J(A) = 1,564 ; gain de B = 74,2 % |
| Retour sur A après perturbation | Pas de retour pour R = 0,14 ; retour pour R = 0,13 (seuil analytique ≈ 0,133) |
| Fluctuations F12 / normal alternées | Aucune bascule |
| Coupure de L24 pendant la temporisation | `PHYS_FAILURE` immédiat vers B |
| Coupure de L24 puis de L34 | `NO_PATH`, puis `RECOVERY` après 2 fenêtres valides |
| Réponse d’une ancienne génération | Ignorée, la nouvelle reste en attente |
| Trois échecs d’installation | Arrêt en état d’erreur |

Toutes les décisions produites par les tests sont validées contre le schéma JSON
du contrat.

## Prévalidation hors ligne d’INT-03

La boucle a été exécutée sur 300 s avec le code réel du détecteur à seuils, du
module QoS/risque et du routeur. Les fenêtres de mesure suivent les profils
analytiques du dossier, et un Flow Manager simulé répond par un `InstallResult`.
Le trafic du service ne change de branche qu’après un `SUCCESS`. Détails et
fichiers : [results/int-03](../../results/int-03/README.md).

| Scénario | Décisions | Contrôles |
|---|---|---|
| F12, stratégie Q | Bascule vers B à 64 s (gain 62,7 %), retour sur A à 124 s | 6/6 |
| F6, RD-30 | Bascule vers B à 66 s par le risque, retour à 208 s (R ≈ 0,125) | 6/6 |
| I, RD-30 | 2 bascules seulement malgré trois impulsions | 6/6 |
| Coupure de L24 (D) | `PHYS_FAILURE` à 60 s, retour sur A à 126 s après réadmission | 8/8 |
| Installation refusée | `ROLLED_BACK`, maintien sur A, nouvel essai 12 s plus tard | 7/7 |
| Flow Manager muet | Délai de 2 s, chemin déclaré inconnu, `RECOVERY` à 78 s | 8/8 |

Ces instants concordent avec les traces RSK-05, produites avec un routeur de
référence indépendant. Il s’agit d’une vérification logicielle : la file
d’attente, les pertes pendant la bascule et l’installation OpenFlow réelle ne
sont pas représentées.

## Limites et travail restant

- **INT-03 sur le réseau émulé non réalisé.** La prévalidation hors ligne ne
  remplace pas l’essai réel : il faut encore montrer une bascule par QoS et une
  coupure de L24 avec la collecte intégrée (CTL-04), l’installation coordonnée
  (FM-03, FM-04) et une vérification du chemin par ping et compteurs.
- **Traces RSK-05.** Les traces de Mohamed Amine Kallel utilisent encore un
  routeur de référence simplifié. Elles peuvent être rejouées avec
  `RoutingEngine` pour vérifier ensemble risque, décision et retour sur A.
- **Convention à confirmer.** `NO_PATH` est acquitté par un `InstallResult`
  `UNAVAILABLE` (à confirmer avec Nour).
- **Réactivité.** La cible de réaction sous 8 s dépend de l’état de la
  temporisation et de l’installation. Elle ne pourra être mesurée qu’avec la
  campagne, en séparant détection, confirmation, attente et installation dans
  `routing_log.jsonl`.
