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
