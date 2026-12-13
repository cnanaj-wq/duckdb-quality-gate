"""Generate the daily files sent by the 450 stores of the fictional retail network.

Each store sends, every day:
  * one sales file (one row per ticket line), as CSV or Parquet depending on its POS version;
  * one closing report (end-of-day control file): number of lines and total amount, in local
    currency. A store open with no sale sends an empty sales file and a report with 0 lines.

The store list and the product catalogue come from the lab-sales-analysis project
(data/reference). Amounts are expressed in each store's local currency.

Incidents can be injected to reproduce the article's scenarios:
  --missing-store S123     the store sends nothing for the day
  --duplicate-store S045   the store sends its sales file twice (second copy renamed)
  --sales-drop France:0.30 every store in France really sells 30 % less (files stay complete)
  --zero-sales-store S121  the store is open but sells nothing (empty file + report at 0)
  --no-report-store S200   the store sends its sales file but not its closing report

The real totals are also written to data/truth/ (outside the landing zone) so that the
error of a pipeline without a quality gate can be measured.

Usage:
  python scripts/generate_store_files.py --start 2026-11-02 --days 29
  python scripts/generate_store_files.py --start 2026-11-30 --days 1 --missing-store S123
"""

import argparse
import csv
import shutil
import zlib
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "data" / "reference"

# Rough price level of each currency compared with the catalogue (cosmetic only).
CURRENCY_FACTOR = {
    "USD": 1,
    "CAD": 1.35,
    "EUR": 0.92,
    "GBP": 0.79,
    "JPY": 150,
    "KRW": 1300,
    "CNY": 7.2,
    "INR": 83,
    "IDR": 15500,
    "VND": 24500,
    "THB": 35,
    "MXN": 17,
    "AED": 3.67,
    "SAR": 3.75,
}
WEEKDAY_FACTOR = [0.85, 0.90, 0.95, 1.00, 1.10, 1.35, 0.85]  # Monday .. Sunday
PAYMENT_METHODS = ["Visa", "Mastercard", "Cash", "Apple Pay", "Google Pay"]
TICKETS_PER_DAY = 330


def load_reference():
    with open(REFERENCE / "stores.csv", newline="", encoding="utf-8") as f:
        stores = list(csv.DictReader(f))
    with open(REFERENCE / "products.csv", newline="", encoding="utf-8") as f:
        products = list(csv.DictReader(f))
    return stores, products


def store_day_lines(store, products, day, drop_ratio, scale=1.0):
    """Return the ticket lines of one store for one day, as a pyarrow table."""
    seed = zlib.crc32(f"{store['store_id']}|{day.isoformat()}".encode())
    rng = np.random.default_rng(seed)
    size_factor = 0.6 + (zlib.crc32(store["store_id"].encode()) % 800) / 1000  # 0.6 .. 1.4, stable
    n_tickets = int(TICKETS_PER_DAY * size_factor * WEEKDAY_FACTOR[day.weekday()] * (1 - drop_ratio) * scale)
    n_tickets = max(n_tickets, 1)

    lines_per_ticket = rng.integers(1, 6, n_tickets)  # 1 to 5 lines
    n_lines = int(lines_per_ticket.sum())
    ticket_idx = np.repeat(np.arange(n_tickets), lines_per_ticket)
    line_no = np.concatenate([np.arange(1, k + 1) for k in lines_per_ticket])

    opening = np.datetime64(datetime.combine(day, datetime.min.time()) + timedelta(hours=9), "s")
    seconds = np.sort(rng.integers(0, 12 * 3600, n_tickets))[ticket_idx]

    base_prices = np.array([float(p["base_price"]) for p in products])
    product_pos = rng.integers(0, len(products), n_lines)
    price_level = rng.choice([0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0], n_lines)
    factor = CURRENCY_FACTOR[store["currency"]]
    unit_price = np.round(base_prices[product_pos] * price_level * factor, 2)
    quantity = rng.integers(1, 5, n_lines)
    line_amount = np.round(unit_price * quantity, 2)

    prefix = f"{store['store_id']}-{day:%Y%m%d}-"
    transaction_id = np.char.add(prefix, np.char.zfill(ticket_idx.astype(str), 5))
    payments = np.array(PAYMENT_METHODS)[rng.integers(0, len(PAYMENT_METHODS), n_tickets)][ticket_idx]

    return pa.table(
        {
            "transaction_id": pa.array(transaction_id.tolist(), pa.string()),
            "line_no": pa.array(line_no, pa.int32()),
            "store_id": [store["store_id"]] * n_lines,
            "sold_at": pa.array(opening + seconds.astype("timedelta64[s]"), pa.timestamp("s")),
            "product_id": [products[i]["product_id"] for i in product_pos],
            "quantity": pa.array(quantity, pa.int32()),
            "unit_price": unit_price,
            "line_amount": line_amount,
            "currency": [store["currency"]] * n_lines,
            "payment_method": payments.tolist(),
        }
    )


