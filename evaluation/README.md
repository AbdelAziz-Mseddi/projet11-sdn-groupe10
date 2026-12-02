# Évaluation (EVA-01 à EVA-05)

Ce module prépare les campagnes et analyse leurs journaux. Le dépôt fourni décrit une configuration de conception, pas une campagne exécutée. Aucune métrique expérimentale n’est donc incluse avant le pilote réseau.

## EVA-01 · Plan

`plan.json` est le manifeste déterministe des 150 exécutions uniques. Chaque `run_id` inclut campagne, stratégie, profil et répétition. `config_hash` utilise maintenant la convention du collecteur CTL (`sha256:` + 16 premiers caractères du SHA-256 des octets exacts de `config/topology.json`) afin de pouvoir joindre les `MetricSnapshot`. `campaign_hash` identifie ensemble la topologie et la matrice. Les comparaisons RD-30 de B1 sont référencées par B2 et B3, sans être relancées. Les profils restent désignés par N, B, F6, F12, I et D ; ne pas inférer leur vérité terrain ou les arcs affectés sans une définition validée.

Le `main` fourni porte maintenant `collective-1.1`. Le plan a été régénéré depuis ses octets actuels : `config_hash = sha256:083f0d0cbb9c6c44` et `campaign_hash = be475ac9aa6ff9882d4e55a4dbd1425fa21b7e7ad038959934dcc8ec989ffee2`. Rejouer `python -m evaluation.manifest` si le catalogue ou les benchmarks changent. Le plan reste préparatoire; il ne gèle pas P5 et l’accord formel de COM-01 reste à consigner par les consommateurs.

```bash
python -m evaluation.manifest
```

Le temps du runner est écoulé depuis le début : préparation 0–30 s, référence 30–60 s, événement 60–120 s, récupération 120–300 s. Le seuil de récupération est 0,15.

Le laboratoire fournit les profils de référence Netem et l’exercice D de coupure/rétablissement L24. La matrice contient aussi B, F6, F12 et I, mais leurs actions d’injection ne figurent pas dans les snapshots fournis ; les implémenter et les figer avant d’autoriser la campagne.

## EVA-02 · Runner

`evaluation.runner.run` orchestre et archive un essai, y compris en cas d’échec. `evaluation.runner.mininet_d_adapter` conserve Mininet, le contrôleur intégré et le flux h1→h2 dans un processus propriétaire pendant tous les hooks; `inject` et `recover` coupent/rétablissent L24 sur ce même réseau. Le runner transmet au collecteur `P11_RUN_ID`, `P11_METRICS_OUT`, `P11_INVENTORY_OUT`, `P11_EVENTS_OUT` et `P11_T0_MONOTONIC_S`. Seul le hook d’injection reçoit `EVAL_PROFILE`; les étiquettes restent hors des entrées du détecteur. L’adaptateur couvre le profil D, pas encore B, F6, F12 ou I.

La commande complète du pilote D et les fichiers générés sont documentés dans [`runner/README.md`](runner/README.md).

Sans ces hooks, le runner archive `blocked_missing_lab_hooks` et termine avec un code non nul. Les mesures CTL et les fichiers de preuve Mininet sont écrits sous `raw/`.

## EVA-03 · Jeux de données

`evaluation.datasets.split` répartit les essais terminés en apprentissage, validation et test, par `comparison_key`. Les runs appariés restent dans le même ensemble et le test ne sert pas au réglage. `evaluation.datasets.prepare` applique ensuite le `FeatureBuilder` de DET aux journaux CTL triés par entité et horodatage. Il exige des intervalles de vérité terrain hors ligne dans `raw/ground-truth.jsonl` avec `run_id`, `entity_id`, `t_start_s`, `t_end_s` et `label` (`normal`, `anomaly` ou `unscorable`). Les profils injectés et labels ne font jamais partie des variables x1–x4. Sans données réelles et annotations complètes, aucun dataset n’est produit.

```bash
python -m evaluation.datasets.split --results results/raw-runs
python -m evaluation.datasets.prepare --results results/raw-runs
```

## EVA-04 · Analyse

L’analyse lit `raw/metrics.jsonl`, `raw/anomalies.jsonl`, les annotations hors ligne, et `raw/risk.jsonl` lorsqu’il existe. Les snapshots CTL produisent les métriques délai, pertes et débit service. Les métriques de classification ne sont calculées que pour les fenêtres valides annotées; les labels ne sont jamais déduits de toute la durée d’injection. Le retour à 0,15 est calculé sur le `RiskSnapshot.risk`, conformément à DEC-04, jamais sur le score AnomalySnapshot. Le `main` fournit l’intégration CTL-04/Flow Manager et peut écrire anomalies, risques, décisions et résultats d’installation lorsque `P11_EVAL_OUTPUT_DIR` est défini. Le runner configure ce dossier par run. Les horodatages des snapshots, labels et événements doivent partager l’origine run du collecteur avant de calculer classification et récupération. Tout dénominateur nul, fichier manquant ou seuil non atteint donne `null`, jamais zéro.

```bash
python -m evaluation.analysis.analyze --results results/raw-runs
```

### Limites d’interprétation issues des relectures

- Sur la branche B, Netem limite compte aussi les paquets qui attendent pendant les 5 ms de délai. La file réellement disponible est donc un peu inférieure à 50 paquets ; ne pas interpréter la limite de catalogue comme 50 places libres après le délai.
- CTL-02 lit les compteurs de port après Netem et les compteurs de flux au moment du match. En saturation, `flow_bps` peut dépasser le débit effectivement transmis. Rapporter ce champ comme débit comptabilisé du flux et utiliser les mesures de réception hôte pour le goodput.
- IPv6 reste actif dans les hôtes, bien que hors périmètre ; les messages ND/RS sont rejetés au premier switch. Écarter IPv6 des mesures de transit et noter ce choix si les captures hôtes le montrent.
- Les seuils initiaux DET (1000/3000 pps, tailles 128/512 octets) sont des valeurs de départ, pas une calibration expérimentale. La forêt utilise la graine 42 et cible 5 % de faux positifs sur les fenêtres normales de validation ; le modèle entraîné, la version effective de scikit-learn et les bornes calibrées doivent être archivés avant P5.

## EVA-05 · Campagne

La campagne des 150 essais attend les accords producteurs/consommateurs COM-01, les prérequis de gel INT-05, un pilote intégré EVA-02 vérifié et un modèle entraîné/calibré. Les preuves CTL-05 réelles sont archivées, mais elles ne remplacent pas le pilote EVA. Les reçus CTL-01/INT-01 portant un ancien `config_hash` ne valident pas le catalogue courant. Garder les données complètes hors Git ; déposer manifestes, synthèses, exclusions, captures légères et empreintes.
