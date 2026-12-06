"""Manually run a stock candle backfill/update; no scheduler is started."""

import argparse
import json
from datetime import date

if __package__:
    from .apps.db.database import SessionLocal
    from .apps.services.market_data import (backfill_active_stocks, backfill_stock_history,
                                           update_active_stocks, update_stock_history)
else:
    from apps.db.database import SessionLocal
    from apps.services.market_data import (backfill_active_stocks, backfill_stock_history,
                                           update_active_stocks, update_stock_history)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", help="Update one active stock (default: all active stocks)")
    parser.add_argument("--backfill", action="store_true", help="Fetch older history before the earliest stored candle")
    parser.add_argument("--from-date", type=date.fromisoformat, default=date(2020, 1, 1),
                        help="Initial backfill date (default: 2020-01-01)")
    parser.add_argument("--to-date", type=date.fromisoformat, default=date.today(),
                        help="Last date to request (default: today)")
    args = parser.parse_args()
    if args.from_date > args.to_date:
        parser.error("--from-date must be on or before --to-date")
    with SessionLocal() as db:
        if args.symbol:
            try:
                if args.backfill:
                    attempts = backfill_stock_history(db, args.symbol, from_date=args.from_date, to_date=args.to_date)
                    result = {"symbol": args.symbol.strip().upper(), "status": attempts[-1].status if attempts else "no_data_needed",
                              "records_received": sum(item.records_received for item in attempts),
                              "records_inserted": sum(item.records_inserted for item in attempts)}
                else:
                    attempt = update_stock_history(db, args.symbol, to_date=args.to_date, initial_from=args.from_date)
                    result = {"symbol": args.symbol.strip().upper(), "status": attempt.status,
                              "records_received": attempt.records_received, "records_inserted": attempt.records_inserted}
            except Exception as exc:
                result = {"symbol": args.symbol.strip().upper(), "status": "failed", "error": str(exc)}
                print(json.dumps(result, indent=2))
                return 1
            print(json.dumps(result, indent=2))
            return 0
        results = (backfill_active_stocks(db, from_date=args.from_date, to_date=args.to_date)
                   if args.backfill else update_active_stocks(db, to_date=args.to_date, initial_from=args.from_date))
        print(json.dumps(results, indent=2))
        return int(any(row["status"] == "failed" for row in results))


if __name__ == "__main__":
    raise SystemExit(main())
