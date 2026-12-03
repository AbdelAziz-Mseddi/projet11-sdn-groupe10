# Runner Mininet

Le [guide de déploiement](../../DEPLOIEMENT.md) conduit de la VM à un essai D
complet. Le runner vérifie l’inventaire, le schéma et les empreintes des
mesures. Le même processus conserve le réseau Mininet pour préparer, lancer,
injecter, rétablir et arrêter chaque essai. Chaque échec garde son manifeste
et ses journaux.

## Deux modes de trafic

- Sans option, le pilote D historique utilise un flux TCP de 5 Mbit/s.
- Avec `--campaign-traffic`, le service utilise UDP à 2 Mbit/s avec des
  charges utiles de 1 200 octets. Un ping de service est envoyé toutes
  les 200 ms. Le manifeste identifie le mode de trafic.

| Profil | Événement |
|---|---|
| N | Aucun trafic perturbateur |
| B | UDP h3 → h4 à 6 Mbit/s, 1 200 octets |
| F6 | UDP h3 → h4 à 6 Mbit/s, 128 octets |
| F12 | UDP h3 → h4 à 12 Mbit/s, 128 octets |
| I | F12 pendant 60–70 s, 80–90 s et 100–110 s |
| D | Coupure des deux extrémités de L24 à 60 s, retour à 120 s |

Les reçus UDP donnent les instants observés par le processus émetteur,
le nombre de datagrammes et le débit offert. Pour un essai D, les reçus
vérifient l’état et les profils des ports. En mode campagne, après un
essai au format prévu, lancer l’annotation hors ligne :

```bash
.venv/bin/python -m evaluation.datasets.annotate /chemin/résultats/B1-Q-F12-r01
```

## Série finale

Valider d’abord les 22 essais de développement, séparés des 150 essais de
campagne. Dans la VM, depuis la racine du dépôt :

```bash
.venv/bin/python -m evaluation.runner.freeze \
  --development /chemin/developpement --output /chemin/int05
```

Le contrôle recalcule les performances sur les fenêtres de validation,
sélectionne les seuils et produit les artefacts et le reçu de validation.
Le lancement série utilise la révision retenue et ces artefacts. Renseigner
`debit_reference_mesure` en bit/s à partir du goodput de la phase de
référence du pilote nominal.

```bash
sudo env "PYTHONPATH=$PWD" "$PWD/.venv/bin/python" -m evaluation.runner.campaign \
  --plan evaluation/plan.json --results /chemin/résultats \
  --model /chemin/int05/iforest.joblib --threshold-config /chemin/int05/thresholds.json \
  --nominal-service-bps "$debit_reference_mesure"
```

La commande fige la révision, le plan, le catalogue, les détecteurs, les
paramètres de routage et les versions de la VM dans `freeze.json`. La
reprise vérifie les empreintes et saute les essais déjà terminés. Les
archives des essais échoués sont conservées pour analyse avant reprise.

Les [essais courts des six profils](../../results/eva-02/validation-profils-courts.json)
confirment le démarrage, les injections et l’arrêt dans la VM. Ils emploient
des durées raccourcies. Ils restent hors de la campagne finale.
