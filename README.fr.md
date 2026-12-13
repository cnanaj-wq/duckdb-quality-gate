<p align="right"><b>FR</b> | <a href="README.md">EN</a></p>

<img src="docs/images/category.svg" alt="DATA QUALITY &amp; GOVERNANCE" height="20" />

# DuckDB Quality Gate

### Fiabiliser les données financières de la source au tableau de bord.

Le succès technique d'un pipeline ne garantit pas la fiabilité des indicateurs métiers.

DuckDB Quality Gate automatise le contrôle des données financières de 450 magasins et conditionne leur publication dans la couche décisionnelle aux résultats des contrôles qualité.

<table>
  <tr>
    <td width="25%"><h3>450</h3>magasins simulés</td>
    <td width="25%"><h3>18 · 14</h3>pays · devises</td>
    <td width="25%"><h3>9,6 M</h3>lignes testées</td>
    <td width="25%"><h3>+2,8 s</h3>de temps supplémentaire</td>
  </tr>
</table>

<p>
  <a href="https://github.com/cnanaj-wq/duckdb-quality-gate/actions/workflows/controle.yml"><img src="https://github.com/cnanaj-wq/duckdb-quality-gate/actions/workflows/controle.yml/badge.svg" alt="Contrôle automatique" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-1f6feb" alt="Licence MIT" /></a>
  <img src="https://img.shields.io/badge/DuckDB-2.0.1-FFF000?logo=duckdb&logoColor=black" alt="DuckDB 2.0.1" />
  <img src="https://img.shields.io/badge/donn%C3%A9es-synth%C3%A9tiques-1f6feb" alt="Données synthétiques" />
</p>

<p>
  <a href="article/article_fr.md"><b>Article (FR)</b></a>
  &nbsp;·&nbsp; <a href="article/article_en.md"><b>Article (EN)</b></a>
  &nbsp;·&nbsp; <a href="#chiffres-clés-et-résultats">Résultats</a>
  &nbsp;·&nbsp; <a href="#architecture-fonctionnelle-et-technique">Architecture</a>
  &nbsp;·&nbsp; <a href="#démarrage-rapide">Démarrage</a>
  &nbsp;·&nbsp; <a href="CHANGELOG.md">Nouveautés</a>
</p>

<p>
  <img src="docs/images/02_target_architecture.png" alt="Architecture cible : les fichiers des magasins contrôlés par une quality gate DuckDB avant PostgreSQL et la couche décisionnelle" width="100%" />
</p>


## Contexte métier : pourquoi ce projet

Un réseau fictif de **450 magasins**, répartis dans **18 pays** et utilisant **14 devises**, transmet chaque jour ses fichiers de ventes et ses rapports de clôture. Le siège consolide ces données pour le reporting financier de la direction.

Plusieurs incidents peuvent fausser ce reporting :

- un fichier de ventes manquant ;
- un même fichier livré deux fois ;
- un écart entre les ventes détaillées et le rapport de clôture du magasin ;
- des indicateurs financiers incomplets ou incorrects ;
- une baisse réelle d'activité confondue avec une anomalie technique, ou l'inverse.

**Un pipeline entièrement au vert peut néanmoins produire des indicateurs erronés.** Dans cette expérimentation, le fichier manquant d'un seul magasin a fait varier le chiffre d'affaires de la France de −3,2 %, un fichier envoyé deux fois celui des États-Unis de +3,7 %, et aucun traitement n'a échoué.

> Laboratoire personnel et étude de cas reproductible, sur des données synthétiques. Ce projet n'est pas une solution déployée en production chez un client.

## Solution proposée

DuckDB Quality Gate est un dispositif automatisé de validation des données **avant publication**. Chaque jour, après le chargement des fichiers, quatre contrôles SQL s'exécutent dans DuckDB :

| Contrôle | Ce qui est vérifié | Bloquant | SQL |
|---|---|---|---|
| Complétude | Fichier de ventes **et** rapport de clôture reçus pour chaque magasin actif (un magasin sans vente passe) | oui | [01_missing_files.sql](sql/gate/01_missing_files.sql) |
| Unicité | Aucun doublon sur (magasin, ticket, ligne) | oui | [02_duplicates.sql](sql/gate/02_duplicates.sql) |
| Réconciliation financière multidevise | Chiffre d'affaires réconcilié dans les deux sens, dans la devise de chaque magasin | oui | [03_revenue_reconciliation.sql](sql/gate/03_revenue_reconciliation.sql) |
| Tendance des ventes | Écart par rapport aux 4 dernières semaines | non (alerte) | [04_sales_trend.sql](sql/gate/04_sales_trend.sql) |

Trois décisions sont possibles :

