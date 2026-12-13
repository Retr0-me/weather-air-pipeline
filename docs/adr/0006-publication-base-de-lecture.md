# ADR 0006 — Publier une base de lecture séparée pour le dashboard

- **Statut** : accepté
- **Date** : 2026-12-13

## Contexte

DuckDB n'autorise qu'**un processus** ouvert en écriture sur un fichier, et ce verrou empêche les autres
processus de l'ouvrir, même en lecture. Le dashboard (conteneur séparé) doit pouvoir lire pendant que le
pipeline écrit. Il ne doit jamais afficher un état à moitié reconstruit ni des données qui ont échoué aux
tests.

## Options

| Option | Limite |
|---|---|
| Dashboard et pipeline sur le même fichier | Erreurs de verrou pendant chaque run ; lecture possible d'un état intermédiaire |
| Exporter les marts en Parquet / CSV | Un format de plus à maintenir ; perte du SQL côté dashboard |
| **Copie publiée de façon atomique (blue/green)** | Disque doublé (quelques Mo ici) |

## Décision

Le pipeline travaille sur `warehouse.duckdb`. **Seulement si `dbt build` réussit**, il fait un `CHECKPOINT`,
copie le fichier vers `serving.duckdb.tmp`, puis le renomme en `serving.duckdb` avec `os.replace`
(opération atomique sur un même système de fichiers). Le dashboard ouvre `serving.duckdb` en `read_only`.

## Conséquences

- Le dashboard voit soit l'ancienne version complète, soit la nouvelle, jamais un mélange.
- Si les tests échouent, la publication n'a pas lieu : la dernière version valide reste en ligne et le
  bandeau d'erreur s'affiche (lu dans `pipeline_status.json`).
- C'est le même principe qu'un déploiement blue/green ou qu'un « swap » de tables dans un entrepôt cloud.
