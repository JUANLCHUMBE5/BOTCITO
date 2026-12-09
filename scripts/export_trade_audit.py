from __future__ import annotations

import argparse
from collections import defaultdict, deque
from datetime import date
import json
from pathlib import Path
from typing import Any
from urllib.request import urlopen

import pandas as pd


ENTRY_SIDES = {"LONG", "SHORT"}


def _context(row: dict[str, Any]) -> dict[str, Any]:
    try:
        return json.loads(row.get("context_json") or "{}")
    except (TypeError, json.JSONDecodeError):
        return {}


def _load_trades(base_url: str, limit: int) -> list[dict[str, Any]]:
    with urlopen(f"{base_url.rstrip('/')}/api/trades?limit={limit}", timeout=20) as response:
        payload = json.load(response)
    return list(payload.get("trades") or [])


def pair_operations(trades: list[dict[str, Any]]) -> pd.DataFrame:
    """Pair entry and close ledger rows without changing the trading database."""
    queues: dict[tuple[str, str, str], deque[dict[str, Any]]] = defaultdict(deque)
    operations: list[dict[str, Any]] = []
    for row in sorted(trades, key=lambda item: (str(item.get("created_at", "")), int(item.get("id", 0)))):
        side = str(row.get("side", ""))
        if side in ENTRY_SIDES:
            entry = dict(row)
            entry["remaining_quantity"] = float(row.get("quantity") or 0.0)
            queues[(str(row.get("account_name")), str(row.get("symbol")), side)].append(entry)
            continue
        if not side.startswith("CLOSE_"):
            continue
        direction = side.removeprefix("CLOSE_")
        key = (str(row.get("account_name")), str(row.get("symbol")), direction)
        remaining_close = float(row.get("quantity") or 0.0)
        close_quantity = max(remaining_close, 1e-12)
        close_context = _context(row)
        while remaining_close > 1e-12:
            entry = queues[key][0] if queues[key] else None
            matched = min(remaining_close, float(entry["remaining_quantity"])) if entry else remaining_close
            entry_context = _context(entry or {})
            opened_at = pd.to_datetime((entry or {}).get("created_at"), utc=True, errors="coerce")
            closed_at = pd.to_datetime(row.get("created_at"), utc=True, errors="coerce")
            duration = (
                (closed_at - opened_at).total_seconds() / 60.0
                if pd.notna(opened_at) and pd.notna(closed_at)
                else None
            )
            fusion = entry_context.get("signal_fusion") or {}
            allocated_pnl = float(row.get("pnl") or 0.0) * matched / close_quantity
            operations.append({
                "close_trade_id": int(row.get("id") or 0),
                "entry_trade_id": int((entry or {}).get("id") or 0) or None,
                "account": row.get("account_name"),
                "symbol": row.get("symbol"),
                "direction": direction,
                "quantity": matched,
                "entry_price": float((entry or {}).get("price") or 0.0),
                "exit_price": float(row.get("price") or 0.0),
                "opened_at_utc": opened_at.isoformat() if pd.notna(opened_at) else None,
                "closed_at_utc": closed_at.isoformat() if pd.notna(closed_at) else None,
                "duration_minutes": round(duration, 3) if duration is not None else None,
                "setup": (
                    entry_context.get("experiment_setup")
                    or close_context.get("experiment_setup")
                    or "unknown"
                ),
                "candidate_setups": ",".join(fusion.get("candidate_setups") or []),
                "confirmation_groups": ",".join(fusion.get("confirmation_groups") or []),
                "ml_probability": fusion.get("ml_probability"),
                "exit_reason": row.get("reason"),
                "pnl_usd": round(allocated_pnl, 6),
                "result": "WIN" if allocated_pnl > 0 else "LOSS" if allocated_pnl < 0 else "FLAT",
            })
            remaining_close -= matched
            if entry:
                entry["remaining_quantity"] -= matched
                if entry["remaining_quantity"] <= 1e-12:
                    queues[key].popleft()
            else:
                break
    return pd.DataFrame(operations)


def build_summary(frame: pd.DataFrame) -> dict[str, Any]:
    wins = frame[frame["pnl_usd"] > 0]
    losses = frame[frame["pnl_usd"] < 0]

    def grouped(column: str) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for name, group in frame.groupby(column, dropna=False):
            group_wins = group[group["pnl_usd"] > 0]
            group_losses = group[group["pnl_usd"] < 0]
            loss_total = abs(float(group_losses["pnl_usd"].sum()))
            result.append({
                column: str(name),
                "operations": int(len(group)),
                "wins": int(len(group_wins)),
                "losses": int(len(group_losses)),
                "win_rate": round(float(len(group_wins) / max(len(group), 1) * 100), 2),
                "pnl_usd": round(float(group["pnl_usd"].sum()), 6),
                "average_pnl_usd": round(float(group["pnl_usd"].mean()), 6),
                "profit_factor": round(float(group_wins["pnl_usd"].sum()) / loss_total, 4) if loss_total else None,
            })
        return sorted(result, key=lambda item: item["pnl_usd"], reverse=True)

    return {
        "operations": int(len(frame)),
        "wins": int(len(wins)),
        "losses": int(len(losses)),
        "win_rate": round(float(len(wins) / max(len(frame), 1) * 100), 2),
        "net_pnl_usd": round(float(frame["pnl_usd"].sum()), 6),
        "average_win_usd": round(float(wins["pnl_usd"].mean()), 6) if len(wins) else 0.0,
        "average_loss_usd": round(float(losses["pnl_usd"].mean()), 6) if len(losses) else 0.0,
        "by_symbol": grouped("symbol"),
        "by_setup": grouped("setup"),
        "by_exit_reason": grouped("exit_reason"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Exporta operaciones cerradas del ledger local")
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--date", default=date.today().isoformat())
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--output", default="data/audit")
    args = parser.parse_args()

    operations = pair_operations(_load_trades(args.url, min(max(args.limit, 1), 200)))
    selected = operations[
        operations["closed_at_utc"].astype(str).str.startswith(args.date)
    ].copy()
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / f"operations_{args.date}.csv"
    summary_path = output_dir / f"operations_{args.date}_summary.json"
    selected.to_csv(csv_path, index=False)
    summary = build_summary(selected)
    summary_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"csv": str(csv_path), "summary": str(summary_path), **summary}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
