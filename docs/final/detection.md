# Détection d’anomalies

Le module traite les mesures du collecteur toutes les deux secondes, par
direction sur les liens de transit. Il publie un `AnomalySnapshot` qui donne
le score, sa validité, le rôle du détecteur et la confirmation. La mémoire du
risque reçoit uniquement le résultat actif. Le détecteur d’observation
permet la comparaison sur les mêmes fenêtres.

## Mesures utilisées

| Variable | Mesure |
|---|---|
| x1 | Paquets de données par seconde |
| x2 | Octets de données par seconde |
| x3 | Taille moyenne d’un paquet de données en octets |
| x4 | Variation absolue du débit en bit/s depuis la fenêtre précédente |

Le seuil utilise x1 et x3. Isolation Forest utilise les quatre variables
dans cet ordre. Les étiquettes de scénario et les instants d’injection
servent à l’analyse hors ligne. Une mesure invalide ou périmée suspend
le score et réinitialise la confirmation. Une fenêtre vide valide produit
un score nul.

## Deux détecteurs

Le détecteur à seuils normalise le nombre de paquets entre `T_bas` et
`T_haut`. Il accorde davantage de poids au débit en paquets lorsque
les paquets sont petits, en fonction de `S_petit` et `S_grand`. Les valeurs
initiales sont 1 000/3 000 paquets/s et 128/512 octets. Le score doit être
strictement supérieur à 0,6 pendant deux fenêtres consécutives pour
confirmer une alerte.

Isolation Forest apprend sur des fenêtres normales d’essais entiers.
Le modèle utilise 200 arbres et la graine 42. La médiane et le 95e centile
des scores normaux d’un autre lot fixent la normalisation. La cible de
calibration est de 5 % de faux positifs sur ces fenêtres normales.
Le protocole conserve le taux observé, les identifiants d’essai, les
métadonnées et l’empreinte du modèle avant d’exécuter le test final.

## Validation et limites

La [preuve synthétique DET-05](../../results/det-05/preuve-synthetique.json)
vérifie que les deux détecteurs traitent les mêmes fenêtres et que le score
d’observation ne modifie pas le risque. Dans ce contrôle, le risque atteint
1,0 avec l’alerte active et 0,0 quand on la neutralise.

Les paramètres à seuils doivent être évalués sur les profils réels émulés
B, F6, F12 et I. Les mesures étiquetées servent à rapporter les effectifs,
la précision, le rappel, le F1 et les faux positifs, pour le score brut
et les alertes confirmées. La calibration réelle des seuils et du modèle
reste à consigner avant le gel INT-05.

Un [premier pilote F12 de 300 s en stratégie Q](../../results/eva-02/controle-seuils-f12.json)
a été étiqueté à partir du reçu d’injection. Avec les réglages initiaux,
les alertes confirmées correspondent à 29 fenêtres positives et à
1 041 fenêtres négatives correctement reconnues. Ces effectifs proviennent
d’un seul essai F12. La calibration doit aussi comparer les tailles et
débits des autres profils et traiter séparément le faux positif sur B.
