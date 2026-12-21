# Power BI — modèle de données IDF Transit

Deux façons de brancher Power BI Desktop sur la plateforme, au choix.

## A. Connexion directe à PostgreSQL (recommandée, données fraîches)

1. *Obtenir les données* → **Base de données PostgreSQL**.
2. Serveur : `127.0.0.1:5434` · Base : `transit` · Mode : **Import** (ou DirectQuery).
3. Identifiants **base de données** : `bi_reader` / mot de passe du rôle (dev : `bi_reader`).
   Ce rôle ne peut lire **que** le schéma `bi` : aucune donnée brute ni table interne n'est exposée.
4. Cocher les vues du schéma `bi` : `dim_ligne`, `fait_ponctualite_horaire`, `fait_perturbation`,
   `synthese_type_perturbation`, `qualite_detection`, `etat_lignes_actuel`.

## B. Fichiers exportés (hors connexion)

Le job Dagster `export_powerbi` (chaque matin à 6 h 30, ou à la demande) écrit chaque vue en
**CSV** (UTF-8 avec BOM, séparateur `;`, virgule décimale : lisible tel quel par Power BI et Excel
en français) et en **Parquet** dans le volume de données, dossier `exports/powerbi`.
Pour les récupérer sur le poste :

```bash
docker cp idf-dagster:/data/exports/powerbi ./powerbi-export
```

Puis *Obtenir les données* → **Dossier** (ou Texte/CSV).

## Modèle en étoile

```
dim_ligne (code_ligne) 1 ──── * fait_ponctualite_horaire (code_ligne, jour, heure)
dim_ligne (code_ligne) 1 ──── * fait_perturbation (code_ligne, debut, type_perturbation…)
dim_ligne (code_ligne) 1 ──── 1 etat_lignes_actuel (code_ligne)
```

- Relations : `dim_ligne[code_ligne]` → les tables de faits, cardinalité 1-plusieurs, filtre unique.
- Ajouter une table de dates (`CALENDAR`) reliée à `fait_ponctualite_horaire[jour]` et `fait_perturbation[jour]`.
- Mesures : copier [`mesures.dax`](mesures.dax).
- Thème : *Affichage → Thèmes → Parcourir* → [`theme-idf-transit.json`](theme-idf-transit.json).

## Pages suggérées

1. **Vue d'ensemble** : cartes « Ponctualité », « Retard moyen », « Perturbations », « Lignes dégradées » ;
   courbe ponctualité par heure ; segment par mode.
2. **Perturbations** : retard supplémentaire par type (barres), prévues / imprévues, détail filtrable.
3. **Lignes** : matrice ligne × heure colorée par ponctualité (mise en forme conditionnelle).
4. **Détection** : taux de détection et délai médian par effet.

Le fichier `.pbix` n'est pas versionné (format binaire, généré par Power BI Desktop sous Windows) ;
tout ce qu'il faut pour le reconstruire en quelques minutes est ici.
