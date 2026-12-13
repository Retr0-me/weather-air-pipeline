# ADR 0005 — Stratégie de tests qualité

- **Statut** : accepté
- **Date** : 2026-12-13

## Contexte

Des données fausses affichées avec assurance sont pires que pas de données. Il faut détecter les problèmes,
distinguer ce qui doit **bloquer** de ce qui doit seulement **alerter**, et rendre l'état de la qualité
visible.

## Options

| Option | Pour | Contre |
|---|---|---|
| Great Expectations / Soda | Très complets, rapports riches | Un outil et une configuration de plus, redondants avec dbt ici |
| Contrôles en Python dans l'ingestion | Arrêt au plus tôt | Ne voit pas les données transformées ; logique dispersée |
| **Tests dbt (génériques + singuliers), avec sévérité** | Au même endroit que les modèles ; exécutés dans l'ordre du lignage par `dbt build` ; documentés avec le modèle | Expressivité limitée au SQL (suffisant ici) |

## Décision

**Tests dbt à deux niveaux de sévérité**, plus une validation structurelle minimale à l'ingestion.

1. **Ingestion** : refuse une réponse sans `hourly.time`, avec une variable absente ou avec des listes de
   longueurs différentes. Le brut n'est jamais une poubelle.
2. **Tests génériques** : `not_null`, `unique`, `accepted_values`, `relationships`, plus deux tests maison
   sans dépendance externe (`value_between` pour les plages plausibles, `unique_combination` pour les clés
   composites).
3. **Règles personnalisées** (`dbt_project/tests/`) :
   - `assert_no_future_observations` (**critique**) : aucune observation dans le futur (bug de fuseau ou de
     fenêtre) ;
   - `assert_daily_temperature_ordering` (**critique**) : min ≤ moyenne ≤ max (bug de calcul) ;
   - `assert_aqi_bands_contiguous` (**critique**) : tranches AQI sans trou ni chevauchement (sinon la
     jointure perd ou duplique des lignes) ;
   - `assert_complete_hourly_coverage` (**avertissement**) : 24 h de météo et ≥ 90 % d'heures avec données
     air par jour ;
   - `assert_data_is_fresh` (**avertissement**) : dernière donnée de moins de 3 jours.

**Règle de sévérité** : par défaut, tout test est `error`. Il bloque si sa violation rend le résultat
**faux** (doublon, valeur impossible, incohérence). Il est `warn` si la violation rend le résultat
**incomplet mais juste** (trou de données, retard), ou si le seuil reste discutable (pluie > 150 mm/h).

## Conséquences

- `dbt build` exécute modèles et tests dans l'ordre du DAG. Un test critique en échec saute tous les modèles
  en aval et termine en code ≠ 0. Le flow lève alors une erreur, alerte et **ne publie pas** : le dashboard
  garde la dernière version valide.
- `run_results.json` est résumé dans `pipeline_status.json` (réussis, avertissements, échecs, détail), que
  le dashboard affiche comme indicateur de qualité.
- Le test d'intégration corrompt volontairement une température (999 °C) et vérifie que le pipeline s'arrête.
- Limite : ces tests portent sur la forme et la plausibilité, pas sur la vérité terrain. Comparer aux
  stations de mesure réelles (data.gouv.fr) serait l'étape suivante.
