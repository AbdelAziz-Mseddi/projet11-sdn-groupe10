# Vérifications à développer

`unit/` reçoit les tests des calculs, états, formats et cas limites des modules.
`integration/` reçoit les scénarios qui exercent leurs échanges et le réseau réel
émulé. Un test n’est ajouté qu’avec un comportement spécifié et un résultat attendu.

Le contrôle `make check` initial valide le catalogue, les schémas et le plan de
tâches. Il ne prétend pas valider le routage, les sondes ou le ML.
