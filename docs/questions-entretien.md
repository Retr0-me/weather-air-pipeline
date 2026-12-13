# 10 questions d'entretien probables (et éléments de réponse)

## 1. Pourquoi ELT plutôt qu'ETL ?

Je garde la réponse brute de l'API telle quelle dans `raw`. Si je trouve un bug dans une transformation,
je corrige le modèle dbt et je recalcule tout l'historique **sans rappeler l'API**. Le brut sert aussi de
piste d'audit (`run_id`, `ingested_at`, hash). Les transformations sont en SQL versionné, testé et documenté,
avec un lignage généré automatiquement. Le coût : stocker le JSON complet, négligeable ici.
→ [ADR 0002](adr/0002-elt-vs-etl.md)

## 2. Comment garantissez-vous qu'un run relancé ne crée pas de doublons ?

Grain fixe et clé naturelle. Chaque requête couvre exactement un `(source, ville, jour UTC)`, qui est la clé
primaire de la table brute. J'écris par `INSERT OR REPLACE` : rejouer remplace, et la contrainte rend le
doublon impossible. En aval, dbt reconstruit tout à partir du brut, donc le résultat est une fonction pure
de l'entrée. Je le vérifie trois fois : contrainte en base, test `unique_combination` à chaque run, et test
d'intégration qui ingère deux fois. C'est aussi ce qui rend les relances automatiques de Prefect sûres.
Piège évité : le changement d'heure. En heure locale, la nuit d'octobre a deux fois « 02:00 », d'où le
stockage en UTC.

## 3. Que se passe-t-il si l'API renvoie une erreur ou vous limite ?

Je distingue les erreurs transitoires (429, 5xx, timeout, coupure réseau), relancées avec un backoff
exponentiel plafonné et un jitter, en respectant `Retry-After`, des erreurs définitives (400 : ma requête
est fausse), que je ne relance pas. J'espace les appels de 0,2 s pour rester sous 600 appels par minute.
Si un appel échoue définitivement, l'ingestion continue les autres villes mais marque le run en échec.
Prefect relance alors la tâche deux fois, puis alerte.

## 4. Comment gérez-vous la qualité des données ? Qu'est-ce qui bloque, qu'est-ce qui alerte ?

Trois niveaux : validation structurelle à l'ingestion, tests génériques dbt (not_null, unique,
accepted_values, relationships, plages plausibles), puis cinq règles métier. Ma règle : **bloquant si la
donnée est fausse** (doublon, 999 °C, min > max), **avertissement si elle est incomplète mais juste** (heures
manquantes, retard). Un test bloquant arrête `dbt build`, qui saute les modèles en aval. La publication
n'a pas lieu, donc le dashboard garde la dernière version valide avec un bandeau d'erreur. Limite assumée :
je teste la plausibilité, pas la vérité terrain.
→ [ADR 0005](adr/0005-strategie-tests-qualite.md)

## 5. Pourquoi DuckDB et pas PostgreSQL ? Quelle est sa principale limite ?

Charge analytique, petit volume, un seul écrivain : un moteur colonnaire embarqué est l'outil adapté, sans
serveur à opérer. Il lit aussi le JSON nativement, ce qui va avec l'ELT. Sa limite : **un seul processus
peut écrire**, et pendant ce temps personne d'autre ne peut ouvrir le fichier. Je l'ai traitée de deux
façons : jamais deux runs en parallèle, et une copie publiée atomiquement pour le dashboard (blue/green).
→ [ADR 0001](adr/0001-duckdb-vs-postgres.md), [ADR 0006](adr/0006-publication-base-de-lecture.md)

## 6. Pourquoi Prefect plutôt qu'Airflow ou cron ?

Cron ne donne ni historique, ni relances, ni UI, ni backfill : il faudrait tout recoder. Airflow est le
standard, mais il est disproportionné en local (plusieurs services, ~4 Go de RAM) pour trois étapes. Prefect
m'apporte relances par tâche, planification cron avec fuseau horaire, UI avec journaux, et un backfill qui
n'est qu'un run paramétré. Mon code métier est en Python pur dans `pipeline.py`, testable sans Prefect :
changer d'orchestrateur ne toucherait que `flows.py`.
→ [ADR 0003](adr/0003-orchestrateur.md)

## 7. Comment rejouez-vous une période passée après un incident ?

`python -m orchestration run --start … --end …`, ou depuis l'UI Prefect. C'est le **même flow** que le run
quotidien, avec des paramètres : pas de code spécial à maintenir. L'ingestion choisit l'API forecast pour
les 85 derniers jours et l'archive au-delà. Grâce à l'idempotence, je peux rejouer une période qui chevauche
des données existantes sans risque. Un an de backfill = 3 650 appels, soit ~12 min, sous les quotas gratuits.

## 8. Comment ce système passerait-il à l'échelle (1 000 villes, 10 ans d'historique) ?

- Ingestion : parallélisation contrôlée (pool borné par la limite de débit) et abonnement API, ou instance
  Open-Meteo auto-hébergée.
- Brut : Parquet partitionné par jour sur stockage objet.
- Transformations : modèles dbt **incrémentaux** (`merge` sur la clé naturelle déjà en place).
- Entrepôt : BigQuery ou Snowflake pour les écritures et lecteurs concurrents.
- Orchestration : managée, avec workers sur Kubernetes.

Le découpage en couches et les contrats (clés, tests) restent identiques : c'est l'intérêt de les avoir
posés tôt.

## 9. Comment savez-vous que le pipeline fonctionne, sans regarder ?

Fraîcheur et santé sont visibles et alertées. En cas d'échec : journal `ERROR`, `alerts.log`, webhook push
(ntfy), statut écrit dans `pipeline_status.json`. Le dashboard affiche l'âge des données (J-1 attendu),
l'état du dernier run et le taux de tests réussis. Un test `assert_data_is_fresh` détecte aussi le cas
silencieux « le planificateur ne tourne plus ». En production, j'ajouterais des métriques (durée, lignes
ingérées) et un SLO de fraîcheur relié à l'astreinte.

## 10. Comment garantissez-vous la reproductibilité, de votre PC à la CI ?

- Dépendances directes dans `requirements/*.in`, **verrouillées** avec toutes les dépendances transitives
  dans `*.txt`, installées en `--no-deps --only-binary=:all:` : pas de résolution surprise, ni compilation
  ni téléchargement caché pendant le build. Ce garde-fou vient d'un vrai incident : dbt-core 1.12 dépendait d'un
  paquet sans binaire qui téléchargeait son code depuis GitHub à l'installation. J'ai épinglé dbt-core 1.11.
- Images Docker figées par version (`python:3.11.15-slim`, `prefecthq/prefect:3.9.8-python3.11`).
- `.gitattributes` force LF, sinon un fichier enregistré sous Windows casse les conteneurs Linux.
- Volumes Docker nommés plutôt que des dossiers montés, pour le même comportement sur Windows, macOS et Linux.
- Configuration et secrets dans `.env`, jamais dans le code.
- La CI rejoue lint, tests et `dbt build` sur un jeu d'exemple généré hors ligne, sans dépendre de l'API.

Amélioration possible : épingler les images par digest (`@sha256:…`), car un tag peut être republié.
