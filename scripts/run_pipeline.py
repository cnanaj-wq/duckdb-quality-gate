"""Run the pipeline for one or several business dates.

  python scripts/run_pipeline.py --init                       create the PostgreSQL schemas
  python scripts/run_pipeline.py --date 2026-11-30            bronze -> silver -> gate -> gold
  python scripts/run_pipeline.py --date 2026-11-30 --no-gate  same pipeline without the gate
  python scripts/run_pipeline.py --start 2026-11-02 --days 28 publish a history
"""

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import quality_gate


def print_report(r):
    t = r.timings_s
    print(f"\n{r.business_date}  run {r.run_id}  mode={r.mode}")
    print(f"  bronze  {r.bronze_rows:>10,} rows   {t.get('bronze', 0):>6.2f} s")
    print(f"  silver  {r.silver_rows:>10,} rows   {t.get('silver', 0):>6.2f} s   rejected {r.rejected_rows:,}")
    if r.mode == "gate":
        print(f"  gate    {'':>10}        {t.get('gate', 0):>6.2f} s")
        for c in r.checks:
            print(f"     {c['status']:<4}  {c['name']:<24} issues={c['issues']:<5} {c['seconds']:.2f} s")
    print(f"  gold    {r.gold_rows:>10,} rows   {t.get('gold', 0):>6.2f} s")
    print(f"  DECISION {r.decision}   total {t['total']:.2f} s   peak memory {r.peak_memory_mb} MB")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--date", type=date.fromisoformat)
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--days", type=int, default=1)
    parser.add_argument("--no-gate", action="store_true")
    parser.add_argument("--json", type=Path, help="write the run reports to this JSON file")
    args = parser.parse_args()

    if args.init:
        con = quality_gate.connect()
        quality_gate.init_postgres(con)
        con.close()
        print("PostgreSQL schemas gold and ops are ready")

    dates = []
    if args.date:
        dates = [args.date]
    elif args.start:
        dates = [args.start + timedelta(days=i) for i in range(args.days)]

    reports = []
    for d in dates:
        r = quality_gate.run(d, with_gate=not args.no_gate)
        print_report(r)
        reports.append(r.to_dict())

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(reports, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
