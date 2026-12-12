"""Laboratorio shadow paralelo V3 (UnifiedShadowLab)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Sequence

from backend.risk.adaptive_capital import (
    AdaptiveCapitalConfig,
    AdaptiveCapitalManager,
    CapitalState,
    SymbolSpec,
)
from backend.signals.adaptive_router import AdaptiveStrategyRouter, EngineId
from backend.v3.contracts import (
    MarketSnapshot,
    PortfolioState,
    TradingSignal,
)
from backend.v3.unified_system_models import (
    SHADOW_LAB_MODELS,
    UnifiedShadowLabConfig,
    VirtualAccountState,
    ShadowModelComparison,
    _CORE3_SYMBOLS,
    _engine_matches,
    _parse_utc,
    _safe_to_engine_signals,
)


class UnifiedShadowLab:
    """Parallel V3 Shadow Lab comparing Champion, V2.1, V3 Unified, and individual engines.

        Operates on virtual accounts ($50, $100, $200, $300, $500, $1,000) with strictly `orders_sent=0`,
    zero credentials, V3 freeze (`2026-12-04T19:15:00Z`), and preserved V2.1 freeze
    (`2026-12-04T18:55:00Z`).
    """

    def __init__(self, config: UnifiedShadowLabConfig | None = None) -> None:
        self.config = config or UnifiedShadowLabConfig()
        self.orders_sent: int = 0
        self.credentials_used: tuple[str, ...] = ()
        self._v21_freeze_dt = _parse_utc(self.config.v21_freeze_timestamp_utc)
        self._v3_freeze_dt = _parse_utc(self.config.v3_freeze_timestamp_utc)
        self._last_bar_by_symbol: dict[str, datetime] = {}
        self.router = AdaptiveStrategyRouter(strict_sessions=True)
        self.acm = AdaptiveCapitalManager(AdaptiveCapitalConfig(enforce_recovery_risk_cap=True))
        self.models: dict[str, ShadowModelComparison] = {
            name: self._init_model(name) for name in SHADOW_LAB_MODELS
        }

    def _init_model(self, name: str) -> ShadowModelComparison:
        accounts = {
            f"${int(bal)}": VirtualAccountState(
                account_label=f"${int(bal)}",
                initial_balance_usd=float(bal),
                equity_usd=float(bal),
                peak_equity_usd=float(bal),
            )
            for bal in self.config.virtual_accounts_usd
        }
        return ShadowModelComparison(model_name=name, accounts=accounts)

    def evaluate_bar(
        self,
        snapshot: MarketSnapshot,
        candidates: Sequence[TradingSignal],
        portfolio: PortfolioState,
        *,
        entry_price: float,
        spec: SymbolSpec,
        mtf_alignment_score: float = 1.0,
        liquidity_bias: str = "NEUTRAL",
        rag_would_veto: bool = False,
        ml_prob: float | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Evaluate a prospective bar (>= V3 freeze) across all 9 models with 0 orders."""
        if not snapshot.bar_timestamp_utc:
            raise ValueError("snapshot.bar_timestamp_utc is required for prospective ShadowLab")
        bar_dt = _parse_utc(snapshot.bar_timestamp_utc)
        if bar_dt < self._v3_freeze_dt:
            raise ValueError(
                f"Bar precedes V3 freeze ({snapshot.bar_timestamp_utc} < {self.config.v3_freeze_timestamp_utc})"
            )
        prev_dt = self._last_bar_by_symbol.get(snapshot.symbol)
        if prev_dt is not None and bar_dt <= prev_dt:
            raise ValueError(
                f"Duplicate or out-of-order bar for {snapshot.symbol}: {bar_dt.isoformat()} <= {prev_dt.isoformat()}"
            )
        for sig in candidates:
            if sig.as_of_utc and _parse_utc(sig.as_of_utc) > bar_dt:
                raise ValueError(
                    f"Lookahead detected in signal {sig.signal_id}: {sig.as_of_utc} > {snapshot.bar_timestamp_utc}"
                )

        router_snap = snapshot.to_router_snapshot()
        router_port = portfolio.to_router_portfolio_state()
        engine_sigs = _safe_to_engine_signals(candidates)
        try:
            router_decision = self.router.route(
                router_snap,
                engine_sigs,
                router_port,
                entry_price=entry_price,
            )
        except Exception as exc:
            from backend.signals.adaptive_router import MarketRegime, RouterDecision
            router_decision = RouterDecision(
                approved=False,
                symbol=snapshot.symbol,
                regime=MarketRegime.NO_TRADE_TOXIC,
                rejection_reason=f"router_error:{exc}",
            )

        zbr_sigs = [s for s in candidates if _engine_matches(s.engine, EngineId.INTRADAY_ZBR)]
        tf_sigs = [s for s in candidates if _engine_matches(s.engine, EngineId.TREND_FOLLOWING)]
        mb_sigs = [s for s in candidates if _engine_matches(s.engine, EngineId.MOMENTUM_BREAKOUT)]
        tr_sigs = [s for s in candidates if _engine_matches(s.engine, EngineId.TREND_REVERSAL)]
        smc_sigs = [s for s in candidates if _engine_matches(s.engine, "smc_ict")]
        scalp_sigs = [s for s in candidates if _engine_matches(s.engine, EngineId.SCALPING)]

        blocked = snapshot.macro_blocked or snapshot.news_blocked
        results: dict[str, dict[str, Any]] = {}

        for model_name in SHADOW_LAB_MODELS:
            approved = False
            reason = "no_signal"
            lots_by_account: dict[str, float] = {}

            if model_name == "Champion":
                approved = bool(zbr_sigs) and not blocked
                reason = "champion_zbr" if approved else ("blocked" if blocked else "no_zbr_signal")
            elif model_name == "P_Core3+P7":
                approved = (snapshot.symbol in _CORE3_SYMBOLS) and router_decision.approved
                reason = "p_core3_p7_approved" if approved else (router_decision.rejection_reason or "outside_core3")
            elif model_name == "V21_Calibrated_NoRAG":
                if snapshot.symbol not in _CORE3_SYMBOLS:
                    approved = False
                    reason = "outside_core3"
                elif router_decision.approved and router_decision.selected_engine is not None:
                    sl_price = (
                        entry_price - router_decision.sl_distance
                        if router_decision.direction == "LONG"
                        else entry_price + router_decision.sl_distance
                    )
                    top_score = max(
                        (s.score for s in candidates if _engine_matches(s.engine, router_decision.selected_engine)),
                        default=75.0,
                    )
                    for acct_bal in self.config.virtual_accounts_usd:
                        sz = self.acm.compute_position_size(
                            CapitalState(equity=acct_bal),
                            spec,
                            entry_price,
                            sl_price,
                            setup_score=top_score,
                            strategy=router_decision.selected_engine.value,
                            regime=router_decision.regime.value,
                        )
                        lots_by_account[f"${int(acct_bal)}"] = sz.lots if sz.allowed else 0.0
                    approved = any(v > 0 for v in lots_by_account.values())
                    reason = "v21_calibrated_sized" if approved else "acm_rejected"
                else:
                    approved = False
                    reason = router_decision.rejection_reason or "router_rejected"
            elif model_name == "V3_Unified_System":
                if blocked:
                    approved = False
                    reason = "macro_or_news_blocked"
                elif router_decision.approved and mtf_alignment_score >= 0.5:
                    sl_price = (
                        entry_price - router_decision.sl_distance
                        if router_decision.direction == "LONG"
                        else entry_price + router_decision.sl_distance
                    )
                    top_score = max(
                        (s.score for s in candidates if router_decision.selected_engine and _engine_matches(s.engine, router_decision.selected_engine)),
                        default=75.0,
                    )
                    for acct_bal in self.config.virtual_accounts_usd:
                        sz = self.acm.compute_position_size(
                            CapitalState(equity=acct_bal),
                            spec,
                            entry_price,
                            sl_price,
                            setup_score=top_score,
                            strategy=router_decision.selected_engine.value if router_decision.selected_engine else "v3",
                            regime=router_decision.regime.value,
                        )
                        lots_by_account[f"${int(acct_bal)}"] = sz.lots if sz.allowed else 0.0
                    approved = any(v > 0 for v in lots_by_account.values())
                    reason = f"v3_unified_{liquidity_bias.lower()}" if approved else "acm_rejected"
                else:
                    approved = False
                    reason = "low_mtf_alignment" if router_decision.approved else (router_decision.rejection_reason or "router_rejected")
            elif model_name == "TF":
                approved = bool(tf_sigs) and not blocked
                reason = "tf_signal" if approved else "no_tf_signal"
            elif model_name == "MB":
                approved = bool(mb_sigs) and not blocked
                reason = "mb_signal" if approved else "no_mb_signal"
            elif model_name == "TR":
                approved = bool(tr_sigs) and not blocked
                reason = "tr_signal" if approved else "no_tr_signal"
            elif model_name == "SMC/ICT":
                approved = bool(smc_sigs) and not blocked
                reason = "smc_ict_signal" if approved else "no_smc_ict_signal"
            elif model_name == "Scalping":
                approved = bool(scalp_sigs) and not blocked
                reason = "scalping_signal" if approved else "no_scalping_signal"

            m = self.models[model_name]
            m.signals_seen += 1
            if approved:
                m.approved_entries += 1
            else:
                m.vetoed_entries += 1

            results[model_name] = {
                "shadow_only": True,
                "orders_sent": 0,
                "zero_credentials": True,
                "approved": approved,
                "reason": reason,
                "lots_by_account": lots_by_account,
                "rag_observed_only": rag_would_veto,
                "ml_prob_observed_only": ml_prob,
            }

        self._last_bar_by_symbol[snapshot.symbol] = bar_dt
        return results

    def record_trade_outcome(
        self,
        model_name: str,
        pnl_r: float,
        *,
        risk_pct: float = 0.01,
    ) -> None:
        """Record a virtual trade outcome across all virtual accounts ($50, $100, $500)."""
        if model_name not in self.models:
            raise KeyError(f"Unknown ShadowLab model: {model_name!r}")
        for acct in self.models[model_name].accounts.values():
            acct.record_outcome(pnl_r, risk_pct=risk_pct)

    def summary(self) -> dict[str, Any]:
        """Return full ShadowLab comparison metrics across models and virtual accounts."""
        models_out: dict[str, Any] = {}
        for name, comp in self.models.items():
            models_out[name] = {
                "signals_seen": comp.signals_seen,
                "approved_entries": comp.approved_entries,
                "vetoed_entries": comp.vetoed_entries,
                "orders_sent": comp.orders_sent,
                "accounts": {
                    label: {
                        "initial_balance_usd": acct.initial_balance_usd,
                        "equity_usd": acct.equity_usd,
                        "realized_r": acct.realized_r,
                        "realized_pnl_usd": acct.realized_pnl_usd,
                        "max_drawdown_pct": acct.max_drawdown_pct,
                        "trades_count": acct.trades_count,
                        "win_rate": round(acct.win_rate, 4),
                        "expectancy_r": round(acct.expectancy_r, 4),
                        "orders_sent": acct.orders_sent,
                    }
                    for label, acct in comp.accounts.items()
                },
            }
        return {
            "shadow_only": True,
            "zero_credentials": self.config.zero_credentials,
            "orders_sent": self.orders_sent,
            "v21_freeze_timestamp_utc": self.config.v21_freeze_timestamp_utc,
            "v3_freeze_timestamp_utc": self.config.v3_freeze_timestamp_utc,
            "virtual_accounts_usd": [float(a) for a in self.config.virtual_accounts_usd],
            "models": models_out,
        }

