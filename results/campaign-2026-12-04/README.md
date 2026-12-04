# Campagne du 4 décembre 2026

Les 150 essais de 300 s ont été validés. Le corpus définitif comporte 150 séries de débit et pertes côté récepteur.

| Document | Contenu |
|---|---|
| [Comparaisons appariées](comparaisons-appariees.csv) | Effectifs, médianes de chaque variante et médiane des écarts par paire |
| [Coût OpenFlow](control_overhead.csv) | Messages et octets par seconde, temps de boucle du contrôleur et mémoire |
| [Audit](audit-mesures.json) | Rapport de complétude et qualité de la collecte |
| [Rejeu du guide](verification-guide.json) | Clone neuf, 189 tests unitaires, quatre commutateurs, ping 3/3 et panne L24 de 300 s |

La campagne d’origine a utilisé [68815cc](https://github.com/AbdelAziz-Mseddi/projet11-sdn-groupe10/commit/68815cc77f28e1c630b480f843656a3324125531).
Onze séries iperf3 ont été récupérées et rapprochées des totaux du récepteur. Six essais
ont été rejoués sur [97981ce](https://github.com/AbdelAziz-Mseddi/projet11-sdn-groupe10/commit/97981ce239d7471ad2732a5b6a7488c164dcb482)
avec une attente supplémentaire lors de l’arrêt du serveur de mesure. Un essai présente
un écart de 5,16 s entre fenêtres de télémétrie. Le code, les traces originales, les reprises
et les paramètres gelés sont regroupés dans la remise de l’équipe.
