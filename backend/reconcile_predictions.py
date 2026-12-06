"""Manually reconcile persisted forecasts against exact persisted market candles."""

import argparse
import json

from sqlalchemy import select

if __package__:
    from .apps.db.database import SessionLocal
    from .apps.models.stock import Stock
    from .apps.services.intelligence import reconcile_predictions
else:
    from apps.db.database import SessionLocal
    from apps.models.stock import Stock
    from apps.services.intelligence import reconcile_predictions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--symbol", help="Reconcile one registered stock, for example TCS")
    scope.add_argument("--all", action="store_true", help="Reconcile predictions for all registered stocks")
    parser.add_argument("--dry-run", action="store_true", help="Calculate the result and roll back all reconciliation changes")
    parser.add_argument("--as-of", help="Treat this ISO date as today for deterministic operations (YYYY-MM-DD)")
    args = parser.parse_args()
    try:
        with SessionLocal() as db:
            registered = list(db.execute(select(Stock).order_by(Stock.symbol)).scalars())
            if args.all:
                symbols = [item.symbol for item in registered]
            else:
                requested = args.symbol.strip().upper()
                if requested not in {item.symbol for item in registered}:
                    parser.error(f"unsupported stock symbol: {requested}")
                symbols = [requested]
            from datetime import date
            cutoff = date.fromisoformat(args.as_of) if args.as_of else None
            result = reconcile_predictions(db, symbols=symbols, as_of=cutoff, dry_run=args.dry_run)
            print(json.dumps({"symbols": symbols, **result}, indent=2))
        return 0
    except ValueError as exc:
        parser.error(str(exc))
    except Exception as exc:
        print(json.dumps({"error": "Reconciliation command failed", "detail": str(exc)}, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
