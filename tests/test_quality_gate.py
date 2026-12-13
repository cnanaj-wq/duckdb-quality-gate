"""Tests of the three blocking checks, on a small generated day (no PostgreSQL needed).

Run: python -m pytest -q
"""

from datetime import date

import pytest

from pipeline import quality_gate as qg
from scripts import generate_store_files as gen

DAY = date(2026, 11, 30)
BLOCKING = [c for c in qg.CHECKS if c[2]]


@pytest.fixture
def day(tmp_path, monkeypatch):
    """Return a function that writes one small business day and runs bronze, silver and the checks."""
    monkeypatch.setattr(qg, "LANDING", tmp_path / "landing")
    monkeypatch.setattr(qg, "WAREHOUSE", tmp_path / "test.duckdb")
    stores, products = gen.load_reference()

    def run(missing=(), duplicate=(), zero_sales=(), no_report=(), tweak=None):
        gen.write_day(
            DAY,
            stores,
            products,
            qg.LANDING,
            tmp_path / "truth",
            set(missing),
            set(duplicate),
            {},
            scale=0.05,
            zero_sales=set(zero_sales),
            no_report=set(no_report),
        )
        con = qg.connect(attach_postgres=False)
        qg.load_bronze(con, DAY)
        qg.build_silver(con, DAY)
        if tweak:
            con.execute(tweak)
        results = {r.name: r for r in qg.run_checks(con, DAY, BLOCKING)}
        return con, results

    return run


def statuses(results):
    return {name: r.status for name, r in results.items()}


def test_clean_day_passes(day):
    _, results = day()
    assert set(statuses(results).values()) == {"PASS"}


def test_store_open_with_zero_sales_passes(day):
    # S121 sends CSV, S120 sends Parquet: both send an empty file and a report at 0
    _, results = day(zero_sales=["S121", "S120"])
    assert set(statuses(results).values()) == {"PASS"}


def test_missing_store_blocks(day):
    _, results = day(missing=["S053"])
    check = results["missing_files"]
    assert check.status == "FAIL"
    assert check.sample[0]["store_id"] == "S053"
    assert check.sample[0]["sales_file_missing"] == "True"
    assert check.sample[0]["closing_report_missing"] == "True"


def test_missing_closing_report_blocks_both_ways(day):
    _, results = day(no_report=["S200"])
    assert results["missing_files"].sample[0]["closing_report_missing"] == "True"
    recon = results["revenue_reconciliation"]
    assert recon.status == "FAIL"
    assert recon.sample[0]["issue"] == "sales without closing report"


def test_duplicate_file_blocks(day):
    _, results = day(duplicate=["S414"])
    assert results["duplicates"].status == "FAIL"
    assert results["revenue_reconciliation"].status == "FAIL"


def test_same_ticket_number_in_two_stores_is_not_a_duplicate(day):
    # Strip the store prefix: ticket numbers now repeat across stores, as in many POS systems
    _, results = day(
        tweak="UPDATE silver.sales_lines SET transaction_id = regexp_replace(transaction_id, '^S[0-9]+-', '')"
    )
    assert results["duplicates"].status == "PASS"


def test_bronze_and_silver_are_idempotent(day):
    con, _ = day()
    before = con.execute(
        "SELECT (SELECT count(*) FROM bronze.sales_lines), "
        "(SELECT count(*) FROM silver.sales_lines), "
        "(SELECT count(*) FROM bronze.landed_files)"
    ).fetchone()
    qg.load_bronze(con, DAY)
    qg.build_silver(con, DAY)
    after = con.execute(
        "SELECT (SELECT count(*) FROM bronze.sales_lines), "
        "(SELECT count(*) FROM silver.sales_lines), "
        "(SELECT count(*) FROM bronze.landed_files)"
    ).fetchone()
    assert before == after
