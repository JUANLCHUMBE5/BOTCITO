from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
import json
from pathlib import Path
from typing import Any, Iterable

from backend.risk.risk import SYMBOL_EXPOSURE_BUCKETS, get_exposure_keys, is_position_protected
from backend.storage.models import Position


class PortfolioActionType(str, Enum):
    HOLD = "HOLD"
    TIGHTEN_PROTECTION = "TIGHTEN_PROTECTION"
    TAKE_PARTIAL = "TAKE_PARTIAL"
    REDUCE_CORRELATION = "REDUCE_CORRELATION"
    BLOCK_NEW_ENTRIES = "BLOCK_NEW_ENTRIES"
    CONDITIONAL_CLOSE_ALL = "CONDITIONAL_CLOSE_ALL"


@dataclass(frozen=True)
class PortfolioPositionSnapshot:
    """Snapshot ligero de una posición abierta para evaluación de portafolio."""

    position_id: str
    symbol: str
    side: str
    quantity: float
    entry_price: float
    current_price: float
    stop_loss_price: float
    unrealized_pnl_usd: float
    breakeven_armed: bool = False
    favorable_peak_pnl_usd: float = 0.0
    atr_pct: float = 0.0
    initial_risk_usd: float = 0.0

    @property
    def is_protected(self) -> bool:
        if self.breakeven_armed:
            return True
        if self.stop_loss_price <= 0 or self.entry_price <= 0:
            return False
        if self.side.upper() == "LONG":
            return self.stop_loss_price >= self.entry_price
        if self.side.upper() == "SHORT":
            return self.stop_loss_price <= self.entry_price
        return False

    @property
    def exposure_keys(self) -> list[tuple[str, str]]:
        return get_exposure_keys(self.symbol, self.side)

    @classmethod
    def from_position(
        cls,
        position: Position,
        *,
        current_price: float,
        unrealized_pnl_usd: float,
        atr_pct: float = 0.0,
        initial_risk_usd: float = 0.0,
    ) -> "PortfolioPositionSnapshot":
        return cls(
            position_id=str(position.entry_order_id or position.id or position.symbol),
            symbol=position.symbol,
            side=position.side.upper(),
            quantity=float(position.quantity),
            entry_price=float(position.entry_price),
            current_price=float(current_price),
            stop_loss_price=float(position.stop_loss_price),
            unrealized_pnl_usd=float(unrealized_pnl_usd),
            breakeven_armed=bool(is_position_protected(position)),
            favorable_peak_pnl_usd=float(position.favorable_peak_pnl_usd or 0.0),
            atr_pct=float(atr_pct),
            initial_risk_usd=float(initial_risk_usd),
        )


@dataclass(frozen=True)
class PortfolioTrailingConfig:
    """Configuración del motor de trailing global de ganancia de sesión."""

    activation_usd: float = 35.0
    trailing_giveback_pct: float = 0.20
    adaptive_tiers: tuple[tuple[float, float], ...] = (
        (35.0, 0.25),
        (60.0, 0.20),
        (90.0, 0.15),
        (120.0, 0.12),
    )
    use_adaptive_tiers: bool = True
    confirmation_ticks: int = 2
    partial_trigger_usd: float = 75.0
    partial_close_ratio: float = 0.35
    tighten_drawdown_pct: float = 0.10
    max_cluster_positions: int = 2
    correlation_tighten_factor: float = 0.80
    block_entries_on_drawdown_pct: float = 0.12
    min_locked_floor_usd: float = 0.0


@dataclass
class PortfolioProfitState:
    """Estado persistente del máximo neto de sesión ajustado por flujos/parciales."""

    session_id: str
    realized_session_pnl_usd: float = 0.0
    unrealized_floating_pnl_usd: float = 0.0
    net_session_profit_usd: float = 0.0
    flow_adjusted_peak_usd: float = 0.0
    floating_peak_usd: float = 0.0
    trailing_floor_usd: float = 0.0
    armed: bool = False
    breach_streak: int = 0
    peak_updated_at_utc: str = ""
    last_updated_at_utc: str = ""
    last_partial_realized_delta_usd: float = 0.0
    partial_milestone_triggered_usd: float = 0.0


