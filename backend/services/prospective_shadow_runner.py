"""Prospective Shadow Runner (Phase 3) for BOTXRP V2.1 — strictly zero MT5 orders."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from backend.risk.adaptive_capital import AdaptiveCapitalConfig, AdaptiveCapitalManager, CapitalState, SymbolSpec
from backend.signals.adaptive_router import AdaptiveStrategyRouter, EngineId, EngineSignal, MarketSnapshot, PortfolioState


PROSPECTIVE_MODELS: tuple[str, ...] = (
    "Champion",
    "P_Core3_P7",
    "V21_Calibrated_NoRAG",
    "Trend_Following",
    "Adaptive_Strategy_Router",
    "Adaptive_Capital_Manager_Calibrated",
)


@dataclass(frozen=True)
class ProspectiveShadowConfig:
    """Parámetros congelados de Shadow Prospectivo (sin órdenes ni promoción automática de RAG/ML)."""

    freeze_timestamp_utc: str = "2026-12-04T18:55:00Z"
    shadow_only: bool = True
    rag_authority_enabled: bool = False
    ml_authority_enabled: bool = False
    virtual_accounts_usd: tuple[float, ...] = (50.0, 100.0)


@dataclass
class ProspectiveModelMetrics:
    name: str
    signals_seen: int = 0
    approved_entries: int = 0
    vetoed_entries: int = 0
    rag_observations: int = 0
    ml_observations: int = 0
    runners_ge_2h: int = 0
    realized_r: float = 0.0
    peak_r: float = 0.0
    max_drawdown_r: float = 0.0
    veto_reasons: dict[str, int] = field(default_factory=dict)


class ProspectiveShadowRunner:
    """
    Evalúa en paralelo las 6 configuraciones sobre datos nuevos posteriores a la congelación,
    sin enviar órdenes y manteniendo RAG 24D y ML v4 en observación pasiva.
    """

    def __init__(self, config: ProspectiveShadowConfig | None = None) -> None:
        self.config = config or ProspectiveShadowConfig()
        if not self.config.shadow_only:
            raise ValueError("ProspectiveShadowRunner solo puede operar con shadow_only=True")
        self.router_full = AdaptiveStrategyRouter(strict_sessions=True)
        self.acm = AdaptiveCapitalManager(AdaptiveCapitalConfig(enforce_recovery_risk_cap=True))
        self.metrics: dict[str, ProspectiveModelMetrics] = {
            name: ProspectiveModelMetrics(name=name) for name in PROSPECTIVE_MODELS
        }
        self._freeze_dt = self._parse_utc(self.config.freeze_timestamp_utc)
        self._last_bar_by_symbol: dict[str, datetime] = {}

    @staticmethod
    def _parse_utc(ts: str) -> datetime:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)

    def evaluate_bar(
        self,
        snapshot: MarketSnapshot,
        candidates: Sequence[EngineSignal],
        portfolio: PortfolioState,
        *,
        entry_price: float,
        spec: SymbolSpec,
        capital_state: CapitalState,
        rag_would_veto: bool = False,
        ml_prob: float | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Evalúa un evento nuevo (>= freeze_timestamp_utc) en los 6 modelos sin enviar órdenes."""
        if not snapshot.bar_timestamp_utc:
            raise ValueError("snapshot.bar_timestamp_utc requerido para causalidad prospectiva")
        bar_dt = self._parse_utc(snapshot.bar_timestamp_utc)
        if bar_dt < self._freeze_dt:
            raise ValueError(
                f"Dato anterior a la fecha de congelación ({snapshot.bar_timestamp_utc} < {self.config.freeze_timestamp_utc})"
            )
        prev_dt = self._last_bar_by_symbol.get(snapshot.symbol)
        if prev_dt is not None and bar_dt <= prev_dt:
            raise ValueError(f"Barra duplicada o fuera de orden para {snapshot.symbol}: {bar_dt.isoformat()} <= {prev_dt.isoformat()}")
        for sig in candidates:
            if not sig.as_of_utc:
                raise ValueError("Señal candidata sin as_of_utc")
            if self._parse_utc(sig.as_of_utc) > bar_dt:
                raise ValueError(f"Lookahead en señal {sig.engine.value}: {sig.as_of_utc} > {snapshot.bar_timestamp_utc}")

        results: dict[str, dict[str, Any]] = {}
        decision = self.router_full.route(snapshot, candidates, portfolio, entry_price=entry_price)
        zbr_sigs = [c for c in candidates if c.engine == EngineId.INTRADAY_ZBR]
        tf_sigs = [c for c in candidates if c.engine == EngineId.TREND_FOLLOWING]

        for model_name in PROSPECTIVE_MODELS:
            approved = False
            reason = "no_signal"
            lots = 0.0

            if model_name == "Champion":
                approved = bool(zbr_sigs) and not snapshot.macro_blocked and not snapshot.news_blocked
                reason = "champion_zbr" if approved else "no_zbr_signal"
            elif model_name == "Trend_Following":
                approved = bool(tf_sigs) and not snapshot.macro_blocked and not snapshot.news_blocked
                reason = "tf_signal" if approved else "no_tf_signal"
            elif model_name == "Adaptive_Strategy_Router":
                approved = decision.approved
                reason = decision.selected_engine.value if approved and decision.selected_engine else decision.rejection_reason
            elif model_name == "P_Core3_P7":
                in_core3 = snapshot.symbol in {"USTECm", "XAUUSDm", "EURJPYm"}
                approved = in_core3 and decision.approved
                reason = "p_core3_approved" if approved else (decision.rejection_reason or "outside_core3")
            elif model_name in {"V21_Calibrated_NoRAG", "Adaptive_Capital_Manager_Calibrated"}:
                if model_name == "V21_Calibrated_NoRAG" and snapshot.symbol not in {"USTECm", "XAUUSDm", "EURJPYm"}:
                    approved = False
                    reason = "outside_core3"
                elif decision.approved and decision.selected_engine is not None:
                    sl_price = (
                        entry_price - decision.sl_distance
                        if decision.direction == "LONG"
                        else entry_price + decision.sl_distance
                    )
                    sz = self.acm.compute_position_size(
                        capital_state,
                        spec,
                        entry_price,
                        sl_price,
                        setup_score=max((c.score for c in candidates if c.engine == decision.selected_engine), default=75.0),
                        strategy=decision.selected_engine.value,
                        regime=decision.regime.value,
                    )
                    approved = sz.allowed
                    lots = sz.lots
                    reason = sz.reason if not sz.allowed else f"sized_{sz.lots:.2f}"
                else:
                    approved = False
                    reason = decision.rejection_reason

            results[model_name] = {
                "shadow_only": True,
                "order_sent": False,
                "approved": approved,
                "lots": lots,
                "reason": reason,
                "rag_observed_only": rag_would_veto,
                "ml_prob_observed_only": ml_prob,
            }

        for model_name, res in results.items():
            m = self.metrics[model_name]
            m.signals_seen += 1
            if rag_would_veto:
                m.rag_observations += 1
            if ml_prob is not None:
                m.ml_observations += 1
            if res["approved"]:
                m.approved_entries += 1
            else:
                m.vetoed_entries += 1
                m.veto_reasons[res["reason"]] = m.veto_reasons.get(res["reason"], 0) + 1
        self._last_bar_by_symbol[snapshot.symbol] = bar_dt
        return results

    def summary(self) -> dict[str, Any]:
        return {
            "shadow_only": True,
            "orders_sent": 0,
            "freeze_timestamp_utc": self.config.freeze_timestamp_utc,
            "rag_authority_enabled": False,
            "ml_authority_enabled": False,
            "models": {
                k: {
                    "signals_seen": v.signals_seen,
                    "approved_entries": v.approved_entries,
                    "vetoed_entries": v.vetoed_entries,
                    "rag_observations": v.rag_observations,
                    "ml_observations": v.ml_observations,
                    "veto_reasons": dict(v.veto_reasons),
                }
                for k, v in self.metrics.items()
            },
        }
