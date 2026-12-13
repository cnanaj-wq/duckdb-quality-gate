# Journal des changements

Format : [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/). Versions : [SemVer](https://semver.org/lang/fr/).

## [Non publié]

## [1.0.0] - 2026-12-13

### Ajouté
- Pipeline DuckDB bronze → silver → quality gate → gold PostgreSQL, piloté par Python et par un DAG Airflow 3.4.
- Quatre contrôles SQL : fichiers reçus (ventes et rapport de clôture), doublons (magasin, ticket, ligne), réconciliation du chiffre d'affaires dans les deux sens, tendance par pays (alerte non bloquante).
- Décision GO / NO GO / GO_WITH_ALERT, journal des exécutions et vue de fraîcheur `gold.v_data_freshness` dans PostgreSQL.
- Générateur déterministe de fichiers pour 450 magasins fictifs (CSV et Parquet) et quatre scénarios d'incident.
- Expérimentation complète, benchmark en volume (×1 à ×25) et comparaison DuckDB / PostgreSQL, avec résultats bruts dans `results/`.
- Sept tests `pytest` des contrôles bloquants et de l'idempotence des rejeux.
- Quatre schémas draw.io modifiables, exports PNG et SVG.
- Article en anglais et en français.
