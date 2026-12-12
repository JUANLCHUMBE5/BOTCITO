"""Storage history mixin: leaderboard, historial por horas y circuit breaker."""

from __future__ import annotations

from contextlib import closing
import json
from typing import Any


class HistoryStorageMixin:
    def get_experiment_leaderboard(self, account_name: str | None = None) -> list[dict[str, Any]]:
        params: tuple[Any, ...] = ("CLOSE_%",)
        account_filter = ""
        if account_name:
            account_filter = "AND account_name = ?"
            params = (*params, account_name)
        rows = self._fetchall(
            f"""
            SELECT account_name, symbol, side, pnl, context_json, created_at
            FROM trades
            WHERE mode = 'paper'
              AND side LIKE ?
              AND context_json IS NOT NULL
              {account_filter}
            ORDER BY id DESC
            LIMIT 5000
            """,
            params,
        )
        grouped: dict[str, dict[str, Any]] = {}
        for raw_row in rows:
            row = dict(raw_row)
            try:
                context = json.loads(str(row.get("context_json") or "{}"))
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if context.get("invalidated") is True:
                continue
            setup = str(context.get("experiment_setup") or context.get("setup") or context.get("setup_name") or "").strip()
            if not setup:
                raw_reason = str(context.get("reason") or row.get("reason") or "")
                if "setup=" in raw_reason:
                    try:
                        setup = raw_reason.split("setup=")[1].split(";")[0].strip()
                    except Exception:
                        setup = ""
                if not setup:
                    setup = "MOMENTUM_PULLBACK"
            pnl = float(row.get("pnl") or 0.0)
            item = grouped.setdefault(setup, {
                "setup": setup,
                "trades": 0,
                "wins": 0,
                "losses": 0,
                "gross_profit": 0.0,
                "gross_loss": 0.0,
                "net_pnl": 0.0,
                "best_pnl": pnl,
                "worst_pnl": pnl,
                "symbols": set(),
            })
            item["trades"] += 1
            if pnl > 0:
                item["wins"] += 1
                item["gross_profit"] += pnl
            else:
                item["losses"] += 1
                item["gross_loss"] += abs(pnl)
            item["net_pnl"] += pnl
            item["best_pnl"] = max(float(item["best_pnl"]), pnl)
            item["worst_pnl"] = min(float(item["worst_pnl"]), pnl)
            item["symbols"].add(str(row.get("symbol") or ""))

        leaderboard: list[dict[str, Any]] = []
        for item in grouped.values():
            trades = int(item["trades"])
            wins = int(item["wins"])
            losses = int(item["losses"])
            gross_p = float(item["gross_profit"])
            gross_l = float(item["gross_loss"])
            pf = round(gross_p / gross_l, 2) if gross_l > 0 else (99.0 if gross_p > 0 else 0.0)
            leaderboard.append({
                "setup": item["setup"],
                "trades": trades,
                "wins": wins,
                "losses": losses,
                "win_rate": round(wins / trades * 100, 1) if trades else 0.0,
                "net_pnl": round(float(item["net_pnl"]), 2),
                "avg_pnl": round(float(item["net_pnl"]) / trades, 2) if trades else 0.0,
                "profit_factor": pf,
                "best_pnl": round(float(item["best_pnl"]), 2),
                "worst_pnl": round(float(item["worst_pnl"]), 2),
                "symbols": sorted(item["symbols"]),
            })
        return sorted(
            leaderboard,
            key=lambda item: (item["net_pnl"], item["win_rate"], item["trades"]),
            reverse=True,
        )

    def save_history_rows(
        self,
        source: str,
        interval: str,
        rows: list[tuple[str, float, float, float, float, float]],
    ) -> int:
        if not rows:
            return 0
        params = [
            (source, interval, timestamp, open_price, high, low, close, volume)
            for timestamp, open_price, high, low, close, volume in rows
        ]
        if self.is_postgres:
            conn = self._connect_pg()
            try:
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO xrp_market_history (
                            source, interval, timestamp, open, high, low, close, volume
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT(source, interval, timestamp) DO NOTHING
                        """,
                        params,
                    )
                    inserted = max(0, cur.rowcount)
                conn.commit()
                return inserted
            finally:
                conn.close()

        with closing(self._connect_sqlite()) as conn:
            before = conn.total_changes
            conn.executemany(
                """
                INSERT OR IGNORE INTO xrp_market_history (
                    source, interval, timestamp, open, high, low, close, volume
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                params,
            )
            inserted = conn.total_changes - before
            conn.commit()
            return inserted

    def get_hourly_history_context(self, hour: int) -> dict[str, float]:
        if self.is_postgres:
            hour_expression = "EXTRACT(HOUR FROM CAST(timestamp AS TIMESTAMP))"
        else:
            hour_expression = "CAST(strftime('%H', timestamp) AS INTEGER)"
        rows = self._fetchall(
            f"""
            SELECT {hour_expression} as h, close, open, high, low, volume
            FROM xrp_market_history
            WHERE interval = '1h' AND {hour_expression} = ?
            ORDER BY timestamp DESC
            LIMIT 100
            """,
            (hour,),
        )
        if not rows:
            return {
                "avg_hourly_return": 0.0,
                "positive_hour_ratio": 0.5,
                "avg_hourly_range_pct": 0.0,
                "avg_hourly_volume_30d": 0.0,
                "projected_hourly_volume_ratio": 0.0,
                "samples": 0.0,
            }

        returns = [
            (float(r["close"]) - float(r["open"])) / max(float(r["open"]), 1e-9)
            for r in rows
            if float(r["open"]) > 0
        ]
        if not returns:
            return {
                "avg_hourly_return": 0.0,
                "positive_hour_ratio": 0.5,
                "avg_hourly_range_pct": 0.0,
                "avg_hourly_volume_30d": 0.0,
                "projected_hourly_volume_ratio": 0.0,
                "samples": 0.0,
            }

        positives = sum(1 for r in returns if r > 0)
        ranges = [
            (float(r["high"]) - float(r["low"])) / max(float(r["open"]), 1e-9)
            for r in rows
            if float(r["open"]) > 0
        ]
        volumes = [float(r["volume"]) for r in rows]
        return {
            "avg_hourly_return": sum(returns) / len(returns),
            "positive_hour_ratio": positives / len(returns),
            "avg_hourly_range_pct": sum(ranges) / len(ranges) if ranges else 0.0,
            "avg_hourly_volume_30d": sum(volumes) / len(volumes) if volumes else 0.0,
            "projected_hourly_volume_ratio": 0.0,
            "samples": float(len(returns)),
        }

    def set_circuit_breaker_state(self, account_name: str, triggered: bool, date_str: str) -> None:
        self._execute_write(
            """
            INSERT INTO circuit_breaker_state (account_name, triggered, triggered_date)
            VALUES (?, ?, ?)
            ON CONFLICT(account_name) DO UPDATE SET
                triggered = excluded.triggered,
                triggered_date = excluded.triggered_date
            """,
            (account_name, int(triggered), date_str),
        )

    def get_circuit_breaker_state(self, account_name: str) -> dict[str, Any] | None:
        row = self._fetchone(
            "SELECT * FROM circuit_breaker_state WHERE account_name = ?",
            (account_name,),
        )
        return dict(row) if row else None
