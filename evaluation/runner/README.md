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

Après le gel INT-05, le lancement série doit utiliser la révision retenue,
le plan final et un modèle Isolation Forest entraîné sur des données
distinctes de la campagne. Depuis la racine du dépôt dans la VM :

```bash
sudo env "PYTHONPATH=$PWD" "$PWD/.venv/bin/python" -m evaluation.runner.campaign \
  --plan evaluation/plan.json --results /chemin/résultats --model /chemin/modele.joblib
```

La commande crée un reçu de gel et refuse une reprise qui change la révision,
le plan ou le modèle. Les essais déjà terminés sont sautés après vérification
du manifeste. Une exécution échouée est conservée pour analyse avant reprise.

Les [essais courts des six profils](../../results/eva-02/validation-profils-courts.json)
confirment le démarrage, les injections et l’arrêt dans la VM. Ils emploient
des durées raccourcies. Ils restent hors de la campagne finale.
