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

Le lanceur FM-05 est `controller.run`. Il charge le collecteur CTL-04, le Flow
Manager et l'adaptateur `IntegrationApp` dans le <em>même</em> processus
OS-Ken :

```bash
python -m controller.run --strategy Q --run-id pilote-001
```

L'adaptateur écoute `EventMetricSnapshots`, passe les huit enregistrements au
noyau, appelle `FlowManagerApp.submit_route_decision`, puis rend chaque
`InstallResult` au routeur. Il ne duplique ni collecte, ni sondes, ni logique
de routage.
