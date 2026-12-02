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

Les preuves produites avant ce changement (CTL, INT-01, RSK-04, pilote EVA-02
B1-Q-D-r03…) restent valables pour la configuration `sha256:cd731d891fcf6c09`,
dont seul le champ `schema_version` diffère. Les essais de campagne doivent
porter `sha256:083f0d0cbb9c6c44`. Après le gel INT-05, `config/topology.json`
ne doit plus changer.