def write_day(
    day, stores, products, landing, truth_dir, missing, duplicate, drops, scale=1.0, zero_sales=(), no_report=()
):
    day_dir = landing / f"business_date={day.isoformat()}"
    if day_dir.exists():
        shutil.rmtree(day_dir)
    (day_dir / "sales").mkdir(parents=True)
    (day_dir / "controls").mkdir()

    truth_rows = []
    total_lines = 0
    for i, store in enumerate(stores):
        drop_ratio = drops.get(store["country"], 0.0)
        table = store_day_lines(store, products, day, drop_ratio, scale)
        if store["store_id"] in zero_sales:
            table = table.slice(0, 0)  # open, but no sale today
        amount = round(float(np.sum(table["line_amount"].to_numpy())), 2) if table.num_rows else 0.0
        truth_rows.append([day.isoformat(), store["store_id"], store["currency"], table.num_rows, amount])
        if store["store_id"] in missing:
            continue  # the store sends nothing today
        total_lines += table.num_rows

        # Two POS generations coexist: one store in three sends Parquet, the others CSV.
        if i % 3 == 2:
            target = day_dir / "sales" / f"{store['store_id']}.parquet"
            pq.write_table(table, target)
        else:
            target = day_dir / "sales" / f"{store['store_id']}.csv"
            pacsv.write_csv(table, target)
        if store["store_id"] in duplicate:
            shutil.copy(target, target.with_name(f"{target.stem}_resend{target.suffix}"))
            total_lines += table.num_rows
        if store["store_id"] in no_report:
            continue  # the closing report never arrived

        with open(day_dir / "controls" / f"{store['store_id']}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["store_id", "business_date", "row_count", "total_amount", "currency"])
            w.writerow([store["store_id"], day.isoformat(), table.num_rows, f"{amount:.2f}", store["currency"]])

    truth_dir.mkdir(parents=True, exist_ok=True)
    with open(truth_dir / f"{day.isoformat()}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["business_date", "store_id", "currency", "row_count", "total_amount"])
        w.writerows(truth_rows)
    return total_lines


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--start", required=True, type=date.fromisoformat)
    parser.add_argument("--days", type=int, default=1)
    parser.add_argument("--landing", type=Path, default=ROOT / "data" / "landing")
    parser.add_argument("--truth", type=Path, default=ROOT / "data" / "truth")
    parser.add_argument("--missing-store", action="append", default=[])
    parser.add_argument("--duplicate-store", action="append", default=[])
    parser.add_argument("--zero-sales-store", action="append", default=[])
    parser.add_argument("--no-report-store", action="append", default=[])
    parser.add_argument("--scale", type=float, default=1.0, help="volume multiplier for benchmarks")
    parser.add_argument("--sales-drop", action="append", default=[], help="Country:ratio, e.g. France:0.30")
    args = parser.parse_args()

    drops = {c: float(r) for c, r in (item.split(":") for item in args.sales_drop)}
    stores, products = load_reference()
    for offset in range(args.days):
        day = args.start + timedelta(days=offset)
        n = write_day(
            day,
            stores,
            products,
            args.landing,
            args.truth,
            set(args.missing_store),
            set(args.duplicate_store),
            drops,
            args.scale,
            set(args.zero_sales_store),
            set(args.no_report_store),
        )
        print(f"{day}  {n:>9,} lines written")


if __name__ == "__main__":
    main()
