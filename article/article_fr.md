<!-- BROUILLON — non publié. À valider avant Medium.
Images : ../docs/images/*.png (libellés en anglais ; à importer dans Medium ; sources draw.io dans ../architecture/).
Tags Medium : DuckDB, Data Engineering, Data Quality, Apache Airflow, Business Intelligence -->

DATA ENGINEERING APPLIQUÉ — ÉTUDE DE CAS N° 01

# DuckDB au-delà de la performance : construire une Quality Gate de données

### Une étude de cas retail de bout en bout avec DuckDB, Airflow et PostgreSQL.

**Cédric NANA** · Senior BI & Data Consultant | Applied AI Engineering · 8 à 10 min de lecture

*Comment empêcher des KPI métier erronés d'atteindre vos tableaux de bord.*

---

## 1. Pipeline vert, chiffres faux

Lundi, 8 heures. Toutes les tâches de l'orchestrateur sont vertes. Le tableau de bord est rafraîchi. Le comité de direction lit le chiffre d'affaires du week-end.

Mais un magasin de Lyon n'a jamais envoyé son fichier.

Rien n'a planté. Le chiffre affiché est simplement trop bas, et personne ne le sait. **Un pipeline peut réussir techniquement et publier quand même des chiffres faux.**

Ma réponse : une **quality gate**, une étape qui vérifie les données avant publication et qui peut dire « No Go ». Je l'ai construite avec DuckDB, testée sur un cas réaliste, et j'ai tout mesuré.

---

## 2. Le cas métier : 450 magasins, deux fichiers chacun par jour

J'ai réutilisé la liste des magasins et le catalogue produits de mon projet `lab-sales-analysis` : un réseau fictif de **450 magasins de sport dans 18 pays, qui vendent en 14 devises**.

Chaque jour, chaque magasin **actif**, c'est-à-dire déclaré actif dans le référentiel des magasins, envoie deux fichiers :

- un **fichier de ventes**, une ligne par ligne de ticket : 300 magasins envoient du CSV, 150 plus récents du Parquet ;
- un **rapport de clôture** : son nombre de lignes et son montant total, dans sa propre devise.

Un magasin qui n'a rien vendu, ou qui est resté fermé ce jour-là, envoie quand même les deux : un fichier de ventes vide et un rapport à zéro. Seul un magasin qui quitte le réseau est marqué inactif et n'est plus attendu. Une journée normale compte de 380 000 à 610 000 lignes.

Le métier a besoin de quatre réponses : le chiffre d'affaires est-il **fiable**, la journée **complète**, quelque chose est-il **compté deux fois**, une baisse est-elle **réelle ou technique** ?

---

## 3. Pourquoi DuckDB ? Mon choix d'architecture

- **Il tourne dans le processus** : pas de serveur, un paquet Python qui s'exécute dans le worker Airflow ([Why DuckDB](https://duckdb.org/why_duckdb)).
- **Il lit les fichiers là où ils sont** : une seule requête lit ensemble les fichiers CSV et Parquet et garde le fichier source de chaque ligne ([fichiers multiples](https://duckdb.org/docs/2.0/data/multiple_files/overview.html), [Parquet](https://duckdb.org/docs/2.0/data/parquet/overview.html)).
- **Du SQL simple, piloté par Python**, versionné avec le code et couvert par des tests.
- **Il dialogue avec PostgreSQL** : il lit l'historique et publie en une seule transaction ([extension postgres](https://duckdb.org/docs/2.0/core_extensions/postgres/overview.html)).

### Où les contrôles doivent-ils s'exécuter ?

PostgreSQL et Snowflake sont d'excellents outils. La question n'est pas de savoir lequel est le meilleur, mais où les contrôles ont leur place.

| | DuckDB (la gate) | PostgreSQL | Snowflake |
|---|---|---|---|
| Le contrôle s'exécute | Dans le worker, sur les fichiers | Dans la base, après chargement | Dans un warehouse, après staging |
| Lecture du Parquet | Directe | Non (`COPY` lit texte, CSV, binaire) | Depuis un stage |
| Infrastructure en plus | Aucune | Déjà là pour la BI | Un warehouse démarré |
| Modèle de coût | Open source (MIT), CPU local | Serveur déjà payé | Crédits à la seconde, 60 s minimum par reprise |

Sources : [PostgreSQL COPY](https://www.postgresql.org/docs/17/sql-copy.html), [coût de calcul Snowflake](https://docs.snowflake.com/en/user-guide/cost-understanding-compute), [chargement Snowflake](https://docs.snowflake.com/en/user-guide/data-load-overview), [FAQ DuckDB](https://duckdb.org/faq).

**PostgreSQL est la couche de restitution BI dans cette architecture** : la couche décisionnelle le lit (Power BI est l'outil cible ; cette connexion ne faisait pas partie des tests) ; je ne lui demande simplement pas de parcourir des millions de lignes non validées. **Snowflake** convient quand les données y sont déjà ; je ne l'ai pas mesuré, donc je ne donne aucun chiffre le concernant.

**Les limites que j'accepte.** Un fichier DuckDB n'accepte qu'un seul processus en écriture à la fois. Plusieurs processus ne peuvent le lire ensemble que s'ils l'ouvrent tous en lecture seule, et un processus qui le tient en écriture empêche les autres de l'ouvrir ; à l'intérieur de ce processus, plusieurs threads peuvent écrire ([concurrence](https://duckdb.org/docs/2.0/connect/concurrency.html)). Mon DAG traite donc une journée métier à la fois (`max_active_runs=1`). DuckDB n'est pas utilisé comme couche de restitution des tableaux de bord dans cette architecture, et sa mémoire est celle du worker.

---

## 4. L'architecture, de bout en bout

**Avant** : les fichiers vont directement aux tableaux de bord. Airflow est vert, les KPI peuvent être faux.

![Architecture existante](../docs/images/01_existing_architecture.png)

**Après** : DuckDB se place entre les fichiers et PostgreSQL. Rien n'atteint la couche gold sans décision.

![Architecture cible](../docs/images/02_target_architecture.png)

- **Airflow** décide *quand* et *dans quel ordre*.
- **DuckDB** décide *si la donnée est juste* : bronze (lignes brutes et liste des fichiers reçus), silver (typée, validée), puis les contrôles.
- **PostgreSQL** contient *ce que la couche décisionnelle a le droit de lire* (gold), le journal des exécutions et la fraîcheur des données.
- **La couche décisionnelle** ne lit que gold. Power BI est l'outil de Data Visualization cible ; la quality gate n'en dépend pas et se placerait au même endroit devant n'importe quel outil BI.

---

## 5. Mise en œuvre : trois contrôles bloquants

Chaque contrôle renvoie **les problèmes**. Aucune ligne signifie PASS.

**1. Fichiers reçus.** Chaque magasin actif doit envoyer son fichier de ventes *et* son rapport de clôture, qu'il ait ouvert ou non ce jour-là. Je contrôle les fichiers, pas les lignes de vente : un magasin sans vente n'est pas un magasin manquant.

```sql
WITH received AS (
  SELECT store_id,
         bool_or(kind = 'sales')          AS has_sales_file,
         bool_or(kind = 'closing_report') AS has_closing_report
  FROM bronze.landed_files            -- listed with glob() on the landing folder
  WHERE business_date = $business_date
  GROUP BY store_id)
SELECT s.store_id, s.city, r.has_sales_file, r.has_closing_report
FROM ref.stores s LEFT JOIN received r USING (store_id)
WHERE s.is_active
  AND NOT (coalesce(r.has_sales_file, false)
           AND coalesce(r.has_closing_report, false));
```

Le 1er décembre, il a renvoyé une ligne : le magasin S053, à Lyon, sans aucun de ses deux fichiers. Le 30 novembre, le magasin S121 n'a rien vendu et a passé le contrôle.

**2. Doublons.** Un numéro de ticket n'est garanti unique *qu'à l'intérieur* d'un magasin : la clé est donc magasin + ticket + ligne.

```sql
SELECT store_id, transaction_id, line_no, count(*) AS copies
FROM silver.sales_lines
WHERE business_date = $business_date
GROUP BY store_id, transaction_id, line_no
HAVING count(*) > 1;
```

Le 2 décembre, il a trouvé 888 lignes présentes à la fois dans `S414.parquet` et dans `S414_resend.parquet`.

**3. Réconciliation dans les deux sens.** Ce qui a été chargé doit correspondre à ce que chaque magasin a déclaré, et chaque magasin chargé doit avoir un rapport.

```sql
WITH loaded AS (
  SELECT store_id, currency, count(*) AS n, sum(line_amount) AS revenue
  FROM silver.sales_lines WHERE business_date = $business_date
  GROUP BY ALL),
declared AS (
  SELECT * FROM silver.store_controls WHERE business_date = $business_date)
SELECT coalesce(d.store_id, l.store_id) AS store_id,
       d.total_amount AS declared, l.revenue AS loaded
FROM declared d
FULL OUTER JOIN loaded l ON l.store_id = d.store_id AND l.currency = d.currency
WHERE d.store_id IS NULL                                   -- sales, no report
   OR abs(d.total_amount - coalesce(l.revenue, 0)) > 0.01  -- amounts differ
   OR d.row_count <> coalesce(l.n, 0);                     -- lines differ
```

Le 2 décembre, le magasin S414 avait déclaré 211 759,00 USD ; nous en avions chargé 423 518,00.

**14 devises, aucune conversion dans la gate.** Chaque comparaison se fait dans la devise déclarée par le magasin : convertir d'abord laisserait les taux de change masquer ou créer des écarts. La couche silver rejette toute ligne dont la devise diffère de celle de son magasin. Gold reste en devise locale ; un total consolidé dans une devise de reporting relève de la couche BI, avec une table de taux datée (hors du périmètre de cette expérimentation).

Une quatrième requête compare chaque pays au même jour de semaine des quatre dernières semaines. Elle **ne bloque jamais** : elle déclenche une alerte métier.

### Résultats couche par couche (30 novembre, une journée propre)

| Couche | Lignes | Durée | Résultat |
|---|---|---|---|
| Bronze : 450 fichiers de ventes + 450 rapports | 381 791 | 1,83 s | lignes brutes + liste des fichiers |
| Silver : typée, validée | 381 791 | 0,42 s | 0 rejet |
| Quality gate : 4 contrôles | — | 0,29 s | 4 × PASS → **GO** |
| Gold : PostgreSQL | 450 | 0,24 s | une ligne par magasin, S121 à zéro |

Total 3,07 s, pic mémoire 273 Mo. Médianes de trois exécutions ; conditions en section 7.

---

## 6. Gérer les anomalies : Go / No Go

![Workflow de la quality gate](../docs/images/03_quality_gate_workflow.png)

Trois issues, toutes testées :

- **Données propres → GO.** La journée est publiée.
- **Fichier manquant ou en double → NO GO.** Rien n'est publié pour cette journée ; gold garde sa dernière version certifiée.
- **Baisse réelle des ventes → GO avec alerte.** Le 3 décembre, tous les magasins français ont vendu 30 % de moins. Fichiers complets, totaux concordants. La journée a été publiée avec une alerte : *France −30,9 % par rapport aux quatre derniers jeudis*.

C'est tout l'enjeu. Le magasin de Lyon manquant n'a fait varier le chiffre d'affaires de la France que de −3,2 % : un contrôle de tendance seul ne l'aurait pas vu. **Seule la complétude distingue « le magasin a moins vendu » de « le fichier du magasin manque ».**

**La fraîcheur, montrée au lecteur.** Garder la dernière version certifiée ne suffit pas : le tableau de bord doit dire de quand elle date. Une vue PostgreSQL fournit cette date à la couche décisionnelle, quel que soit l'outil BI ; après les deux journées bloquées, elle indiquait :

```text
 certified_through | days_waiting
 2026-11-30        | 2026-12-01, 2026-12-02
```

**Observabilité.** Chaque décision, chaque contrôle, son nombre d'anomalies, un échantillon et sa propre durée sont écrits dans un journal PostgreSQL que n'importe quel outil BI ou Grafana peut lire :

```text
 business_date | decision      | silver_rows | gold_rows
 2026-11-30    | GO            |     381,791 |       450
 2026-12-01    | NO_GO         |     404,136 |         0
 2026-12-02    | NO_GO         |     428,139 |         0
 2026-12-03    | GO_WITH_ALERT |     441,708 |       450
 2026-12-01    | GO            |     404,886 |       450  ← rejeu
 2026-12-02    | GO            |     427,251 |       450  ← rejeu
```

**Rejouer, et rejouer encore.** Le magasin renvoie ses fichiers, l'exécution de la date est effacée, la gate repasse. La publication supprime et réécrit la journée dans une seule transaction : rejouer le 2 décembre une seconde fois a laissé gold identique, 450 magasins, 427 251 lignes, le même chiffre d'affaires au centime près.

![Incident et reprise](../docs/images/04_incident_recovery.png)

**Avec Airflow.** Les quatre scénarios ci-dessus ont tourné en ligne de commande. J'ai ensuite passé la journée métier suivante, le **4 décembre**, dans le DAG Airflow avec le même incident, Lyon manquant. La première exécution s'est terminée en **échec**, volontairement : publication sautée, visible en rouge. Après le renvoi des fichiers et l'effacement de l'exécution, elle s'est terminée en **succès**, avec 896 lignes de plus : exactement celles de Lyon.

![Exécutions Airflow](../docs/images/05_airflow_dag_runs.png)

---

## 7. Résultats

### Sans et avec la gate

Les mêmes fichiers sont passés dans deux pipelines.

| Jour | Incident | Sans gate | Avec gate |
|---|---|---|---|
| 30 nov. | aucun (S121 n'a rien vendu) | correct | GO, correct |
| 1er déc. | fichiers de Lyon manquants | publié, **France −3,2 %** | **NO GO** : S053 manquant |
| 2 déc. | fichier de Los Angeles envoyé deux fois | publié, **États-Unis +3,7 %** | **NO GO** : 888 doublons |
| 3 déc. | baisse réelle en France | publié, sans alerte | GO + **alerte métier** |

Après rejeu, le pipeline avec gate a publié les deux journées sans aucune erreur. L'autre affiche toujours les chiffres faux. Une erreur de 3 % ne saute pas aux yeux sur un graphique : c'est pour cela qu'elle arrive jusqu'au comité.

### Ce que coûte la gate

C'est le résultat que je trouve le plus utile. Même journée, 450 magasins, volume croissant par magasin :

![Ce que coûte la quality gate](../docs/images/01_volume.png)

| Lignes par jour | Volume d'entrée | Sans gate | Avec gate | Contrôles seuls | Pic mémoire |
|---|---|---|---|---|---|
| 381 791 | 23 Mo | 2,8 s | 3,1 s | 0,29 s (9 %) | 273 Mo |
| 1 911 293 | 112 Mo | 6,1 s | 8,0 s | 0,58 s (7 %) | 984 Mo |
| 3 821 891 | 224 Mo | 11,5 s | 12,7 s | 1,37 s (11 %) | 1,7 Go |
| 9 560 242 | 560 Mo | 27,6 s | 30,4 s | 3,28 s (11 %) | 3,2 Go |

À 9,6 millions de lignes, l'exécution passe de 27,6 s à 30,4 s : **environ 3 secondes, soit 10 %, pour empêcher la publication de KPI faux.** (Les contrôles seuls prennent 3,3 s ; les autres étapes varient légèrement d'une exécution à l'autre.)

Les durées par contrôle du journal ont aussi révélé ma propre erreur : une première version du contrôle des doublons qui prenait 18,8 s et 7,2 Go à 9,6 millions de lignes, corrigée en comptant d'abord.

### DuckDB face à PostgreSQL, mêmes contrôles, mêmes données

Lignes silver chargées dans PostgreSQL 17 avec `COPY`. Les trois contrôles bloquants tournent sur les deux moteurs.

![Mêmes contrôles, deux moteurs](../docs/images/02_duckdb_vs_pg.png)

| Lignes | DuckDB | PostgreSQL par défaut | PostgreSQL + 2 index | Chargement (COPY) | Création des index |
|---|---|---|---|---|---|
| 381 791 | 0,06 s | 0,72 s | 0,25 s | 1,9 s | 1,5 s |
| 3 821 891 | 0,49 s | 6,96 s | 2,34 s | 13,8 s | 12,2 s |
| 9 560 242 | 1,57 s | 17,1 s | 6,5 s | 28,3 s | 23,3 s |

Sur ces contrôles, ces données et cette machine, DuckDB a été environ **4 fois plus rapide qu'un PostgreSQL indexé** et 11 fois plus rapide sans index supplémentaire ; le contrôle des doublons fait presque toute la différence. Ce n'est pas un classement général : PostgreSQL n'a pas été optimisé. DuckDB gagne en contrôlant les fichiers tels qu'ils sont, sans index à concevoir.

### Conditions de mesure

| Chiffre | Ce qui est chronométré | Exécutions |
|---|---|---|
| Tableau par couche, tableau et graphique de coût | Le pipeline complet dans un nouveau processus Python : bronze, silver, 4 contrôles (le contrôle de tendance lit l'historique dans PostgreSQL), gold | Médiane de 3 ; avec et sans gate en alternance |
| DuckDB face à PostgreSQL | Les 3 contrôles bloquants seuls, sur des données déjà chargées, dans une connexion ouverte | Médiane de 3 par moteur |
| Scénarios, journal, Airflow | Une exécution par jour, pour tester les décisions, pas la vitesse | 1 |

D'où 0,29 s pour la gate dans le tableau de coût (4 contrôles, une lecture PostgreSQL) et 0,06 s dans la comparaison (3 contrôles, connexion déjà ouverte).

Machine : Intel Core i7-13700H (20 cœurs logiques), 64 Go de RAM, Windows 11. Python 3.12.10, DuckDB 2.0.1 et PostgreSQL 17.11 (Docker, WSL 2), tous deux avec leurs réglages par défaut. Airflow 3.4.0 dans Docker : une exécution complète du DAG a pris 26 à 30 s, plus lentement qu'en natif car le conteneur lit un dossier Windows monté.

---

## 8. Conclusion : quand DuckDB est la bonne gate

DuckDB convient à une quality gate quand les données arrivent sous forme de **fichiers** et doivent être contrôlées **avant** chargement, à l'échelle d'une **journée métier** (des millions de lignes, pas des milliards), avec des contrôles en **SQL simple** et **sans serveur supplémentaire**.

Je choisirais autrement si de nombreux processus devaient écrire en même temps, si les données vivaient déjà dans un entrepôt cloud, ou si les contrôles nécessitaient tout l'historique d'une très grande plateforme.

Ce que je retiens de cette expérimentation n'est pas un record de vitesse mais une habitude : **ne jamais publier un KPI qui n'a pas été vérifié par rapport à ce que la source a déclaré, et toujours montrer sa fraîcheur.** DuckDB rend cette habitude peu coûteuse.

Code, générateur de données, tests, DAG Airflow, sources draw.io et résultats bruts derrière chaque graphique : **[github.com/cnanaj-wq/duckdb-quality-gate](https://github.com/cnanaj-wq/duckdb-quality-gate)**

---

*Les magasins, les ventes et les incidents sont fictifs et reproductibles. Les mesures sont réelles, prises sur la machine décrite ci-dessus ; les vôtres varieront.*

**Tags :** DuckDB · Data Engineering · Data Quality · Apache Airflow · Business Intelligence
