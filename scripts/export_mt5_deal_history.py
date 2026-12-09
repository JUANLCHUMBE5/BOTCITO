"""Export the current MT5 terminal's executed deal history for local analysis.

This script is deliberately read-only: it never logs into another account and
never creates, edits, or closes an order.  It only reads the terminal that is
already open and writes a local CSV suitable for the bot's audit pipeline.
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import MetaTrader5 as mt5


FIELDS = (
    "time_utc",
    "ticket",
    "order_ticket",
    "position_ticket",
    "symbol",
    "deal_type",
    "entry",
    "reason",
    "volume",
    "price",
    "profit",
    "commission",
    "swap",
    "fee",
    "net_pnl",
    "magic",
    "comment",
)


def _deal_row(deal: object) -> dict[str, object]:
    timestamp = datetime.fromtimestamp(int(getattr(deal, "time", 0)), tz=timezone.utc)
    profit = float(getattr(deal, "profit", 0.0))
    commission = float(getattr(deal, "commission", 0.0))
    swap = float(getattr(deal, "swap", 0.0))
    fee = float(getattr(deal, "fee", 0.0))
    return {
        "time_utc": timestamp.isoformat(),
        "ticket": int(getattr(deal, "ticket", 0)),
        "order_ticket": int(getattr(deal, "order", 0)),
        "position_ticket": int(getattr(deal, "position_id", 0)),
        "symbol": str(getattr(deal, "symbol", "")),
        "deal_type": int(getattr(deal, "type", -1)),
        "entry": int(getattr(deal, "entry", -1)),
        "reason": int(getattr(deal, "reason", -1)),
        "volume": float(getattr(deal, "volume", 0.0)),
        "price": float(getattr(deal, "price", 0.0)),
        "profit": profit,
        "commission": commission,
        "swap": swap,
        "fee": fee,
        "net_pnl": profit + commission + swap + fee,
        "magic": int(getattr(deal, "magic", 0)),
        "comment": str(getattr(deal, "comment", "")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Exporta deals del terminal MT5 ya conectado")
    parser.add_argument("--days", type=int, default=365, help="Ventana histórica a exportar")
    parser.add_argument("--output", default="data/audit/mt5_deals.csv")
    args = parser.parse_args()

    if args.days < 1:
        raise ValueError("--days debe ser al menos 1")
    if not mt5.initialize():
        raise RuntimeError(f"No se pudo abrir MT5: {mt5.last_error()}")
    try:
        account = mt5.account_info()
        if account is None:
            raise RuntimeError("MT5 no devolvió una cuenta conectada")
        until = datetime.now(timezone.utc)
        since = until - timedelta(days=args.days)
        deals = mt5.history_deals_get(since, until)
        if deals is None:
            raise RuntimeError(f"No se pudo leer historial de deals: {mt5.last_error()}")

        rows = [_deal_row(deal) for deal in deals]
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)

        summary = {
            "generated_at_utc": until.isoformat(),
            "source": "current MetaTrader5 terminal history",
            "account_login": int(account.login),
            "server": str(account.server),
            "from_utc": since.isoformat(),
            "to_utc": until.isoformat(),
            "deals": len(rows),
            "net_pnl": round(sum(float(row["net_pnl"]) for row in rows), 6),
            "path": str(output),
        }
        output.with_suffix(".summary.json").write_text(
            json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()
