"""Log-only observer wrapper for PortfolioProfitSupervisor P7 (zero order execution)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Iterable

from backend.risk.portfolio_profit import (
    GlobalProfitTrailingEngine,
    PortfolioActionType,
    PortfolioPositionSnapshot,
    PortfolioProfitSupervisor,
    PortfolioTrailingConfig,
)
from backend.services.mt5_notion_sync import sanitize_text


class PortfolioProfitLogOnlyObserver:
    """
    Observa decisiones hipotéticas de PortfolioProfitSupervisor P7 en modo 100% log-only.
    Nunca ejecuta cierres, parciales ni bloqueos reales sobre el bot operativo.
    """

    def __init__(
        self,
        *,
        session_id: str = "demo_p7_observer",
        log_path: str | Path = "data/shadow/p7_log_only.jsonl",
        state_path: str | Path | None = "data/shadow/p7_observer_state.json",
        config: PortfolioTrailingConfig | None = None,
    ) -> None:
        self.log_only: bool = True
        self.execution_enabled: bool = False
        self.log_path = Path(log_path)
        self.supervisor = PortfolioProfitSupervisor(
            GlobalProfitTrailingEngine(
                config=config,
                session_id=session_id,
                state_path=state_path,
            )
        )
        self.max_floating_observed_usd: float = 0.0
        self.hypothetical_protected_usd: float = 0.0
        self.hypothetical_partial_events: int = 0
        self.hypothetical_close_events: int = 0
        self._last_observed_ts: datetime | None = None
        self.meta_path = Path(str(state_path) + ".meta.json") if state_path else None
        self._load_meta()

    def _load_meta(self) -> None:
        if self.meta_path and self.meta_path.exists():
            try:
                data = json.loads(self.meta_path.read_text(encoding="utf-8"))
                self.max_floating_observed_usd = float(data.get("max_floating_observed_usd", 0.0))
                self.hypothetical_protected_usd = float(data.get("hypothetical_protected_usd", 0.0))
                self.hypothetical_partial_events = int(data.get("hypothetical_partial_events", 0))
                self.hypothetical_close_events = int(data.get("hypothetical_close_events", 0))
                raw_ts = data.get("last_observed_ts")
                if raw_ts:
                    self._last_observed_ts = datetime.fromisoformat(raw_ts)
            except Exception:
                pass
        if self.log_path.exists():
            try:
                lines = [ln for ln in self.log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
                if lines:
                    last = json.loads(lines[-1])
                    log_ts = datetime.fromisoformat(last["timestamp_utc"])
                    if self._last_observed_ts is None or log_ts > self._last_observed_ts:
                        self._last_observed_ts = log_ts
                        self.max_floating_observed_usd = max(self.max_floating_observed_usd, float(last.get("max_floating_observed_usd", 0.0)))
                        self.hypothetical_protected_usd = max(self.hypothetical_protected_usd, float(last.get("hypothetical_protected_usd", 0.0)))
                        self.hypothetical_partial_events = max(self.hypothetical_partial_events, int(last.get("hypothetical_partial_events", 0)))
                        self.hypothetical_close_events = max(self.hypothetical_close_events, int(last.get("hypothetical_close_events", 0)))
            except Exception:
                pass

    def _save_meta(self) -> None:
        if not self.meta_path:
            return
        self.meta_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.meta_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {
                    "max_floating_observed_usd": self.max_floating_observed_usd,
                    "hypothetical_protected_usd": self.hypothetical_protected_usd,
                    "hypothetical_partial_events": self.hypothetical_partial_events,
                    "hypothetical_close_events": self.hypothetical_close_events,
                    "last_observed_ts": self._last_observed_ts.isoformat() if self._last_observed_ts else None,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        tmp.replace(self.meta_path)

    def observe(
        self,
        positions: Iterable[PortfolioPositionSnapshot],
        *,
        realized_session_pnl_usd: float,
        champion_actual_pnl_usd: float | None = None,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Evalúa P7 sin ejecutar acciones y registra la observación en JSONL."""
        pos_list = list(positions)
        ts = now_utc or datetime.now(timezone.utc)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if self._last_observed_ts is not None and ts <= self._last_observed_ts:
            raise ValueError(f"Observación fuera de orden: {ts.isoformat()} <= {self._last_observed_ts.isoformat()}")
        self._last_observed_ts = ts
        floating_now = round(sum(float(p.unrealized_pnl_usd) for p in pos_list), 2)
        if floating_now > self.max_floating_observed_usd:
            self.max_floating_observed_usd = floating_now

        evaluation = self.supervisor.evaluate(
            pos_list,
            realized_session_pnl_usd=realized_session_pnl_usd,
            now_utc=ts,
        )
        actions_out: list[dict[str, Any]] = []
        for act in evaluation.actions:
            if act.action == PortfolioActionType.TAKE_PARTIAL:
                self.hypothetical_partial_events += 1
            elif act.action == PortfolioActionType.CONDITIONAL_CLOSE_ALL:
                self.hypothetical_close_events += 1
            actions_out.append(
                {
                    "action": act.action.value,
                    "reason": sanitize_text(act.reason),
                    "target_position_ids": list(act.target_position_ids),
                    "close_ratio": act.close_ratio,
                    "executed": False,
                }
            )

        protected_floor = round(float(evaluation.state.trailing_floor_usd), 2)
        if protected_floor > self.hypothetical_protected_usd:
            self.hypothetical_protected_usd = protected_floor

        champ_ref = (
            round(float(champion_actual_pnl_usd), 2)
            if champion_actual_pnl_usd is not None
            else round(float(evaluation.state.net_session_profit_usd), 2)
        )
        record: dict[str, Any] = {
            "timestamp_utc": ts.isoformat(),
            "log_only": True,
            "execution_enabled": False,
            "open_positions": len(pos_list),
            "floating_pnl_usd": floating_now,
            "max_floating_observed_usd": self.max_floating_observed_usd,
            "realized_session_pnl_usd": round(float(realized_session_pnl_usd), 2),
            "net_session_profit_usd": round(float(evaluation.state.net_session_profit_usd), 2),
            "flow_adjusted_peak_usd": round(float(evaluation.state.flow_adjusted_peak_usd), 2),
            "drawdown_from_peak_usd": round(float(evaluation.drawdown_from_peak_usd), 2),
            "drawdown_from_peak_pct": round(float(evaluation.drawdown_from_peak_pct), 4),
            "trailing_floor_usd": protected_floor,
            "hypothetical_protected_usd": self.hypothetical_protected_usd,
            "hypothetical_partial_events": self.hypothetical_partial_events,
            "hypothetical_close_events": self.hypothetical_close_events,
            "hypothetical_block_new_entries": bool(evaluation.block_new_entries),
            "hypothetical_actions": actions_out,
            "champion_actual_pnl_usd": champ_ref,
            "delta_p7_floor_vs_champion_usd": round(protected_floor - champ_ref, 2),
        }
        self._append_jsonl(record)
        self._save_meta()
        return record

    def _append_jsonl(self, record: dict[str, Any]) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