| Décision | Effet |
|---|---|
| **GO** | Publication des données validées dans PostgreSQL (`gold`). |
| **NO GO** | Blocage de la publication ; la couche décisionnelle conserve les dernières données validées. |
| **GO WITH ALERT** | Publication accompagnée d'une alerte métier (par exemple une baisse réelle des ventes). |

Le moteur de contrôle qualité est **indépendant de l'outil de restitution** : il décide avant la couche décisionnelle, quel que soit l'outil de Data Visualization qui la lit. Power BI est l'outil cible ; son intégration n'a pas encore été testée.

Chaque exécution est **journalisée** (décision, durée de chaque contrôle, échantillon des anomalies). La vue `gold.v_data_freshness` indique la **fraîcheur** des données publiées. Après correction de la source, la journée est **rejouée** sans créer de doublon.

## Chiffres clés et résultats

<table>
  <tr>
    <td align="center" width="25%"><h3>450</h3>magasins</td>
    <td align="center" width="25%"><h3>18</h3>pays</td>
    <td align="center" width="25%"><h3>14</h3>devises</td>
    <td align="center" width="25%"><h3>9,6 millions</h3>de lignes testées</td>
  </tr>
  <tr>
    <td align="center"><h3>4</h3>contrôles qualité automatisés</td>
    <td align="center"><h3>7</h3>tests automatisés</td>
    <td align="center"><h3>+2,8 s</h3>de temps d'exécution</td>
    <td align="center"><h3>+10,2 %</h3>sur le volume maximal testé</td>
  </tr>
</table>

**Environ trois secondes supplémentaires pour empêcher la publication des anomalies bloquantes testées.**

Sur le volume maximal testé (9 560 242 lignes), le pipeline complet passe de 27,6 s sans contrôle à 30,4 s avec contrôle (médiane de 3 exécutions, ordinateur portable). Les contrôles seuls prennent 3,3 s ; l'écart net de 2,8 s tient compte de la variation des autres étapes d'une exécution à l'autre.

<p align="center">
  <img src="docs/images/01_volume.png" alt="Durée du pipeline avec et sans quality gate, selon le volume de lignes" width="85%" />
</p>

| Lignes par jour | Sans contrôle | Avec contrôle | Contrôles seuls |
|---|---|---|---|
| 381 791 | 2,8 s | 3,1 s | 0,29 s (9 %) |
| 1 911 293 | 6,1 s | 8,0 s | 0,58 s (7 %) |
| 3 821 891 | 11,5 s | 12,7 s | 1,37 s (11 %) |
| 9 560 242 | 27,6 s | 30,4 s | 3,28 s (11 %) |

Résultats bruts : [results/benchmark.json](results/benchmark.json) · données des graphiques : [results/charts/](results/charts/).

## Valeur ajoutée métier et IT

| Valeur métier | Valeur IT |
|---|---|
| Fiabilité des indicateurs financiers | Automatisation des contrôles SQL |
| Réduction du risque décisionnel | Architecture Medallion Bronze / Silver / Gold |
| Continuité du reporting : les dernières données validées restent en ligne | Orchestration Apache Airflow |
| Visibilité sur la fraîcheur des données | Journalisation et observabilité |
| Identification des anomalies avant publication | Reprise sur incident et rejeu idempotent |
| | Tests automatisés et reproductibilité |

## Architecture fonctionnelle et technique

**Architecture initiale** : les fichiers des magasins sont chargés puis publiés sans contrôle. Un orchestrateur au vert ne dit rien de la justesse des chiffres.

<p align="center">
  <img src="docs/images/01_existing_architecture.png" alt="Architecture initiale : fichiers chargés et publiés sans contrôle" width="100%" />
</p>

**Architecture cible** (schéma sous le bandeau) : CSV / Parquet → DuckDB Bronze / Silver → Quality Gate → PostgreSQL Gold → couche décisionnelle (Power BI, outil cible), l'ensemble orchestré par Apache Airflow.

```mermaid
flowchart LR
  F["450 fichiers magasins<br/>CSV + Parquet<br/>+ rapports de clôture"] --> B["Bronze<br/>DuckDB"]
  B --> S["Silver<br/>DuckDB"]
  S --> G{"Quality gate<br/>4 contrôles"}
  G -- GO --> P["Gold<br/>PostgreSQL"]
  G -- NO GO --> J["Bloqué<br/>journal, rejeu après correction"]
  P --> D["Couche décisionnelle<br/>Power BI (outil cible)"]
```

Airflow décide quand ; DuckDB décide si la donnée est juste ; PostgreSQL, couche de restitution décisionnelle, contient ce que les outils BI ont le droit de lire (`gold`), le journal des exécutions et la vue de fraîcheur `gold.v_data_freshness`.

