# Contribuer

## Une tâche et une branche

Choisir une ligne du Google Sheet et y indiquer la prochaine action.
Créer sa branche depuis `main` à jour :

```bash
git switch main
git pull --ff-only
git switch -c feat/INF-02-topologie
```

Remplacer l’ID et le nom par ceux de sa tâche. `fix/` convient à une correction,
`docs/` à une modification documentaire. Ne pas réécrire l’historique partagé.

## Avant la proposition de fusion

- Exécuter `make check` et les vérifications pertinentes de son module.
- Ajouter les instructions et une preuve reproductible, avec les limites connues.
- Vérifier les dépendances de la tâche avec les membres qui les fournissent.
- Faire relire les contrats, paramètres communs et points de lancement par leurs
  producteurs et consommateurs avant de les modifier.

Pousser la branche et ouvrir une pull request (PR), puis renseigner son lien dans
le Sheet. Utiliser le modèle fourni. Le code terminé par son auteur correspond à
**À vérifier / intégrer**. Une tâche devient **Terminé** après preuve et accord du
membre qui utilise son résultat.

## Relecture et intégration

Nour coordonne les fusions. Pour chaque validation INT-01 à INT-05, le
responsable indiqué dans le Sheet organise le test et dépose la preuve.
Les relecteurs indiqués rejouent le test ou examinent la trace.
Une correction du Flow Manager doit aussi être relue par Seifeddine ou Oussema.
Ne pas auto-approuver les changements d’interface. Si le contrôle automatisé passe,
cela ne valide pas les expériences réseau : les preuves d’intégration restent
nécessaires. La règle de relecture s’applique même sans protection de branche
techniquement imposée par GitHub.

## Signaler un blocage

Indiquer dans le Sheet : ID concerné, symptôme, résultat attendu, commande ou
preuve, ce qui manque et personne attendue. Ne pas masquer un blocage avec une
valeur zéro ou un succès fictif. Avancer sur les fonctions indépendantes avec des
exemples marqués comme synthétiques.

## Résultats et fichiers volumineux

Ne pas pousser de captures longues, gros jeux de données, modèles ou secrets.
Les données complètes restent dans l’espace partagé du groupe ; le dépôt conserve
un manifeste, de petits exemples et les scripts pour les lire. Aucun dépôt de
résultats n’est déclaré terminé sans vraie exécution enregistrée.
