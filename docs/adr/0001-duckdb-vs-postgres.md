# ADR 0001 — DuckDB plutôt que PostgreSQL comme entrepôt

- **Statut** : accepté
- **Date** : 2026-12-13

## Contexte

Le pipeline stocke quelques milliers de lignes horaires par jour (5 villes × 24 h × 2 sources) et doit
tourner en local, gratuitement, en une commande, sur Windows, macOS et Linux. La charge est analytique
(agrégations, jointures sur des séries temporelles), avec un seul écrivain (le pipeline) et quelques lecteurs
(dashboard, docs).

## Options

| Option | Pour | Contre |
|---|---|---|
| **DuckDB** (fichier embarqué) | Moteur colonnaire fait pour l'analytique ; zéro serveur ; lit le JSON nativement ; adaptateur `dbt-duckdb` mature ; un fichier = facile à copier, sauvegarder, publier | **Un seul processus écrivain à la fois** ; pas d'accès réseau multi-utilisateur ; pas de droits par rôle |
| **PostgreSQL** (conteneur) | Concurrence complète (MVCC), rôles et droits, standard en entreprise | Un service de plus à opérer ; moteur orienté transactions (OLTP), moins efficace pour les agrégats ; volume et migrations à gérer |
| SQLite | Embarqué, ultra simple | Orienté transactions, typage faible, pas d'adaptateur dbt maintenu officiellement |

## Décision

**DuckDB.** C'est le bon outil pour un volume analytique modeste avec un seul écrivain. Il supprime un service
à opérer et va avec l'approche ELT (le JSON brut est déplié directement en SQL).

## Conséquences

- La limite « un seul écrivain » est traitée explicitement :
  - les runs ne s'exécutent jamais en parallèle (`limit=1` côté Prefect) ;
  - le dashboard ne lit **jamais** la base de travail, il lit une copie publiée de façon atomique
    (voir [ADR 0006](0006-publication-base-de-lecture.md)).
- Passer à l'échelle (plusieurs écrivains, beaucoup d'utilisateurs, To de données) imposerait de migrer vers
  un entrepôt serveur (Postgres, BigQuery, Snowflake, MotherDuck). Les modèles dbt resteraient presque
  identiques : seuls l'adaptateur et quelques fonctions JSON changeraient.