**Workflow GO / NO GO** :

<p align="center">
  <img src="docs/images/03_quality_gate_workflow.png" alt="Workflow de la quality gate : 4 contrôles puis décision GO, NO GO ou GO avec alerte" width="100%" />
</p>

Les quatre schémas sont des fichiers draw.io modifiables : voir [Schémas draw.io](#schémas-drawio).

## Scénarios d'incidents et mécanismes de décision

Quatre journées ont été rejouées avec et sans quality gate, plus un rejeu après correction :

| Scénario | Sans contrôle | Avec contrôle |
|---|---|---|
| Journée propre, un magasin ouvert sans vente | publié | **GO** (le magasin est publié à 0) |
| Les fichiers d'un magasin manquent | publié, France −3,2 % | **NO GO**, dernières données validées conservées |
| Un fichier est envoyé deux fois | publié, États-Unis +3,7 % | **NO GO** (888 lignes en double) |
| Baisse réelle des ventes (France −30 %) | publié, sans alerte | **GO WITH ALERT** (alerte métier) |
| Rejeu après correction, deux fois | — | **GO**, données `gold` identiques après le second rejeu |

Résultats bruts : [results/experiment.json](results/experiment.json).

**Gestion des incidents et reprise** : un NO GO laisse en ligne les dernières données validées ; une fois la source corrigée, la journée est rejouée et republiée sans doublon.

<p align="center">
  <img src="docs/images/04_incident_recovery.png" alt="Gestion des incidents : blocage, correction de la source, rejeu et republication" width="100%" />
</p>

**Capture réelle du DAG Airflow** : un NO GO le 4 décembre (magasin S053 manquant), puis le rejeu en GO après renvoi des fichiers.

<p align="center">
  <img src="docs/images/05_airflow_dag_runs.png" alt="Capture de l'interface Airflow : exécutions du DAG store_sales_quality_gate" width="100%" />
</p>

## Environnement technologique

| Composant | Version testée | Rôle |
|---|---|---|
| DuckDB | 2.0.1 | Couches bronze et silver, quality gate |
| Python | 3.12.10 (3.11 ou plus) | Pipeline, générateur de données, mesures |
| SQL | — | Contrôles, transformations, vues de fraîcheur |
| Apache Airflow | 3.4.0 (Docker) | Orchestration, branche GO / NO GO, rejeu |
| PostgreSQL | 17.11 (Docker) | Couche gold, journal des exécutions, restitution décisionnelle |
| Apache Parquet / CSV | — | Fichiers transmis par les magasins |
| Docker Desktop | — | PostgreSQL et Airflow en local |
| pytest, ruff, GitHub Actions | — | Tests et contrôle automatique à chaque push |
| draw.io | — | Schémas d'architecture modifiables |

## Démarrage rapide

Prérequis : Python 3.11 ou plus. Aucune base de données n'est nécessaire pour cette première étape.

```powershell
git clone https://github.com/cnanaj-wq/duckdb-quality-gate.git
cd duckdb-quality-gate
python -m pip install -r requirements.txt
python -m pytest -q
```

Résultat attendu : `7 passed`. Les tests génèrent une petite journée de fichiers, puis vérifient qu'une journée propre passe, qu'un magasin sans vente passe, et qu'un magasin manquant, un rapport de clôture absent et un fichier envoyé deux fois sont bloqués.

## Reproduction des expérimentations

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

### DuckDB face à PostgreSQL, dans ces conditions

Les trois contrôles bloquants ont été exécutés sur les deux moteurs, sur les mêmes données silver chargées dans PostgreSQL 17 avec `COPY`. PostgreSQL a gardé ses réglages par défaut, sans optimisation : le résultat vaut pour ces contrôles, ces données et cette machine, pas comme classement général.

<p align="center">
  <img src="docs/images/02_duckdb_vs_pg.png" alt="Durée des 3 contrôles bloquants : DuckDB, PostgreSQL par défaut et PostgreSQL indexé" width="85%" />
</p>

Résultats bruts : [results/compare_postgres.json](results/compare_postgres.json).

### Conditions de mesure

| Chiffre | Ce qui est chronométré | Exécutions |
|---|---|---|
| Coût de la gate | Le pipeline complet dans un nouveau processus Python : bronze, silver, 4 contrôles (le contrôle de tendance lit l'historique dans PostgreSQL), gold | Médiane de 3 ; avec et sans gate en alternance |
| DuckDB face à PostgreSQL | Les 3 contrôles bloquants seuls, sur des données déjà chargées, dans une connexion ouverte | Médiane de 3 par moteur |
| Scénarios, journal, Airflow | Une exécution par jour, pour tester les décisions, pas la vitesse | 1 |

Machine : Intel Core i7-13700H (20 cœurs logiques), 64 Go de RAM, Windows 11. DuckDB et PostgreSQL avec leurs réglages par défaut ; PostgreSQL et Airflow dans Docker (WSL 2).

## Plan du dépôt et documentation

### Choisis ta prochaine étape

| Tu veux… | Va ici |
|---|---|
| Comprendre le cas et les résultats | [L'article](article/article_fr.md) ([anglais](article/article_en.md)) |
| Reproduire toute l'expérimentation | [Reproduction des expérimentations](#reproduction-des-expérimentations) |
| Lire les contrôles | [sql/gate/](sql/gate/) |
| Le lancer avec Airflow | [Avec Airflow](#avec-airflow) |
| Modifier les schémas | [architecture/](architecture/) |
| Vérifier un chiffre | [results/](results/) |

### Plan du dépôt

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

| Élément | Nombre | Où |
|---|---|---|
| Contrôles qualité (3 bloquants, 1 alerte) | 4 | [sql/gate/](sql/gate/) |
| Fichiers SQL (bronze, silver, gate, gold, schémas) | 12 | [sql/](sql/) |
| Magasins fictifs, dans 18 pays et 14 devises | 450 | [data/reference/stores.csv](data/reference/stores.csv) |
| Scénarios d'incident testés | 4 | [scripts/run_experiment.py](scripts/run_experiment.py) |
| Tests automatisés | 7 | [tests/](tests/) |
| Schémas draw.io (source, PNG, SVG) | 4 | [architecture/](architecture/), [docs/images/](docs/images/) |
| DAG Airflow | 1 | [dags/](dags/) |

### Schémas draw.io

Modifiables dans [app.diagrams.net](https://app.diagrams.net) : ouvrir un fichier `architecture/*.drawio`.

| Schéma | Source modifiable | Export |
|---|---|---|
| Architecture initiale | [01_existing_architecture.drawio](architecture/01_existing_architecture.drawio) | [PNG](docs/images/01_existing_architecture.png) · [SVG](docs/images/01_existing_architecture.svg) |
| Architecture cible | [02_target_architecture.drawio](architecture/02_target_architecture.drawio) | [PNG](docs/images/02_target_architecture.png) · [SVG](docs/images/02_target_architecture.svg) |
| Workflow GO / NO GO | [03_quality_gate_workflow.drawio](architecture/03_quality_gate_workflow.drawio) | [PNG](docs/images/03_quality_gate_workflow.png) · [SVG](docs/images/03_quality_gate_workflow.svg) |
| Incidents et reprise | [04_incident_recovery.drawio](architecture/04_incident_recovery.drawio) | [PNG](docs/images/04_incident_recovery.png) · [SVG](docs/images/04_incident_recovery.svg) |

Ils sont générés par `architecture/build_diagrams.py` et exportés dans `docs/images/` par `architecture/export_diagrams.py` (draw.io Desktop). Logos : [Simple Icons](https://simpleicons.org) (CC0) pour DuckDB, PostgreSQL, Apache Airflow, et Apache Parquet ; l'icône Power BI est fournie avec draw.io. Les marques appartiennent à leurs propriétaires.

## Limites de l'expérimentation

- Laboratoire personnel : les magasins, les ventes et les incidents sont fictifs (générateur déterministe) ; les mesures sont réelles et dépendent de la machine.
- Power BI est l'outil de restitution cible : sa connexion au schéma `gold` n'a pas été testée et ne fait pas partie des mesures réalisées.
- Un seul processus en écriture sur le fichier DuckDB : le DAG tourne avec `max_active_runs=1`.
- Snowflake n'a pas été mesuré ; PostgreSQL a été comparé avec ses réglages par défaut, sans optimisation.
- Les anomalies bloquées sont celles des scénarios testés ; d'autres anomalies demanderaient d'autres contrôles.
- Réglages de laboratoire uniquement : mots de passe dans un `.env` local, ports liés à `127.0.0.1`.

## Nouveautés, sécurité et licence

- **2026-12-13 · v1.0.0** : première version — pipeline, 4 contrôles, DAG Airflow, tests, schémas, résultats mesurés, article EN + FR.

Historique complet : [CHANGELOG.md](CHANGELOG.md) · [Contribuer](CONTRIBUTING.md) · [Signaler un problème de sécurité](SECURITY.md) · Code sous licence [MIT](LICENSE).

## Auteur

**Cédric NANA**<br/>
Senior BI & Data Consultant | Applied AI Engineering<br/>
Data & AI Solutions Engineering<br/>
*Du besoin métier à la solution technique.*

[GitHub](https://github.com/cnanaj-wq) · [Data Notes](https://cnanaj-wq.github.io/data-notes/)