@dataclass(frozen=True)
class PortfolioAction:
    action: PortfolioActionType
    reason: str
    target_position_ids: tuple[str, ...] = ()
    close_ratio: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PortfolioEvaluation:
    state: PortfolioProfitState
    drawdown_from_peak_usd: float
    drawdown_from_peak_pct: float
    effective_trailing_pct: float
    unprotected_floating_usd: float
    dominant_cluster: tuple[str, str] | None
    dominant_cluster_count: int
    block_new_entries: bool
    actions: tuple[PortfolioAction, ...]


class GlobalProfitTrailingEngine:
    """
    Motor de trailing global sobre el beneficio neto de sesión ajustado por flujos/parciales:
        net_session_profit = realized_session_pnl + unrealized_floating_pnl

    Al medir el máximo sobre `net_session_profit` en lugar del flotante bruto, un cierre parcial
    que convierte flotante en realizado mantiene invariante `net_session_profit` y NO genera un
    falso drawdown.
    """

    def __init__(
        self,
        config: PortfolioTrailingConfig | None = None,
        *,
        session_id: str = "default",
        state_path: str | Path | None = None,
    ) -> None:
        self.config = config or PortfolioTrailingConfig()
        self.state_path = Path(state_path) if state_path is not None else None
        self.state = PortfolioProfitState(session_id=session_id)
        if self.state_path is not None and self.state_path.exists():
            self.load_state()

    def load_state(self) -> PortfolioProfitState:
        if self.state_path is None or not self.state_path.exists():
            return self.state
        payload = json.loads(self.state_path.read_text(encoding="utf-8"))
        if payload.get("session_id") == self.state.session_id:
            self.state = PortfolioProfitState(**payload)
        return self.state

    def save_state(self) -> None:
        if self.state_path is None:
            return
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.state_path.with_suffix(self.state_path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(asdict(self.state), indent=2), encoding="utf-8")
        tmp_path.replace(self.state_path)

    def reset_session(self, session_id: str) -> None:
        self.state = PortfolioProfitState(session_id=session_id)
        self.save_state()

    def effective_trailing_pct(
        self,
        peak_usd: float,
        *,
        dominant_cluster_count: int = 1,
        avg_atr_pct: float = 0.0,
    ) -> float:
        pct = self.config.trailing_giveback_pct
        if self.config.use_adaptive_tiers and self.config.adaptive_tiers:
            for threshold, tier_pct in sorted(self.config.adaptive_tiers, key=lambda item: item[0]):
                if peak_usd >= threshold:
                    pct = tier_pct
        if dominant_cluster_count > self.config.max_cluster_positions:
            pct *= self.config.correlation_tighten_factor
        # Ajuste suave por volatilidad intradía si está disponible
        if avg_atr_pct >= 0.004:
            pct = min(0.40, pct * 1.15)
        return max(0.03, min(0.50, pct))

    def update(
        self,
        *,
        realized_session_pnl_usd: float,
        unrealized_floating_pnl_usd: float,
        dominant_cluster_count: int = 1,
        avg_atr_pct: float = 0.0,
        now_utc: datetime | None = None,
    ) -> tuple[PortfolioProfitState, float, float, float, bool]:
        now_iso = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        had_prior_update = bool(self.state.last_updated_at_utc)
        prev_realized = self.state.realized_session_pnl_usd
        realized_delta = (realized_session_pnl_usd - prev_realized) if had_prior_update else 0.0

        net_session = float(realized_session_pnl_usd) + float(unrealized_floating_pnl_usd)
        self.state.realized_session_pnl_usd = float(realized_session_pnl_usd)
        self.state.unrealized_floating_pnl_usd = float(unrealized_floating_pnl_usd)
        self.state.net_session_profit_usd = net_session
        self.state.last_partial_realized_delta_usd = max(0.0, realized_delta)
        self.state.last_updated_at_utc = now_iso

        if unrealized_floating_pnl_usd > self.state.floating_peak_usd:
            self.state.floating_peak_usd = float(unrealized_floating_pnl_usd)

        if net_session > self.state.flow_adjusted_peak_usd:
            self.state.flow_adjusted_peak_usd = net_session
            self.state.peak_updated_at_utc = now_iso

        peak = self.state.flow_adjusted_peak_usd
        if peak >= self.config.activation_usd and self.config.activation_usd > 0:
            self.state.armed = True

        trail_pct = self.effective_trailing_pct(
            peak,
            dominant_cluster_count=dominant_cluster_count,
            avg_atr_pct=avg_atr_pct,
        )
        if self.state.armed:
            computed_floor = max(
                self.config.min_locked_floor_usd,
                peak * (1.0 - trail_pct),
            )
            # El piso de trailing nunca retrocede mientras la sesión sigue activa
            self.state.trailing_floor_usd = max(self.state.trailing_floor_usd, computed_floor)

        dd_usd = max(0.0, peak - net_session)
        dd_pct = (dd_usd / peak) if peak > 1e-9 else 0.0

        triggered = False
        if self.state.armed and net_session <= self.state.trailing_floor_usd:
            self.state.breach_streak += 1
            if self.state.breach_streak >= max(1, self.config.confirmation_ticks):
                triggered = True
        else:
            self.state.breach_streak = 0

        self.save_state()
        return self.state, dd_usd, dd_pct, trail_pct, triggered


