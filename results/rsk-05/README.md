# RSK-05 · Traces risque et retour — SYNTHÉTIQUES

**Ce ne sont pas des mesures réseau.** Les fenêtres de 2 s suivent les profils
analytiques du rapport de conception (N, B, F6, F12, I, D entre 60 et 120 s). Le
code exécuté est réel : détecteur à seuils (`DetectionService`, DET-03) puis
`RiskQosService` (RSK-01 à RSK-04). Le choix de branche utilise
`ReferenceGuards` (règles RTE-02 du rapport) en attendant `controller/routing` ;
l’installation est supposée immédiate.

| Champ | Valeur |
|---|---|
| run_id | `synthetic-RSK05-<profil>-<stratégie>` |
| Révision du code | `33f0eb0` (branche `feat/RSK-01-05-qos-risque`) |
| config_hash | empreinte de `config/topology.json` (révision 2) |
| Commande | `python tests/integration/rsk05_traces.py --out results/rsk-05` |
| Figure | `python tests/integration/rsk05_figure.py .` (matplotlib) |
| Environnement | Windows 11, Python 3.11.9, numpy/scikit-learn de `requirements-dev.txt` |
| Vérification | `python -m unittest tests/integration/test_rsk05_traces.py -v` (7 tests) |

## Fichiers

- `resume-traces.json` : 24 traces (B1 : Q/R/RD30 × 6 profils ; B3 : RD15/RD60 ×
  F6/F12/I) ; détection, départ de A, retour sur A, R au retour, premier R < 0,15,
  nombre de bascules. `null` = non atteint (jamais remplacé par 300 s).
- `traces-F6-F12-I.csv` : séries par fenêtre pour F6, F12 et I.
- `figure-F6-risque-retour.png` : R(s2→s4) sous F6 pour RD15/RD30/RD60/R.

## Lecture

| Trace | Départ de A | Retour sur A | R au retour | Premier R < 0,15 |
|---|---:|---:|---:|---:|
| F6-Q | — | — | — | 198 s (mesuré, λ = 0) |
| F6-R | 66 s | pas de retour | — | non atteint |
| F6-RD15 | 66 s | 166 s | 0,114 | 162 s |
| F6-RD30 | 66 s | 208 s | 0,125 | 202 s |
| F6-RD60 | 66 s | 294 s | 0,128 | 282 s |
| F12-Q | 64 s | 124 s | 0,872 (ignoré) | 202 s |
| I-Q | 64 s | 114 s, **6 bascules** | — | 192 s |
| I-RD30 | 64 s | 198 s, 2 bascules | 0,125 | 192 s |
| D (Q, R, RD30) | 62 s (PHYS_FAILURE) | 126 s | 0 | — |

- Le retour suit le coût conjoint : il a lieu à la deuxième fenêtre où
  R(s2→s4) ≤ 0,1331, soit un gain d’au moins 10 % de J(A) sur J(B). L’instant est
  celui prévu par H·log2(R_dernière alerte / 0,1331), arrondi à la fenêtre, plus
  une fenêtre de confirmation, pour H = 15, 30 et 60 s.
- 0,15 est franchi 4 à 12 s **avant** le retour : c’est un indicateur de
  récupération, pas une commande.
- R (persistant) ne revient jamais après une alerte ; sous D (sans alerte) il
  revient comme Q : le retour dépend du coût, pas de la stratégie seule.
- Sous I, Q bascule 6 fois (instabilité) ; RD30 ne bascule que 2 fois.
- La dernière alerte vaut ≈ 0,956 et non 0,8 : sous F6/F12 les petits paquets
  donnent un score de seuil plus élevé que l’exemple du rapport.
