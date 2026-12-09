"""Comparative Shadow Runner (A: Baseline V3.1 vs B: Candidate V3.1) — zero MT5 orders."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import time
from typing import Any, Mapping

from backend.risk.adaptive_capital import SymbolSpec
from backend.risk.adaptive_position_scaling import AdaptivePositionScalingEngine, PositionScalingRequest
from backend.risk.adaptive_risk_reward import AdaptiveRiskRewardEngine, RiskRewardRequest
from backend.signals.adaptive_router import (
    AdaptiveStrategyRouter,
    EngineId,
    EngineSignal,
    MarketSnapshot,
    PortfolioState,
)
from backend.v3.prospective_trace import ProspectiveTraceStore, TraceMode


DEFAULT_CANDIDATE_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "candidate_shadow_v31.json"


@dataclass(frozen=True)
class CandidateShadowConfig:
    """Validated configuration for comparative Shadow (strictly non-executing)."""

    shadow_only: bool = True
    execute_orders: bool = False
    real_trading_enabled: bool = False
    v31c_enabled: bool = False
    v31d_enabled: bool = False
    btc_shadow_only: bool = True
    rag_authority_enabled: bool = False
    ml_authority_enabled: bool = False
    news_intelligence_enabled: bool = True
    news_intelligence_mode: str = "preventive"
    news_intelligence_target: str = "arm_b"
    champion_zbr_c0_isolated_enabled: bool = False
    router_5_engines_enabled: bool = False
    trailing_m15_symbols: tuple[str, ...] = ("USTECm", "EURUSDm")
    trailing_m15_excluded: tuple[str, ...] = ("US500m",)
    min_rr: float = 2.0
    max_rr: float = 4.0
    trace_db_path: str = "data/shadow_comparative_trace.db"

    @classmethod
    def from_json(cls, path: Path = DEFAULT_CANDIDATE_CONFIG_PATH) -> "CandidateShadowConfig":
        raw = json.loads(path.read_text(encoding="utf-8"))
        strategy = raw.get("strategy", {})
        arr = strategy.get("adaptive_rr", {})
        trail = strategy.get("structural_trailing_m15", {})
        trace = raw.get("prospective_trace", {})
        return cls(
            shadow_only=bool(raw.get("shadow_only", True)),
            execute_orders=bool(raw.get("execute_orders", False)),
            real_trading_enabled=bool(raw.get("real_trading_enabled", False)),
            v31c_enabled=bool(raw.get("v31c_enabled", False)),
            v31d_enabled=bool(raw.get("v31d_enabled", False)),
            btc_shadow_only=bool(raw.get("btc_shadow_only", True)),
            rag_authority_enabled=bool(raw.get("rag_authority_enabled", False)),
            ml_authority_enabled=bool(raw.get("ml_authority_enabled", False)),
            champion_zbr_c0_isolated_enabled=bool(raw.get("champion_zbr_c0_isolated_enabled", False)),
            router_5_engines_enabled=bool(raw.get("router_5_engines_enabled", False)),
            trailing_m15_symbols=tuple(trail.get("enabled_symbols", ["USTECm", "EURUSDm"])),
            trailing_m15_excluded=tuple(trail.get("excluded_symbols", ["US500m"])),
            min_rr=float(arr.get("min_rr", 2.0)),
            max_rr=float(arr.get("max_rr", 4.0)),
            trace_db_path=str(trace.get("db_path", "data/shadow_comparative_trace.db")),
        )


@dataclass(frozen=True)
class ShadowMarketEvent:
    """Single market bar + signal event fed identically to Baseline A and Candidate B."""

    symbol: str
    engine: str
    direction: str
    bar_timestamp_utc: str
    decision_timestamp_utc: str
    entry_price: float
    stop_loss_price: float
    base_tp_price: float
    base_volume_lots: float
    equity_usd: float
    risk_pct: float = 0.01
    spread_cost_usd: float = 0.0
    slippage_cost_usd: float = 0.0
    regime: str = "TREND"
    session: str = "NY"
    confidence: float = 0.70
    rag_observed_only: Mapping[str, Any] = field(default_factory=dict)
    ml_observed_only: Mapping[str, Any] = field(default_factory=dict)


@dataclass
class ArmMetrics:
    """Comparative performance metrics for one Shadow arm."""

    arm_name: str
    decisions_seen: int = 0
    approved_entries: int = 0
    closed_trades: int = 0
    wins: int = 0
    gross_profit_usd: float = 0.0
    gross_loss_usd: float = 0.0
    net_pnl_usd: float = 0.0
    net_r: float = 0.0
    peak_equity_usd: float = 0.0
    max_drawdown_pct: float = 0.0

    @property
    def profit_factor(self) -> float:
        if self.gross_loss_usd <= 0.0:
            return float("inf") if self.gross_profit_usd > 0.0 else 0.0
        return self.gross_profit_usd / self.gross_loss_usd

    @property
    def expectancy_r(self) -> float:
        return (self.net_r / self.closed_trades) if self.closed_trades > 0 else 0.0


@dataclass
class VirtualPosition:
    """Hypothetical Shadow position tracked without sending MT5 orders."""

    decision_id: str
    arm_name: str
    symbol: str
    direction: str
    entry_price: float
    stop_loss_price: float
    take_profit_price: float
    volume_lots: float
    risk_usd: float
    opened_at_utc: str
    trailing_m15: bool = False
    spread_cost_usd: float = 0.0


class ComparativeShadowRunner:
    """Runs Baseline (A) and Candidate (B) on identical market events with ProspectiveTraceStore."""

    def __init__(
        self,
        config: CandidateShadowConfig | None = None,
        trace_store: ProspectiveTraceStore | None = None,
        initial_equity_usd: float = 500.0,
    ) -> None:
        self.config = config or CandidateShadowConfig()
        self._validate_safety_invariants()
        self.trace_store = trace_store or ProspectiveTraceStore(db_path=self.config.trace_db_path)
        self.rr_engine = AdaptiveRiskRewardEngine()
        self.scaling_engine = AdaptivePositionScalingEngine()
        self.initial_equity_usd = float(initial_equity_usd)
        self.metrics: dict[str, ArmMetrics] = {
            "baseline_a": ArmMetrics(arm_name="baseline_a", peak_equity_usd=self.initial_equity_usd),
            "candidate_b": ArmMetrics(arm_name="candidate_b", peak_equity_usd=self.initial_equity_usd),
        }
        self.btc_metrics: dict[str, ArmMetrics] = {
            "baseline_a": ArmMetrics(arm_name="baseline_a_btc", peak_equity_usd=self.initial_equity_usd),
            "candidate_b": ArmMetrics(arm_name="candidate_b_btc", peak_equity_usd=self.initial_equity_usd),
        }
        self.open_positions: list[VirtualPosition] = []
        self.btc_observability: dict[str, Any] = {
            "btc_shadow_enabled": bool(self.config.shadow_only and not self.config.execute_orders and self.config.btc_shadow_only),
            "evaluations_total": 0,
            "accepted": 0,
            "rejected": 0,
            "rejection_reasons": {},
            "last_regime": "",
            "last_tick_age_s": None,
        }
        self.news_observability: dict[str, Any] = {
            "enabled": bool(self.config.shadow_only and not self.config.execute_orders and self.config.news_intelligence_enabled),
            "mode": self.config.news_intelligence_mode,
            "target": self.config.news_intelligence_target,
            "evaluations": 0,
            "blocked_entries": 0,
            "warnings": 0,
            "counterfactual_blocked_signals": 0,
            "last_update_utc": None,
        }

    @staticmethod
    def is_market_open_and_fresh(
        tick_time_epoch: float,
        bar_time_epoch: float,
        now_epoch: float,
        max_tick_age_s: float = 120.0,
        max_bar_age_s: float = 1800.0,
    ) -> bool:
        """Return True only if both tick and M15 bar are fresh (market is actively trading)."""
        if tick_time_epoch <= 0 or bar_time_epoch <= 0:
            return False
        return (now_epoch - tick_time_epoch) <= max_tick_age_s and (now_epoch - bar_time_epoch) <= max_bar_age_s

    def _validate_safety_invariants(self) -> None:
        if not self.config.shadow_only or self.config.execute_orders:
            raise ValueError("ComparativeShadowRunner must run with shadow_only=True and execute_orders=False")
        if self.config.real_trading_enabled:
            raise ValueError("real_trading_enabled must be False in Shadow")
        if self.config.v31c_enabled or self.config.v31d_enabled:
            raise ValueError("V3.1C/D must remain disabled")
        if self.config.rag_authority_enabled or self.config.ml_authority_enabled:
            raise ValueError("RAG and ML must remain passive (authority disabled)")

    def uses_structural_trailing_m15(self, symbol: str) -> bool:
        """Return True only for symbols validated for M15 structural trailing (USTECm, EURUSDm)."""
        if symbol in self.config.trailing_m15_excluded:
            return False
        return symbol in self.config.trailing_m15_symbols

    def evaluate_news_preventive(self, symbol: str, impact: str = "LOW", verified: bool = True) -> dict[str, Any]:
        """Deterministic preventive News Intelligence filter for Arm B only (Shadow only)."""
        if not (self.config.shadow_only and not self.config.execute_orders and self.config.news_intelligence_enabled):
            return {"blocked": False, "warning": False, "reason": "news_intelligence_disabled"}
        self.news_observability["evaluations"] += 1
        self.news_observability["last_update_utc"] = datetime.now(timezone.utc).isoformat()
        imp = impact.upper()
        if not verified:
            return {"blocked": False, "warning": False, "reason": "unverified_uncertainty_logged"}
        if imp == "HIGH":
            self.news_observability["blocked_entries"] += 1
            self.news_observability["counterfactual_blocked_signals"] += 1
            return {"blocked": True, "warning": True, "reason": f"high_impact_news_preventive:{symbol}"}
        if imp == "MEDIUM":
            self.news_observability["warnings"] += 1
            return {"blocked": False, "warning": True, "reason": f"medium_impact_news_warning:{symbol}"}
        return {"blocked": False, "warning": False, "reason": "low_impact_normal"}

    def evaluate_event(self, event: ShadowMarketEvent) -> dict[str, dict[str, Any]]:
        """Evaluate identical market event on Baseline A and Candidate B, recording both in ProspectiveTraceStore."""
        risk_dist = abs(event.entry_price - event.stop_loss_price)
        risk_usd = max(0.0, event.equity_usd * event.risk_pct)

        target_metrics = self.btc_metrics if event.symbol == "BTCUSDTm" else self.metrics
        target_metrics["baseline_a"].decisions_seen += 1
        target_metrics["baseline_a"].approved_entries += 1
        rec_a = self.trace_store.record_decision(
            account_id="shadow_baseline_a",
            mode=TraceMode.SHADOW,
            symbol=event.symbol,
            engine=event.engine,
            direction=event.direction,
            bar_timestamp_utc=event.bar_timestamp_utc,
            decision_timestamp_utc=event.decision_timestamp_utc,
            approved=True,
            regime=event.regime,
            session=event.session,
            entry_price_ref=event.entry_price,
            stop_loss_price=event.stop_loss_price,
            take_profit_price=event.base_tp_price,
            volume_lots=event.base_volume_lots,
            risk_usd=risk_usd,
            rag_observed_only=dict(event.rag_observed_only),
            ml_observed_only=dict(event.ml_observed_only),
            metadata={"arm": "baseline_a", "trailing_m15": False, "shadow_only": True},
        )

        target_metrics["candidate_b"].decisions_seen += 1
        target_metrics["candidate_b"].approved_entries += 1
        rr_decision = self.rr_engine.evaluate(
            RiskRewardRequest(
                symbol=event.symbol,
                strategy=event.engine,
                direction=event.direction,
                entry_price=event.entry_price,
                structural_sl_price=event.stop_loss_price,
                structural_tp_price=event.base_tp_price,
                regime=event.regime,
                min_rr=self.config.min_rr,
                extended_rr=self.config.max_rr,
            )
        )
        rr_ratio = min(self.config.max_rr, max(self.config.min_rr, float(rr_decision.target_rr)))
        if event.direction.upper() == "LONG":
            cand_tp = event.entry_price + risk_dist * rr_ratio
        else:
            cand_tp = event.entry_price - risk_dist * rr_ratio

        scaling = self.scaling_engine.evaluate(
            PositionScalingRequest(
                symbol=event.symbol,
                equity_usd=event.equity_usd,
                available_margin_usd=event.equity_usd,
                authorized_risk_pct=event.risk_pct,
                entry_price=event.entry_price,
                stop_loss_price=event.stop_loss_price,
                take_profit_price=cand_tp,
                spec=SymbolSpec(
                    symbol=event.symbol,
                    contract_size=1.0,
                    volume_min=0.01,
                    volume_max=10.0,
                    volume_step=0.01,
                    tick_value=0.01,
                    tick_size=0.01,
                ),
            )
        )
        cand_lots = float(scaling.lots) if getattr(scaling, "allowed", True) else 0.0
        news_res = self.evaluate_news_preventive(event.symbol, impact="LOW", verified=True)
        trailing_m15 = self.uses_structural_trailing_m15(event.symbol)
        cand_approved = bool(getattr(scaling, "allowed", True)) and not news_res["blocked"]
        if not cand_approved:
            self.metrics["candidate_b"].approved_entries = max(0, self.metrics["candidate_b"].approved_entries - 1)

        rec_b = self.trace_store.record_decision(
            account_id="shadow_candidate_b",
            mode=TraceMode.SHADOW,
            symbol=event.symbol,
            engine=event.engine,
            direction=event.direction,
            bar_timestamp_utc=event.bar_timestamp_utc,
            decision_timestamp_utc=event.decision_timestamp_utc,
            approved=True,
            regime=event.regime,
            session=event.session,
            entry_price_ref=event.entry_price,
            stop_loss_price=event.stop_loss_price,
            take_profit_price=cand_tp,
            volume_lots=cand_lots,
            risk_usd=risk_usd,
            rag_observed_only=dict(event.rag_observed_only),
            ml_observed_only=dict(event.ml_observed_only),
            metadata={
                "arm": "candidate_b",
                "rr_ratio": rr_ratio,
                "trailing_m15": trailing_m15,
                "shadow_only": True,
            },
        )

        for dec_rec, v_lots, tp_p in (
            (rec_a, event.base_volume_lots, event.base_tp_price),
            (rec_b, cand_lots, cand_tp),
        ):
            ord_id = f"shadow_ord_{dec_rec.decision_id}"
            deal_id = f"shadow_deal_{dec_rec.decision_id}"
            pos_id = f"shadow_pos_{dec_rec.decision_id}"
            self.trace_store.link_order(
                decision_id=dec_rec.decision_id,
                order_id=ord_id,
                order_sent=False,
                order_timestamp_utc=event.decision_timestamp_utc,
                volume_lots=max(0.0, float(v_lots)),
            )
            if float(v_lots) <= 0.0:
                continue
            self.trace_store.link_deal(
                order_id=ord_id,
                deal_id=deal_id,
                entry_type="IN",
                volume=v_lots,
                price=event.entry_price,
                position_id=pos_id,
                deal_timestamp_utc=event.decision_timestamp_utc,
                commission_usd=-event.spread_cost_usd,
            )
            self.trace_store.link_position(
                position_id=pos_id,
                decision_id=dec_rec.decision_id,
                opened_timestamp_utc=event.decision_timestamp_utc,
            )

        self.open_positions.append(
            VirtualPosition(
                decision_id=rec_a.decision_id,
                arm_name="baseline_a",
                symbol=event.symbol,
                direction=event.direction.upper(),
                entry_price=event.entry_price,
                stop_loss_price=event.stop_loss_price,
                take_profit_price=event.base_tp_price,
                volume_lots=event.base_volume_lots,
                risk_usd=risk_usd,
                opened_at_utc=event.decision_timestamp_utc,
                trailing_m15=False,
                spread_cost_usd=event.spread_cost_usd + event.slippage_cost_usd,
            )
        )
        self.open_positions.append(
            VirtualPosition(
                decision_id=rec_b.decision_id,
                arm_name="candidate_b",
                symbol=event.symbol,
                direction=event.direction.upper(),
                entry_price=event.entry_price,
                stop_loss_price=event.stop_loss_price,
                take_profit_price=cand_tp,
                volume_lots=cand_lots,
                risk_usd=risk_usd,
                opened_at_utc=event.decision_timestamp_utc,
                trailing_m15=trailing_m15,
                spread_cost_usd=event.spread_cost_usd + event.slippage_cost_usd,
            )
        )

        return {
            "baseline_a": {
                "decision_id": rec_a.decision_id,
                "tp_price": event.base_tp_price,
                "volume_lots": event.base_volume_lots,
                "trailing_m15": False,
            },
            "candidate_b": {
                "decision_id": rec_b.decision_id,
                "tp_price": cand_tp,
                "volume_lots": cand_lots,
                "rr_ratio": rr_ratio,
                "trailing_m15": trailing_m15,
            },
        }

    def check_virtual_positions(
        self,
        symbol: str,
        bar_high: float,
        bar_low: float,
        close_timestamp_utc: str,
    ) -> list[dict[str, Any]]:
        """Evaluate open virtual positions for SL/TP hits and M15 structural trailing."""
        closed: list[dict[str, Any]] = []
        remaining: list[VirtualPosition] = []
        for pos in self.open_positions:
            if pos.symbol != symbol or close_timestamp_utc <= pos.opened_at_utc:
                remaining.append(pos)
                continue
            risk_dist = abs(pos.entry_price - pos.stop_loss_price)
            if risk_dist <= 0:
                remaining.append(pos)
                continue

            if pos.trailing_m15:
                if pos.direction == "LONG" and bar_high >= pos.entry_price + risk_dist:
                    pos.stop_loss_price = max(pos.stop_loss_price, pos.entry_price)
                elif pos.direction == "SHORT" and bar_low <= pos.entry_price - risk_dist:
                    pos.stop_loss_price = min(pos.stop_loss_price, pos.entry_price)

            exit_price: float | None = None
            close_reason = ""
            if pos.direction == "LONG":
                if bar_low <= pos.stop_loss_price:
                    exit_price, close_reason = pos.stop_loss_price, "sl_hit"
                elif bar_high >= pos.take_profit_price:
                    exit_price, close_reason = pos.take_profit_price, "tp_hit"
            else:
                if bar_high >= pos.stop_loss_price:
                    exit_price, close_reason = pos.stop_loss_price, "sl_hit"
                elif bar_low <= pos.take_profit_price:
                    exit_price, close_reason = pos.take_profit_price, "tp_hit"

            if exit_price is None:
                remaining.append(pos)
                continue

            pnl_r_gross = (
                (exit_price - pos.entry_price) / risk_dist
                if pos.direction == "LONG"
                else (pos.entry_price - exit_price) / risk_dist
            )
            gross_pnl_usd = pnl_r_gross * pos.risk_usd
            net_pnl_usd = gross_pnl_usd - pos.spread_cost_usd
            net_r = (net_pnl_usd / pos.risk_usd) if pos.risk_usd > 0 else 0.0

            arm = (self.btc_metrics if pos.symbol == "BTCUSDTm" else self.metrics)[pos.arm_name]
            arm.closed_trades += 1
            if net_pnl_usd > 0:
                arm.wins += 1
                arm.gross_profit_usd += net_pnl_usd
            else:
                arm.gross_loss_usd += abs(net_pnl_usd)
            arm.net_pnl_usd += net_pnl_usd
            arm.net_r += net_r
            cur_eq = self.initial_equity_usd + arm.net_pnl_usd
            arm.peak_equity_usd = max(arm.peak_equity_usd, cur_eq)
            if arm.peak_equity_usd > 0:
                dd_pct = ((arm.peak_equity_usd - cur_eq) / arm.peak_equity_usd) * 100.0
                arm.max_drawdown_pct = max(arm.max_drawdown_pct, dd_pct)

            if float(pos.volume_lots) > 0.0:
                self.trace_store.record_close(
                    position_id=f"shadow_pos_{pos.decision_id}",
                    close_deal_id=f"shadow_close_deal_{pos.decision_id}",
                    closed_volume=pos.volume_lots,
                    close_timestamp_utc=close_timestamp_utc,
                    close_price=exit_price,
                    close_reason=close_reason,
                    gross_pnl_usd=gross_pnl_usd,
                    commission_usd=-pos.spread_cost_usd,
                )
            closed.append(
                {
                    "decision_id": pos.decision_id,
                    "arm": pos.arm_name,
                    "symbol": pos.symbol,
                    "close_reason": close_reason,
                    "net_pnl_usd": round(net_pnl_usd, 4),
                    "net_r": round(net_r, 4),
                }
            )
        self.open_positions = remaining
        return closed

    def status_snapshot(self, started_at_utc: str, cycle_count: int) -> dict[str, Any]:
        """Return JSON-serializable comparative status snapshot."""
        return {
            "pid": os.getpid(),
            "shadow_only": self.config.shadow_only,
            "execute_orders": self.config.execute_orders,
            "started_at_utc": started_at_utc,
            "last_heartbeat_utc": datetime.now(timezone.utc).isoformat(),
            "cycle_count": cycle_count,
            "open_virtual_positions": len(self.open_positions),
            "arms_core6": {
                k: {
                    "decisions_seen": v.decisions_seen,
                    "closed_trades": v.closed_trades,
                    "wins": v.wins,
                    "net_pnl_usd": round(v.net_pnl_usd, 4),
                    "net_r": round(v.net_r, 4),
                    "profit_factor": round(v.profit_factor, 4) if v.profit_factor != float("inf") else "inf",
                    "expectancy_r": round(v.expectancy_r, 4),
                    "max_drawdown_pct": round(v.max_drawdown_pct, 4),
                }
                for k, v in self.metrics.items()
            },
            "btc_observability": self.btc_observability,
            "news_intelligence": self.news_observability,
            "arms_btc_shadow": {
                k: {
                    "decisions_seen": v.decisions_seen,
                    "closed_trades": v.closed_trades,
                    "wins": v.wins,
                    "net_pnl_usd": round(v.net_pnl_usd, 4),
                    "net_r": round(v.net_r, 4),
                    "profit_factor": round(v.profit_factor, 4) if v.profit_factor != float("inf") else "inf",
                    "expectancy_r": round(v.expectancy_r, 4),
                    "max_drawdown_pct": round(v.max_drawdown_pct, 4),
                }
                for k, v in self.btc_metrics.items()
            },
        }


def run_continuous(
    symbols: tuple[str, ...] = ("USTECm", "EURUSDm", "US500m", "XAUUSDm", "EURJPYm", "US30m", "BTCUSDTm"),
    poll_seconds: float = 15.0,
    virtual_equity_usd: float = 500.0,
    stop_file: str = "data/shadow_comparative.stop",
    status_file: str = "data/shadow_comparative_status.json",
    log_file: str = "logs/shadow_comparative_v31.log",
) -> None:
    """Run continuous read-only MT5 comparative Shadow loop until stop_file appears."""
    import MetaTrader5 as mt5  # type: ignore

    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    Path(status_file).parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=log_file,
        level=logging.INFO,
        format="%(asctime)sZ %(levelname)s %(message)s",
    )
    if not mt5.initialize():
        raise RuntimeError(f"MT5 read-only initialize failed: {mt5.last_error()}")

    cfg = CandidateShadowConfig.from_json()
    clean_store = ProspectiveTraceStore(db_path="data/shadow_comparative_v31_clean.db")
    runner = ComparativeShadowRunner(config=cfg, trace_store=clean_store, initial_equity_usd=virtual_equity_usd)
    router = AdaptiveStrategyRouter(
        strict_sessions=True,
        btc_shadow_enabled=(cfg.shadow_only and not cfg.execute_orders and cfg.btc_shadow_only),
    )
    started_at = datetime.now(timezone.utc).isoformat()
    last_bar_ts: dict[str, int] = {}
    cycle = 0
    logging.info("ComparativeShadowRunner started PID=%s symbols=%s", os.getpid(), symbols)

    try:
        while not Path(stop_file).exists():
            cycle += 1
            now_epoch = time.time()
            for sym in symbols:
                rates = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_M15, 0, 55)
                h1_rates = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_H1, 0, 55)
                tick = mt5.symbol_info_tick(sym)
                if rates is None or len(rates) < 52 or h1_rates is None or len(h1_rates) < 52 or tick is None:
                    continue
                bar = rates[-2]
                bar_ts = int(bar["time"])
                if not runner.is_market_open_and_fresh(float(tick.time), float(bar_ts), now_epoch):
                    continue

                bar_iso = datetime.fromtimestamp(bar_ts, tz=timezone.utc).isoformat()
                runner.check_virtual_positions(sym, float(bar["high"]), float(bar["low"]), bar_iso)

                if last_bar_ts.get(sym) == bar_ts:
                    continue
                last_bar_ts[sym] = bar_ts

                h1_closes = [float(r["close"]) for r in h1_rates[:-1]]
                h1_ema20 = sum(h1_closes[-20:]) / 20.0
                h1_ema50 = sum(h1_closes[-50:]) / 50.0
                h1_close = h1_closes[-1]
                h1_atr = max(1e-6, sum(abs(float(r["high"]) - float(r["low"])) for r in h1_rates[-15:-1]) / 14.0)
                atr7 = max(1e-6, sum(abs(float(r["high"]) - float(r["low"])) for r in rates[-8:-1]) / 7.0)
                atr50 = max(1e-6, sum(abs(float(r["high"]) - float(r["low"])) for r in rates[-51:-1]) / 50.0)
                hour_lima = (datetime.fromtimestamp(bar_ts, tz=timezone.utc).hour - 5) % 24
                mid_price = (float(tick.ask) + float(tick.bid)) / 2.0
                spread_pct = abs(float(tick.ask) - float(tick.bid)) / max(1e-9, mid_price)

                snapshot = MarketSnapshot(
                    symbol=sym,
                    hour_lima=hour_lima,
                    h1_adx=25.0,
                    h1_ema20=h1_ema20,
                    h1_ema50=h1_ema50,
                    h1_close=h1_close,
                    h1_atr=h1_atr,
                    atr7=atr7,
                    atr50=atr50,
                    spread_pct=spread_pct,
                    spread_median_pct=spread_pct,
                    bar_timestamp_utc=bar_iso,
                )
                direction = "LONG" if h1_ema20 >= h1_ema50 else "SHORT"
                entry = float(tick.ask if direction == "LONG" else tick.bid)
                sl_dist = max(float(bar["high"]) - float(bar["low"]), atr7)
                sl = entry - sl_dist if direction == "LONG" else entry + sl_dist
                tp = entry + sl_dist * 1.5 if direction == "LONG" else entry - sl_dist * 1.5
                candidates = [
                    EngineSignal(
                        engine=EngineId.TREND_FOLLOWING,
                        direction=direction,
                        sl_distance=sl_dist,
                        score=0.70,
                        as_of_utc=bar_iso,
                    ),
                    EngineSignal(
                        engine=EngineId.INTRADAY_ZBR,
                        direction=direction,
                        sl_distance=sl_dist,
                        score=0.68,
                        as_of_utc=bar_iso,
                    ),
                ]
                decision = router.route(
                    snapshot=snapshot,
                    candidates=candidates,
                    portfolio=PortfolioState(equity_usd=virtual_equity_usd),
                    entry_price=entry,
                )
                if sym == "BTCUSDTm":
                    runner.btc_observability["evaluations_total"] += 1
                    runner.btc_observability["last_regime"] = decision.regime.value
                    runner.btc_observability["last_tick_age_s"] = round(now_epoch - float(tick.time), 2)
                    if decision.approved:
                        runner.btc_observability["accepted"] += 1
                    else:
                        runner.btc_observability["rejected"] += 1
                        r_key = decision.rejection_reason or "unknown"
                        reasons = runner.btc_observability["rejection_reasons"]
                        reasons[r_key] = int(reasons.get(r_key, 0)) + 1
                if not decision.approved or decision.selected_signal is None:
                    continue

                sig = decision.selected_signal
                spread_cost = abs(float(tick.ask) - float(tick.bid)) * 0.01
                ev = ShadowMarketEvent(
                    symbol=sym,
                    engine=sig.engine.value,
                    direction=sig.direction,
                    bar_timestamp_utc=bar_iso,
                    decision_timestamp_utc=bar_iso,
                    entry_price=entry,
                    stop_loss_price=sl,
                    base_tp_price=tp,
                    base_volume_lots=0.01,
                    equity_usd=virtual_equity_usd,
                    spread_cost_usd=spread_cost,
                    regime=decision.regime.value,
                )
                runner.evaluate_event(ev)

            snap = runner.status_snapshot(started_at, cycle)
            Path(status_file).write_text(json.dumps(snap, indent=2), encoding="utf-8")
            logging.info("HEARTBEAT cycle=%d open=%d", cycle, snap["open_virtual_positions"])
            time.sleep(poll_seconds)
    finally:
        mt5.shutdown()
        logging.info("ComparativeShadowRunner stopped cleanly.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="BOTXRP Comparative Shadow Runner (zero MT5 orders)")
    parser.add_argument("--continuous", action="store_true", help="Run continuous read-only MT5 Shadow loop")
    parser.add_argument("--poll-seconds", type=float, default=15.0)
    parser.add_argument("--virtual-equity", type=float, default=500.0)
    args = parser.parse_args()
    if args.continuous:
        run_continuous(poll_seconds=args.poll_seconds, virtual_equity_usd=args.virtual_equity)
    else:
        cfg = CandidateShadowConfig.from_json()
        print(f"ComparativeShadowRunner ready: shadow_only={cfg.shadow_only}, trailing_m15={cfg.trailing_m15_symbols}")
