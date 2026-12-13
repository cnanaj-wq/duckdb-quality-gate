"""Daily store sales: bronze -> silver -> DuckDB quality gate -> gold (PostgreSQL).

The business date is the DAG run's logical date. Run a day with:
  airflow dags trigger store_sales_quality_gate --logical-date 2026-11-30T00:00:00+00:00
Replay a day after the source is fixed (clear the run):
  airflow tasks clear store_sales_quality_gate -s 2026-11-30 -e 2026-11-30 -y
"""

import logging
import uuid
from datetime import UTC, datetime

from airflow.sdk import TriggerRule, dag, get_current_context, task
from airflow.sdk.exceptions import AirflowFailException

from pipeline import quality_gate as qg

log = logging.getLogger(__name__)


def business_date():
    return get_current_context()["logical_date"].date()


@dag(
    dag_id="store_sales_quality_gate",
    schedule=None,
    start_date=datetime(2026, 11, 1, tzinfo=UTC),
    catchup=False,
    max_active_runs=1,  # DuckDB file: one writer at a time
    tags=["duckdb", "data-quality"],
)
def store_sales_quality_gate():

    @task
    def load_bronze():
        con = qg.connect(attach_postgres=False)
        rows = qg.load_bronze(con, business_date())
        con.close()
        return rows

    @task
    def build_silver(_bronze_rows):
        con = qg.connect(attach_postgres=False)
        kept, rejected = qg.build_silver(con, business_date())
        con.close()
        return {"silver_rows": kept, "rejected_rows": rejected}

    @task
    def run_quality_gate(_silver):
        con = qg.connect()
        results = qg.run_checks(con, business_date())
        con.close()
        for r in results:
            log.info("%-4s %-24s issues=%s %s", r.status, r.name, r.issues, r.sample[:2])
        # One id per gate execution: a replay (cleared run) gets a new journal entry
        run_id = f"{business_date():%Y%m%d}-af-{uuid.uuid4().hex[:8]}"
        return {"run_id": run_id, "decision": qg.decide(results), "checks": [r.__dict__ for r in results]}

    @task.branch
    def go_no_go(gate):
        log.info("Decision: %s", gate["decision"])
        return "block_publication" if gate["decision"] == "NO_GO" else "publish_gold"

    @task
    def publish_gold(gate):
        con = qg.connect()
        rows = qg.publish_gold(con, business_date(), gate["run_id"], gate["decision"])
        con.close()
        if gate["decision"] == "GO_WITH_ALERT":
            trend = next(c for c in gate["checks"] if c["name"] == "sales_trend")
            log.warning("BUSINESS ALERT - published, but sales are unusually low: %s", trend["sample"])
        return rows

    @task
    def block_publication(gate):
        failed = [c["name"] for c in gate["checks"] if c["status"] == "FAIL"]
        log.error("Publication blocked for %s: %s. Gold keeps the last validated version.",
                  business_date(), failed)
        return failed

    @task(trigger_rule=TriggerRule.ALL_DONE)
    def write_journal(bronze_rows, silver, gate, gold_rows):
        ctx = get_current_context()
        report = qg.RunReport(gate["run_id"], business_date().isoformat(), "gate")
        report.decision = gate["decision"]
        report.bronze_rows = bronze_rows
        report.silver_rows = silver["silver_rows"]
        report.rejected_rows = silver["rejected_rows"]
        report.gold_rows = gold_rows or 0
        report.checks = gate["checks"]
        con = qg.connect()
        qg.write_journal(con, report, ctx["ti"].start_date)
        con.close()
        if report.decision == "NO_GO":
            raise AirflowFailException(f"NO GO for {report.business_date}: publication blocked")

    bronze = load_bronze()
    silver = build_silver(bronze)
    gate = run_quality_gate(silver)
    published = publish_gold(gate)
    blocked = block_publication(gate)
    go_no_go(gate) >> [published, blocked]
    write_journal(bronze, silver, gate, published) << blocked


store_sales_quality_gate()