class PortfolioProfitSupervisor:
    """
    Supervisor conjunto de ganancias del portafolio:
    coordina trailing global, detección de sobre-concentración por bucket correlacionado,
    toma de parciales, ajuste de protecciones, bloqueo de nuevas entradas y cierre condicionado.
    """

    def __init__(self, engine: GlobalProfitTrailingEngine | None = None) -> None:
        self.engine = engine or GlobalProfitTrailingEngine()

    @staticmethod
    def analyze_clusters(
        positions: Iterable[PortfolioPositionSnapshot],
    ) -> tuple[tuple[str, str] | None, int, dict[tuple[str, str], list[PortfolioPositionSnapshot]]]:
        bucket_members: dict[tuple[str, str], list[PortfolioPositionSnapshot]] = {}
        for pos in positions:
            for key in pos.exposure_keys:
                bucket_members.setdefault(key, []).append(pos)
        if not bucket_members:
            return None, 0, {}
        dominant_key = max(bucket_members, key=lambda k: len(bucket_members[k]))
        return dominant_key, len(bucket_members[dominant_key]), bucket_members

    def evaluate(
        self,
        positions: Iterable[PortfolioPositionSnapshot],
        *,
        realized_session_pnl_usd: float,
        now_utc: datetime | None = None,
    ) -> PortfolioEvaluation:
        pos_list = list(positions)
        total_floating = sum(p.unrealized_pnl_usd for p in pos_list)
        unprotected_floating = sum(
            max(0.0, p.unrealized_pnl_usd) for p in pos_list if not p.is_protected
        )
        avg_atr = (
            sum(p.atr_pct for p in pos_list) / len(pos_list)
            if pos_list else 0.0
        )
        dominant_cluster, dominant_count, bucket_members = self.analyze_clusters(pos_list)

        state, dd_usd, dd_pct, trail_pct, close_triggered = self.engine.update(
            realized_session_pnl_usd=realized_session_pnl_usd,
            unrealized_floating_pnl_usd=total_floating,
            dominant_cluster_count=dominant_count,
            avg_atr_pct=avg_atr,
            now_utc=now_utc,
        )
        cfg = self.engine.config
        actions: list[PortfolioAction] = []
        block_entries = False

        if close_triggered and pos_list:
            actions.append(
                PortfolioAction(
                    action=PortfolioActionType.CONDITIONAL_CLOSE_ALL,
                    reason=(
                        f"global_profit_trailing_breached: net={state.net_session_profit_usd:.2f} "
                        f"<= floor={state.trailing_floor_usd:.2f} (peak={state.flow_adjusted_peak_usd:.2f})"
                    ),
                    target_position_ids=tuple(p.position_id for p in pos_list),
                    close_ratio=1.0,
                    metadata={
                        "net_session_profit_usd": round(state.net_session_profit_usd, 2),
                        "flow_adjusted_peak_usd": round(state.flow_adjusted_peak_usd, 2),
                        "trailing_floor_usd": round(state.trailing_floor_usd, 2),
                    },
                )
            )
            block_entries = True

        # Bloqueo de nuevas entradas cuando el portafolio ya está en zona de retención o retroceso relevante
        if state.armed and dd_pct >= cfg.block_entries_on_drawdown_pct:
            block_entries = True
            actions.append(
                PortfolioAction(
                    action=PortfolioActionType.BLOCK_NEW_ENTRIES,
                    reason=(
                        f"portfolio_drawdown_guard: giveback={dd_pct*100:.1f}% "
                        f"desde pico={state.flow_adjusted_peak_usd:.2f}"
                    ),
                    metadata={"drawdown_pct": round(dd_pct, 4)},
                )
            )

        # Reducir correlación si un mismo bucket supera el límite configurado
        if (
            not close_triggered
            and dominant_cluster is not None
            and dominant_count > cfg.max_cluster_positions
        ):
            cluster_positions = sorted(
                bucket_members[dominant_cluster],
                key=lambda p: p.unrealized_pnl_usd,
            )
            excess = dominant_count - cfg.max_cluster_positions
            to_trim = tuple(p.position_id for p in cluster_positions[:excess])
            block_entries = True
            actions.append(
                PortfolioAction(
                    action=PortfolioActionType.REDUCE_CORRELATION,
                    reason=(
                        f"cluster_concentration_high: {dominant_cluster[0]} {dominant_cluster[1]} "
                        f"({dominant_count}/{cfg.max_cluster_positions})"
                    ),
                    target_position_ids=to_trim,
                    close_ratio=0.5,
                    metadata={"cluster": dominant_cluster, "count": dominant_count},
                )
            )

        # Ajustar protecciones (BE / SL) en posiciones desprotegidas con ganancia
        unprotected_winners = [
            p for p in pos_list if not p.is_protected and p.unrealized_pnl_usd > 0
        ]
        if (
            not close_triggered
            and unprotected_winners
            and (
                (state.armed and dd_pct >= cfg.tighten_drawdown_pct)
                or unprotected_floating >= cfg.activation_usd * 0.5
            )
        ):
            actions.append(
                PortfolioAction(
                    action=PortfolioActionType.TIGHTEN_PROTECTION,
                    reason=(
                        f"protect_unsecured_winners: {len(unprotected_winners)} posiciones sin BE "
                        f"con ${unprotected_floating:.2f} flotantes"
                    ),
                    target_position_ids=tuple(p.position_id for p in unprotected_winners),
                    metadata={"unprotected_floating_usd": round(unprotected_floating, 2)},
                )
            )

        # Parciales coordinados cuando el beneficio neto supera el umbral de parcialización (sin re-disparar en el mismo nivel)
        if (
            not close_triggered
            and state.armed
            and state.net_session_profit_usd >= max(cfg.partial_trigger_usd, state.partial_milestone_triggered_usd + 25.0)
            and state.last_partial_realized_delta_usd == 0.0
        ):
            top_winners = sorted(
                [p for p in pos_list if p.unrealized_pnl_usd > 0 and p.quantity >= 0.02],
                key=lambda p: p.unrealized_pnl_usd,
                reverse=True,
            )[:2]
            if top_winners:
                state.partial_milestone_triggered_usd = state.net_session_profit_usd
                self.engine.save_state()
                actions.append(
                    PortfolioAction(
                        action=PortfolioActionType.TAKE_PARTIAL,
                        reason=(
                            f"portfolio_partial_milestone: net={state.net_session_profit_usd:.2f} "
                            f">= {cfg.partial_trigger_usd:.2f}"
                        ),
                        target_position_ids=tuple(p.position_id for p in top_winners),
                        close_ratio=cfg.partial_close_ratio,
                    )
                )

        if not actions:
            actions.append(
                PortfolioAction(
                    action=PortfolioActionType.HOLD,
                    reason="portfolio_within_normal_envelope",
                )
            )

        return PortfolioEvaluation(
            state=state,
            drawdown_from_peak_usd=dd_usd,
            drawdown_from_peak_pct=dd_pct,
            effective_trailing_pct=trail_pct,
            unprotected_floating_usd=unprotected_floating,
            dominant_cluster=dominant_cluster,
            dominant_cluster_count=dominant_count,
            block_new_entries=block_entries,
            actions=tuple(actions),
        )
