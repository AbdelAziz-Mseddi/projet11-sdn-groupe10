# INT-01 · Essai du Flow Manager FM-02

Essai du 28 novembre 2026 dans la VM Ubuntu du projet. Le laboratoire et le
collecteur viennent de `main` à la révision `21f46a5`. L’installateur vient de
la [branche FM-02 de Nour à la révision fa84f43](https://github.com/AbdelAziz-Mseddi/projet11-sdn-groupe10/tree/fa84f4355f620d45a44ddc046f46e39e1aefc458).

Deux sessions indépendantes ont été lancées avec
`P11_REFERENCE_BRANCH=A` puis `P11_REFERENCE_BRANCH=B`.
Le contrôleur OS-Ken a chargé `controller.flow_manager.app`. Les règles
ont été installées par cet installateur. Les compteurs OpenFlow ont été
lus avec `ovs-ofctl dump-flows`.

| Session | Pings h1 → h2 et h2 → h1 | Chemin confirmé | h3 → h4 sur L24 |
|---|---|---|---|
| A | 3/3 dans chaque sens | L12 et L24 | 259 reçus, 0 perdu |
| B | 3/3 dans chaque sens | L13 et L34 | 259 reçus, 0 perdu |

Les quatre commutateurs ont répondu aux barrières à chaque session. Le
trafic fixe a été mesuré avec `iperf3 -u -t 3 -b 1M`. Les compteurs de
la catégorie fixe confirment le port 3 vers 2 de s2 et le port 1 vers 4
de s4 sur l’aller. Le nettoyage a été vérifié après chaque session.

Le [relevé complet](essai-fm02-guide.json) contient les journaux du
contrôleur, les pings, la sortie iperf3 et les règles fixes observées.
L’essai couvre les deux positions stables demandées par FM-02.
Le changement de branche dans une session relève de FM-03.

Relecture INT-01 par Nour et Oussema, puis clôture après intégration de FM-02.
