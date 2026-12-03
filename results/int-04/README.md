# INT-04 · Chaîne réelle Q, R et RD30 sous F12

Les trois essais de 300 s ont tourné dans la VM Mininet sur la même
révision `0d2b00e`, le même plan (`comparison_key=F12-r01`) et la même
empreinte `sha256:083f0d0cbb9c6c44`. Le service UDP est réglé à 2 Mbit/s.
Le profil injecte un trafic UDP h3 → h4 sur L24 entre 60 et 120 s, avec
une charge utile de 128 octets. Le débit offert est mesuré dans le reçu
d’injection de chaque essai. Les essais relèvent de la validation avant gel.

| Stratégie | Première alerte confirmée | B vérifié | A de nouveau vérifié | Risque sur s2→s4 après 30 s sans alerte | Premier risque < 0,15 |
|---|---:|---:|---:|---:|---:|
| Q | 63,199 s | 69,210 s | 125,210 s | 0,478180 | 203,204 s |
| R | 63,212 s | 65,224 s | Aucun retour observé | 0,956250 | Non atteint |
| RD30 | 63,194 s | 65,203 s | 201,206 s | 0,478136 | 203,194 s |

Les temps du tableau sont comptés depuis le début de chaque essai. Après
la dernière alerte, le risque de RD30 passe de 0,956250 à 0,478136 en
environ 30 s. Sous Q, le risque est calculé mais son poids dans la décision
est nul. Sous R, la mémoire persistante garde le risque et le service
reste sur B. RD30 revient vers A au moment où les coûts et garde-fous
autorisent le changement. À la décision de retour, le risque vaut 0,150609.
Le seuil de 0,15 sert d’indicateur de récupération dans les résultats.

Le [reçu](preuve-f12.json) associe les deux fenêtres qui confirment
l’alerte, son entrée dans la mémoire, les coûts recalculés à partir des
mesures et des risques journalisés, puis l’installation vérifiée dans
les deux sens. Le flux UDP aller est aussi observé en aval sur la branche
installée. La VM a vérifié son nettoyage après chaque exécution.

Pour vérifier à nouveau les traces, extraire le dossier `calibration/` des
preuves locales, puis exécuter depuis la racine du dépôt :

```bash
PYTHONPATH="$PWD" python3 tests/integration/int04_lab.py \
  --results /chemin/calibration --output /chemin/preuve-f12.json
```

Une seule répétition par stratégie suffit ici à vérifier la chaîne et son
comportement sur F12. Elle ne donne pas la variabilité sur les profils
et répétitions de la campagne.
