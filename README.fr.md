<p align="center">
  <img src="docs/images/02_target_architecture.png" alt="Architecture cible : les fichiers des magasins contrôlés par une quality gate DuckDB avant PostgreSQL, Qlik Sense et Power BI" width="100%" />
</p>

<h1 align="center">DuckDB Quality Gate</h1>

<p align="center">
  <b>Arrêter les KPI faux avant qu'ils n'atteignent Qlik Sense et Power BI.</b><br/>
  Une quality gate DuckDB contrôle chaque jour les fichiers de 450 magasins et décide Go / No Go avant toute publication dans PostgreSQL, pour environ 10 % du temps d'exécution.
</p>

<p align="center">
  <a href="README.md"><img src="https://img.shields.io/badge/English-read_in_English-555555?style=for-the-badge" alt="Read in English" /></a>
  &nbsp;
  <a href="README.fr.md"><img src="https://img.shields.io/badge/Fran%C3%A7ais-s%C3%A9lectionn%C3%A9-1f6feb?style=for-the-badge" alt="Français (sélectionné)" /></a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-1f6feb" alt="Licence MIT" /></a>
  <img src="https://img.shields.io/badge/DuckDB-2.0.1-FFF000?logo=duckdb&logoColor=black" alt="DuckDB 2.0.1" />
  <img src="https://img.shields.io/badge/donn%C3%A9es-synth%C3%A9tiques-1f6feb" alt="Données synthétiques" />
</p>

<p align="center">
  <a href="article/article_fr.md"><b>Lire l'article</b></a>
  &nbsp;·&nbsp; <a href="#démarrage-rapide">Démarrage</a>
  &nbsp;·&nbsp; <a href="#architecture">Architecture</a>
  &nbsp;·&nbsp; <a href="results/">Résultats bruts</a>
  &nbsp;·&nbsp; <a href="CHANGELOG.md">Nouveautés</a>
</p>

## Démarrage rapide

Prérequis : Python 3.11 ou plus. Aucune base de données n'est nécessaire pour cette première étape.

```powershell
git clone https://github.com/cnanaj-wq/duckdb-quality-gate.git
cd duckdb-quality-gate
python -m pip install -r requirements.txt
python -m pytest -q
```

Résultat attendu : `7 passed`. Les tests génèrent une petite journée de fichiers, puis vérifient qu'une journée propre passe, qu'un magasin sans vente passe, et qu'un magasin manquant, un rapport de clôture absent et un fichier envoyé deux fois sont bloqués.

## Choisis ta prochaine étape

