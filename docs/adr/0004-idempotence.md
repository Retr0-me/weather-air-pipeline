# ADR 0004 — Stratégie d'idempotence

- **Statut** : accepté
- **Date** : 2026-12-13

## Contexte

Un run peut être relancé : relance automatique après une erreur réseau, relance manuelle, backfill qui
chevauche des jours déjà chargés. **Relancer deux fois ne doit créer aucun doublon** et doit donner le
même résultat en aval.

## Options

| Option | Principe | Limite |
|---|---|---|
| Append + dédoublonnage en aval | On ajoute toujours, `staging` garde la ligne la plus récente | Le brut grossit sans fin ; chaque modèle doit penser au dédoublonnage ; erreurs silencieuses |
| Delete + insert par fenêtre de dates | On supprime la plage puis on réinsère | Fenêtres de tailles variables (1 jour, 30 jours) qui se chevauchent : complexe |
| **Clé naturelle + upsert, grain fixe d'un jour** | Une requête API = une ligne `(source, ville, jour)` ; `INSERT OR REPLACE` sur la clé primaire | Plus d'appels API en backfill (un par jour au lieu d'un par mois) |

## Décision

**Grain fixe + clé naturelle + upsert.**

- L'ingestion découpe toujours la période demandée en **jours UTC révolus** et fait une requête par
  `(source, ville, jour)`.
- `raw.openmeteo_responses` a une **clé primaire** `(source, location_id, day)`. L'écriture se fait par
  `INSERT OR REPLACE` : rejouer un jour remplace la ligne, et la contrainte rend un doublon impossible.
- Les jours non terminés sont refusés (`end < aujourd'hui`) : un jour partiel donnerait des agrégats
  journaliers faux, puis serait remplacé.
- Tout est en **UTC** : pas d'heure en double au passage à l'heure d'hiver (sinon `unique` casserait sur la
  nuit de 25 heures).
- En aval, dbt reconstruit `staging` (vues) et `marts` (tables) **intégralement** à chaque run. Le résultat
  est une fonction pure du brut, donc idempotent par construction.

## Conséquences

- Les relances automatiques de Prefect sont sans risque.
- Le test `unique_combination` sur la source et sur chaque modèle vérifie la propriété à chaque run.
- Le test d'intégration ingère deux fois la même période et vérifie que les comptes ne changent pas.
- Coût : un backfill d'un an = 365 × 5 villes × 2 sources = 3 650 appels, soit ~12 min avec le débit
  limité à 0,2 s entre appels. On reste sous les limites gratuites (5 000/h, 10 000/jour).
- Quand le volume grandira, les marts passeront en **incrémental** dbt (`merge` sur la même clé). La clé
  naturelle est déjà en place pour ça.
