# Contrats communs

Les cinq schémas JSON sont une base issue de la conception détaillée. COM-01 doit
les confronter au PDF déposé et aux consommateurs avant intégration. Le JSON
Schema contrôle la structure ; il ne contrôle pas tous les invariants temporels,
les correspondances de ports ou la réussite d’une installation.

Toute modification nécessite un exemple valide, un exemple invalide, une version
commune et une relecture par le producteur et le consommateur. Les données
manquantes restent `null` avec les indicateurs de validité appropriés.

Conventions : bit/s, octets, ms ; horloge monotone en secondes ; `entity_id` de la
forme `s2->s4`, `link_id` du catalogue, service `h1-h2`, génération aller-retour.
Les liens d’accès ne participent pas à l’agrégation de risque de cette version.

## Journal des modifications (COM-01)

| Date | Changement | Empreinte de configuration |
|---|---|---|
| 2026-12-02 | Décision d’équipe : `collective-1.1` est la version commune des cinq contrats **et** de `config/topology.json` (qui portait encore `1.0-proposal`). Plan d’évaluation régénéré. | `sha256:cd731d891fcf6c09` → `sha256:083f0d0cbb9c6c44` ; `campaign_hash` → `be475ac9…ffee2` |
| 2026-12-04 | Ajout du contrat HTTP `dashboard-1.0` (`DashboardHealth`, `DashboardState`, `CampaignState`) entre `tools/dashboard_api.py` et le frontend. Les cinq contrats `collective-1.1` et `config/topology.json` sont inchangés. | inchangée (`sha256:083f0d0cbb9c6c44`) |

Les preuves produites avant ce changement (CTL, INT-01, RSK-04, pilote EVA-02
B1-Q-D-r03…) restent valables pour la configuration `sha256:cd731d891fcf6c09`,
dont seul le champ `schema_version` diffère. Les essais de campagne doivent
porter `sha256:083f0d0cbb9c6c44`. Après le gel INT-05, `config/topology.json`
ne doit plus changer.

## Contrat HTTP du tableau de bord (`dashboard-1.0`)

Producteur : `tools/dashboard_api.py` (pont en lecture seule sur les journaux du
contrôleur). Consommateur : `frontend/` (Sentinelle). Le pont ne réécrit aucun
enregistrement `collective-1.1` : `DashboardState` les embarque tels quels via
`$ref` vers les cinq schémas ci-dessus.

| Route | Schéma | Exemples |
|---|---|---|
| `GET /api/health` | `DashboardHealth.schema.json` | `examples/DashboardHealth.{valid,invalid}.json` |
| `GET /api/state[?t=s]` | `DashboardState.schema.json` | `examples/DashboardState.{valid,invalid}.json` |
| `GET /api/campaign` | `CampaignState.schema.json` | `examples/CampaignState.{valid,invalid}.json` |
| `GET /api/topology` | `config/topology.json` tel quel | — |

Erreurs : `400` (paramètre `t` non numérique) et `404` renvoient `{"error": "…"}`.
Chaque réponse porte `schema_version: "dashboard-1.0"` ; le frontend lit
`/api/health` d’abord et refuse un pont d’une autre version (il reste alors en
simulation). Les exemples valides viennent du pilote EVA-02 à t = 70 s ; chaque
exemple invalide viole une seule règle : mode `simulation` servi par le pont,
débit envoyé sous forme de texte, cellule CSV vide transmise comme `""`.

`tests/unit/test_dashboard_contract.py` valide les exemples, les réponses HTTP
réelles du pont à cinq instants du pilote (dont la coupure L24 et la fin d’essai),
un essai vide, et vérifie que le frontend attend la même version.

Changement compatible (ajout d’un champ facultatif) : `dashboard-1.x`, frontend
mis à jour dans la même PR. Changement incompatible (champ retiré, renommé ou
de type différent) : `dashboard-2.0`, schéma, pont, types TypeScript et
`API_VERSION` du frontend modifiés ensemble.