| Tu veux… | Va ici |
|---|---|
| Comprendre le cas et les résultats | [L'article](article/article_fr.md) ([anglais](article/article_en.md)) |
| Reproduire toute l'expérimentation | [Tout reproduire](#tout-reproduire) |
| Lire les contrôles | [sql/gate/](sql/gate/) |
| Le lancer avec Airflow | [Avec Airflow](#avec-airflow) |
| Modifier les schémas | [architecture/](architecture/) |
| Vérifier un chiffre | [results/](results/) |

## Pourquoi ce projet

Un orchestrateur peut être entièrement vert pendant qu'un tableau de bord affiche des chiffres faux : le fichier manquant d'un seul magasin a fait varier le chiffre d'affaires de la France de −3,2 %, un fichier envoyé deux fois celui des États-Unis de +3,7 %, et rien n'a planté. Ce projet place une quality gate entre les fichiers et les tableaux de bord, et mesure ce qu'elle coûte.

## Ce qu'il y a dedans

| Élément | Nombre | Où |
|---|---|---|
| Contrôles qualité (3 bloquants, 1 alerte) | 4 | [sql/gate/](sql/gate/) |
| Fichiers SQL (bronze, silver, gate, gold, schémas) | 12 | [sql/](sql/) |
| Magasins fictifs, dans 18 pays et 14 devises | 450 | [data/reference/stores.csv](data/reference/stores.csv) |
| Scénarios d'incident testés | 4 | [scripts/run_experiment.py](scripts/run_experiment.py) |
| Tests automatiques | 7 | [tests/](tests/) |
| Schémas draw.io (source, PNG, SVG) | 4 | [architecture/](architecture/), [docs/images/](docs/images/) |
| DAG Airflow | 1 | [dags/](dags/) |

## Architecture

```mermaid
flowchart LR
  F["450 fichiers magasins<br/>CSV + Parquet<br/>+ rapports de clôture"] --> B["Bronze<br/>DuckDB"]
  B --> S["Silver<br/>DuckDB"]
  S --> G{"Quality gate<br/>4 contrôles"}
  G -- GO --> P["Gold<br/>PostgreSQL"]
  G -- NO GO --> J["Bloqué<br/>journal, rejeu après correction"]
  P --> D["Qlik Sense<br/>Power BI"]
```

| Contrôle | Bloquant | SQL |
|---|---|---|
| Fichiers reçus : fichier de ventes **et** rapport de clôture pour chaque magasin actif (un magasin sans vente passe) | oui | [01_missing_files.sql](sql/gate/01_missing_files.sql) |
| Doublons sur (magasin, ticket, ligne) | oui | [02_duplicates.sql](sql/gate/02_duplicates.sql) |
| Réconciliation du chiffre d'affaires dans les deux sens, dans la devise de chaque magasin | oui | [03_revenue_reconciliation.sql](sql/gate/03_revenue_reconciliation.sql) |
| Tendance des ventes par rapport aux 4 dernières semaines | non (alerte) | [04_sales_trend.sql](sql/gate/04_sales_trend.sql) |

Airflow décide quand ; DuckDB décide si la donnée est juste ; PostgreSQL contient ce que les tableaux de bord ont le droit de lire (`gold`), le journal des exécutions et la vue de fraîcheur `gold.v_data_freshness`.

## Résultats

| Scénario | Sans gate | Avec gate |
|---|---|---|
| Journée propre, un magasin ouvert sans vente | publié | **GO** (le magasin est publié à 0) |
| Les fichiers d'un magasin manquent | publié, France −3,2 % | **NO GO**, dernière version certifiée conservée |
| Un fichier est envoyé deux fois | publié, États-Unis +3,7 % | **NO GO** (888 lignes en double) |
| Baisse réelle des ventes (France −30 %) | publié, sans alerte | **GO + alerte métier** |
| Rejeu après correction, deux fois | — | **GO**, gold identique après le second rejeu |

Coût de la gate : 0,29 s pour 381 791 lignes, 3,3 s pour 9,6 millions de lignes, soit 7 à 11 % de l'exécution (médiane de 3 exécutions, ordinateur portable). Résultats bruts : [results/](results/), données des graphiques : [results/charts/](results/charts/). Pour les refaire, voir ci-dessous.

## Tout reproduire

Prérequis : Python 3.11 ou plus, Docker Desktop. Environ 1 Go de disque pour les fichiers générés (3 Go de plus pour le benchmark).

```powershell
python -m pip install -r requirements.txt
python scripts/make_env.py                      # .env avec un mot de passe local aléatoire
docker compose up -d postgres

# 1. Générer 28 jours de fichiers, puis lancer l'expérimentation (deux pipelines, 4 scénarios, rejeu)
python scripts/generate_store_files.py --start 2026-11-02 --days 28
python scripts/run_experiment.py                # -> results/experiment.json

# 2. Benchmark en volume et comparaison DuckDB / PostgreSQL
python scripts/run_benchmark.py                 # -> results/benchmark.json
python scripts/compare_postgres.py              # -> results/compare_postgres.json
python scripts/make_charts.py                   # -> docs/images/*.png + results/charts/*.csv
```

Lancer une journée à la main :

```powershell
python scripts/run_pipeline.py --init
python scripts/run_pipeline.py --date 2026-11-30            # avec la gate
python scripts/run_pipeline.py --date 2026-11-30 --no-gate  # sans
```

### Avec Airflow

```powershell
docker compose up -d airflow                    # interface sur http://127.0.0.1:8095
docker compose exec airflow airflow dags unpause store_sales_quality_gate
docker compose exec airflow airflow dags trigger store_sales_quality_gate --logical-date 2026-12-04T00:00:00+00:00
# une fois la source corrigée : rejouer la journée
docker compose exec airflow airflow tasks clear store_sales_quality_gate -s 2026-12-04 -e 2026-12-04 -y
```

`airflow standalone` affiche le mot de passe administrateur dans les journaux du conteneur (`docker compose logs airflow`).

## Plan du dépôt

```text
architecture/         4 sources draw.io (.drawio) + scripts de génération et d'export + logos
docs/images/          schémas exportés (PNG 2x, SVG), graphiques, capture Airflow, tableaux pour Medium
dags/                 DAG Airflow : bronze → silver → gate → branche GO / NO GO → journal
pipeline/             quality_gate.py : les couches, les contrôles, la décision, le journal
sql/                  bronze, silver, gate (4 contrôles), gold, schéma PostgreSQL et vues de fraîcheur
scripts/              générateur de données, CLI du pipeline, expérimentation, benchmark, comparaison, graphiques
tests/                tests pytest des contrôles bloquants et de l'idempotence des rejeux
data/reference/       450 magasins et 10 produits (issus du projet lab-sales-analysis)
results/              résultats mesurés bruts (JSON), données des graphiques (CSV) et journaux
article/              l'article, en anglais et en français
```

## Schémas

Modifiables dans [app.diagrams.net](https://app.diagrams.net) : ouvrir un fichier `architecture/*.drawio`. Ils sont générés par `architecture/build_diagrams.py` et exportés dans `docs/images/` par `architecture/export_diagrams.py` (draw.io Desktop). Logos : [Simple Icons](https://simpleicons.org) (CC0) pour DuckDB, PostgreSQL, Apache Airflow, Apache Parquet et Qlik ; l'icône Power BI est fournie avec draw.io. Les marques appartiennent à leurs propriétaires.

## Limites

- Un seul processus en écriture sur le fichier DuckDB : le DAG tourne avec `max_active_runs=1`.
- Les magasins, les ventes et les incidents sont fictifs (générateur déterministe) ; les mesures sont réelles et dépendent de la machine.
- Qlik Sense et Power BI lisent le schéma `gold` ; leur connexion ne faisait pas partie des mesures.
- Snowflake n'a pas été mesuré ; PostgreSQL a été comparé avec ses réglages par défaut, sans optimisation.
- Réglages de laboratoire uniquement : mots de passe dans un `.env` local, ports liés à `127.0.0.1`.

## Nouveautés

- **2026-12-13 · v1.0.0** : première version — pipeline, 4 contrôles, DAG Airflow, tests, schémas, résultats mesurés, article EN + FR.

Historique complet : [CHANGELOG.md](CHANGELOG.md).

## Contribuer, sécurité, licence

[Contribuer](CONTRIBUTING.md) · [Signaler un problème de sécurité](SECURITY.md) · Code sous licence [MIT](LICENSE).

## Auteur

**Cédric NANA** · Senior BI & Data Consultant | Applied AI Engineering · [GitHub](https://github.com/cnanaj-wq)

Laboratoire personnel, données synthétiques, mesures prises sur un ordinateur portable.
