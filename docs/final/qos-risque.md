# Rapport final · Coût QoS et mémoire du risque

Contribution de Mohamed Amine Kallel · Groupe 10 · tâches RSK-01 à RSK-05

## Rôle dans la chaîne

Le module reçoit les `MetricSnapshot` du collecteur et les `AnomalySnapshot`
du détecteur actif. Il fournit au routage, pour chacun des huit arcs de
transit, un coût QoS `q_e`, un risque `r_e`, le poids `w_e = q_e + λ·r_e` et la
fraîcheur de ces valeurs. Il publie aussi les `RiskSnapshot` des arcs et des
commutateurs de transit s2 et s3. Le code est dans
[controller/qos](../../controller/qos) et [controller/risk](../../controller/risk).
Il ne dépend pas d’OS-Ken.

## Coût QoS (RSK-01)

`q_e = 0,001 + 0,4·d + 0,3·u_ext + 0,3·p`, avec `d = clip(délai/20 ms)`,
`p = clip(pertes/5 %)` et `u_ext = clip((data_bps − flow_bps)/capacité)`. Le débit
du service est retiré de la charge de l’arc. Les deux branches sont donc
comparées sur la charge des autres trafics, quelle que soit la branche active.

Les tests reproduisent tous les exemples du rapport de conception :
J(A)/J(B) = 0,164/0,404 au nominal, 0,364/0,404 sous F6 et 1,084/0,404 sous F12.
Avec le risque, J_RD(A) vaut 1,564 sous F6. Le retour vers A exige R ≤ 0,1331.
Une donnée absente rend le coût inconnu ; elle n’est jamais remplacée par zéro.
Un arc coupé (`link_down`) est `DOWN` et doit être retiré du graphe. Un arc en
service sans mesure fiable reste `INCOMPLETE`.

## Mémoire du risque (RSK-02)

`R(t) = max(A(t), R·2^(−Δt/H))` pour RD-H, `max(A(t), R)` pour R, avec `A` égal
au score normalisé si l’alerte est confirmée et 0 sinon. Un état est conservé
par arc. Une fenêtre invalide ou manquante gèle le risque. La décroissance n’est
appliquée que sur une fenêtre réellement observée (Δt ≤ 2 s). Un silence n’est
donc jamais oublié a posteriori, même si le contrôle périodique a manqué un
cycle. Après plus de 6 s sans observation valide, l’estimation est marquée
`stale`. Les doublons et les horodatages anciens sont ignorés et journalisés.
Preuves : 0,8 devient 0,4 après H secondes valides pour H = 15, 30 et 60. R
franchit 0,15 à la fenêtre prévue (38, 74 et 146 s). Après 30 s de silence, une
seule fenêtre de décroissance est appliquée au lieu de 32 s.

## Agrégation des transits (RSK-03)

Le risque de s2 (ou s3) est le maximum des risques connus de ses quatre arcs
inter-commutateurs. Un arc qui entre dans s2 ou s3 reprend ce risque. Les liens
d’accès sont exclus. Avec R(s2→s4) = 0,8, la pénalité de A vaut 1,6 à l’aller et
0,8 au retour, comme dans le rapport. Une source absente rend l’agrégat `stale`
sans le mettre à zéro. Sans aucune estimation, le risque reste `null`.

## Branchement sur les données (RSK-04)

`RiskQosService` contrôle les contrats avant toute mutation. Seul le rôle
`active` alimente la mémoire. Le détecteur actif doit correspondre à la
stratégie (seuils pour Q/R/RD, Isolation Forest pour RD-ML). Le contrôleur
intégré (`controller/integration.py`) appelle ce service entre le détecteur et
le routeur.

Les [mesures réelles du laboratoire](../../results/rsk-04/README.md) ont été
rejouées dans le même enchaînement. Le jeu comprend 1 048 `MetricSnapshot` de
trois essais : à vide, iperf3 5 Mbit/s, et coupure de L24. On obtient 0 erreur
de contrat et 1 310 `RiskSnapshot` conformes. À vide, avec les sondes
calibrées, le coût médian vaut 0,034 à 0,045 sur A et 0,094 à 0,097 sur B, pour
0,041 et 0,101 dans les exemples. Sous iperf3, les arcs du service sont
utilisés à 52 %, mais leur charge extérieure reste de 0,0004 : le service ne se
pénalise pas. Pendant la coupure, L24 est `DOWN` dans 22 cas sur 22. Les six
autres arcs restent utilisables par le routeur dans 66 cas sur 66, et le risque
de L24 est gelé sans être effacé.

Deux réglages viennent de ces données. La tolérance `flow_bps > data_bps` passe
de 5 % à 10 %, parce que la gigue réelle atteint 6,8 %. Le `config_hash` ne
dépend plus des fins de ligne de la copie du dépôt.

## Risque et retour (RSK-05)

Les [traces synthétiques](../../results/rsk-05/README.md) suivent les profils
analytiques du rapport. Elles passent par le vrai détecteur et le vrai module de
risque. La décision applique les garde-fous de RTE-02 : 10 %, deux fenêtres et
10 s.

![R(s2→s4) sous F6](../../results/rsk-05/figure-F6-risque-retour.png)

- Sous F6, le retour sur A a lieu à 166, 208 et 294 s pour H = 15, 30 et 60 s.
  C’est la deuxième fenêtre où R ≤ 0,1331. R passe sous 0,15 entre 4 et 12 s plus
  tôt : 0,15 reste un indicateur de récupération.
- Avec la stratégie R, le service ne revient pas sur A après une alerte. Sous la
  panne D, sans alerte, il revient à 126 s comme avec Q.
- Q reste sur A sous F6 (0,364 < 0,404). Sous l’intermittent I, Q bascule six
  fois contre deux pour RD30.

## Limites

- Les traces RSK-05 sont analytiques. Elles valident la logique, pas les
  performances du réseau émulé. La campagne EVA-05 fournira les mesures.
- Les traces RSK-05 utilisent un routeur de référence. INT-03 obtient les mêmes
  instants de bascule et de retour avec `controller/routing`.
- Les essais réels disponibles sont bénins : aucune alerte réelle n’a encore
  traversé la mémoire. Un essai F6, F12 ou I au laboratoire reste à faire.
- Le détecteur exige `valid` (données et qualité) au lieu de `data_valid`. Une
  fenêtre dont toutes les sondes sont perdues gèle donc le risque au lieu de
  transmettre l’alerte. Le cas a été observé sur des données réelles à la fin de
  la coupure de L24. La correction relève de DET-03.
- `flow_bps` et `data_bps` ne couvrent pas exactement la même fenêtre (CTL-02).
  Une sous-estimation de `flow_bps` apparaît comme une charge extérieure fictive
  (`u_ext` jusqu’à 0,127 sous iperf3). Le coût ne peut pas la détecter ; elle se
  corrige dans le collecteur.
