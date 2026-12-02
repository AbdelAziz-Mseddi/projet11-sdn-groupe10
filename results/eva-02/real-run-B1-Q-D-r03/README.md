# Preuve EVA-02 — pilote intégré Q/D

- Run : B1-Q-D-r03
- Révision du dépôt exécutée : 8353c745d335a9bfc8acbbba1c80753d6380beec
- Configuration : sha256:cd731d891fcf6c09
- Manifeste : completed, sans erreur de validation
- Trafic réel h1→h2 : iperf connecté, environ 5 Mbit/s
- Collecte : 1184 métriques et 26 événements, identité run/configuration cohérente
- CTL-05 : expected_failure, coupure L24 à 60.272527 s, rétablissement à 120.486591 s
- Pendant la coupure : 28 fenêtres complètes, les deux sens de L24 signalés down, six autres arcs valides (168/168).

Ce dossier documente un pilote intégré réel du profil D, pas l'exécution complète des 150 runs de campagne.
