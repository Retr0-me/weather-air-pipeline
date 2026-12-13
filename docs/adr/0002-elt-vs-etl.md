# ADR 0002 — ELT plutôt qu'ETL

- **Statut** : accepté
- **Date** : 2026-12-13

## Contexte

Il faut décider où transformer les données : en Python avant le chargement (ETL), ou en SQL après avoir chargé
le brut dans l'entrepôt (ELT).

## Options

| Option | Pour | Contre |
|---|---|---|
| **ETL** (Python transforme, puis charge) | Contrôle fin en code ; on ne stocke que le propre | La donnée brute est perdue : un bug de transformation est irrattrapable sans rappeler l'API ; logique dispersée dans le code, peu lisible pour un analyste ; pas de lignage automatique |
| **ELT** (charge le brut, transforme en SQL avec dbt) | Le brut est conservé tel quel, horodaté : on peut **rejouer** toutes les transformations à volonté ; SQL versionné, testé, documenté, lignage généré par dbt ; séparation nette ingestion / transformation | Stocke plus de données (le JSON complet) ; dépend de la puissance SQL de l'entrepôt |

## Décision

**ELT.** L'ingestion ne fait qu'**extraire et charger** : la réponse JSON est stockée sans aucune modification
dans `raw.openmeteo_responses`. Elle vérifie seulement que la structure est exploitable (bloc `hourly`
présent, listes de même longueur). Toute la logique métier vit dans dbt : `staging` (dépliage, typage,
renommage avec unités) puis `marts` (faits horaires, agrégats journaliers, analyse vent × particules).

## Conséquences

- Corriger un modèle dbt suffit à recalculer tout l'historique, sans appel à l'API.
- Le brut sert de piste d'audit : `payload_sha256`, `run_id` et `ingested_at` indiquent quelle réponse a
  produit quelle ligne.
- Le volume brut reste faible ici (~50 Ko par réponse). À grande échelle, on archiverait le brut en
  Parquet sur un stockage objet (S3, GCS), avec une politique de rétention.
