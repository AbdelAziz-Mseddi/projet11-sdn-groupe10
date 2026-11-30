# controller

Responsable : Nour + équipe. Tâches : FM-05.

Intégrer les modules dans un point de lancement commun, à valider avec OS-Ken.

## Préparation FM-05

`integration.py` contient le noyau pur de l'orchestration, sans import
OS-Ken. Il accepte un lot cohérent de `MetricSnapshot`, transmet chaque mesure
au détecteur et à `RiskQosService`, met à jour `RoutingEngine`, puis remet une
éventuelle `RouteDecision` au Flow Manager. Un `InstallResult` asynchrone est
renvoyé par `on_install_result` au routeur.

Cette préparation est testable dès maintenant :

```bash
python -m unittest tests.test_controller_integration -v
```

Le lanceur OS-Ken réel reste volontairement en attente de CTL-04 dans `main`.
Il écoutera `controller.collector.app.EventMetricSnapshots`, passera les huit
enregistrements au noyau, appellera `FlowManagerApp.submit_route_decision`, et
recevra ensuite les résultats d'installation. Il ne doit pas dupliquer la
collecte, les sondes ni la logique de routage.
