"""Gestor adaptativo de posiciones v3 (estado, decisiones overnight, perfiles)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import pandas as pd

from backend.signals.adaptive_router import (
    ENGINE_EXIT_PROFILES,
    EngineId,
    ExitProfile,
)
from backend.v3.intelligence_mtf import (
    _ensure_indicators,
    filter_closed_candles,
)


@dataclass
class ManagedPositionState:
    position_id: str
    symbol: str
    side: str  # LONG | SHORT
    engine_id: EngineId
    entry_price: float
    initial_stop_loss: float
    current_stop_loss: float
    take_profit: float
    trailing_mode: str = "ATR"  # ATR | CHANDELIER | STRUCTURAL_M15 | STRUCTURAL_H1
    be_armed: bool = False
    partial_taken: bool = False
    runner_active: bool = False
    remaining_size_fraction: float = 1.0
    highest_high: float = 0.0
    lowest_low: float = float("inf")
    bars_open: int = 0
    closed: bool = False
    exit_reason: str = ""
    realized_r: float = 0.0

    def __post_init__(self) -> None:
        if self.highest_high == 0.0:
            self.highest_high = self.entry_price
        if self.lowest_low == float("inf"):
            self.lowest_low = self.entry_price


@dataclass(frozen=True)
class OvernightDecision:
    action: str  # HOLD_OVERNIGHT | TIGHTEN_TO_BE | CLOSE_BEFORE_ROLLOVER
    reason: str
    is_protected: bool


class AdaptivePositionManager:
    """Manages and compares adaptive exits: structural SL, R-based BE, trailing, partial+runner, overnight."""

    def __init__(
        self,
        *,
        partial_close_fraction: float = 0.5,
        chandelier_atr_mult: float = 2.5,
        be_buffer_r: float = 0.05,
    ) -> None:
        self.partial_close_fraction = partial_close_fraction
        self.chandelier_atr_mult = chandelier_atr_mult
        self.be_buffer_r = be_buffer_r

    @staticmethod
    def get_exit_profile(engine_id: EngineId) -> ExitProfile:
        return ENGINE_EXIT_PROFILES[engine_id]

    @staticmethod
    def compute_structural_sl(
        side: str,
        entry_price: float,
        swing_level: float,
        atr: float,
        *,
        buffer_atr_mult: float = 0.25,
    ) -> float:
        buffer = max(0.0, atr * buffer_atr_mult)
        if side.upper() == "LONG":
            return min(entry_price * 0.999, swing_level - buffer)
        return max(entry_price * 1.001, swing_level + buffer)

    @staticmethod
    def compute_adaptive_tp(
        side: str,
        entry_price: float,
        stop_loss: float,
        engine_id: EngineId,
        *,
        volatility_regime: str = "NORMAL",
    ) -> float:
        profile = ENGINE_EXIT_PROFILES[engine_id]
        risk = abs(entry_price - stop_loss)
        mult = profile.tp_rr
        if volatility_regime == "EXPANSION":
            mult *= 1.15
        elif volatility_regime == "COMPRESSION":
            mult *= 0.85
        return entry_price + risk * mult if side.upper() == "LONG" else entry_price - risk * mult

    def step_position(
        self,
        pos: ManagedPositionState,
        *,
        high: float,
        low: float,
        close: float,
        atr: float,
        structural_m15_level: float | None = None,
        structural_h1_level: float | None = None,
    ) -> ManagedPositionState:
        """Advance position management by one closed bar."""
        if pos.closed:
            return pos

        profile = self.get_exit_profile(pos.engine_id)
        risk = max(abs(pos.entry_price - pos.initial_stop_loss), 1e-9)
        pos.bars_open += 1
        pos.highest_high = max(pos.highest_high, float(high))
        pos.lowest_low = min(pos.lowest_low, float(low))

        is_long = pos.side.upper() == "LONG"

        # 1. Check stop-loss or take-profit hit on this bar (SL checked first conservatively)
        if is_long and float(low) <= pos.current_stop_loss:
            r_exit = (pos.current_stop_loss - pos.entry_price) / risk
            pos.realized_r += round(r_exit * pos.remaining_size_fraction, 4)
            pos.remaining_size_fraction = 0.0
            pos.closed = True
            pos.exit_reason = "STOP_LOSS_OR_TRAIL"
            return pos
        if not is_long and float(high) >= pos.current_stop_loss:
            r_exit = (pos.entry_price - pos.current_stop_loss) / risk
            pos.realized_r += round(r_exit * pos.remaining_size_fraction, 4)
            pos.remaining_size_fraction = 0.0
            pos.closed = True
            pos.exit_reason = "STOP_LOSS_OR_TRAIL"
            return pos

        if is_long and float(high) >= pos.take_profit:
            r_tp = (pos.take_profit - pos.entry_price) / risk
            pos.realized_r += round(r_tp * pos.remaining_size_fraction, 4)
            pos.remaining_size_fraction = 0.0
            pos.closed = True
            pos.exit_reason = "TAKE_PROFIT"
            return pos
        if not is_long and float(low) <= pos.take_profit:
            r_tp = (pos.entry_price - pos.take_profit) / risk
            pos.realized_r += round(r_tp * pos.remaining_size_fraction, 4)
            pos.remaining_size_fraction = 0.0
            pos.closed = True
            pos.exit_reason = "TAKE_PROFIT"
            return pos

        current_r = (
            (pos.highest_high - pos.entry_price) / risk
            if is_long
            else (pos.entry_price - pos.lowest_low) / risk
        )

        # 2. R-based Breakeven
        if not pos.be_armed and profile.be_trigger_r > 0 and current_r >= profile.be_trigger_r:
            be_price = (
                pos.entry_price + risk * self.be_buffer_r
                if is_long
                else pos.entry_price - risk * self.be_buffer_r
            )
            if (is_long and be_price > pos.current_stop_loss) or (
                not is_long and be_price < pos.current_stop_loss
            ):
                pos.current_stop_loss = be_price
            pos.be_armed = True

        # 3. Partial + Runner
        if not pos.partial_taken and profile.partial_r > 0 and current_r >= profile.partial_r:
            closed_frac = min(self.partial_close_fraction, pos.remaining_size_fraction)
            pos.realized_r += round(profile.partial_r * closed_frac, 4)
            pos.remaining_size_fraction = round(pos.remaining_size_fraction - closed_frac, 4)
            pos.partial_taken = True
            pos.runner_active = pos.remaining_size_fraction > 0

        # 4. Trailing Stop (ATR, Chandelier, Structural M15/H1)
        if pos.be_armed or pos.runner_active:
            candidate_sl: float | None = None
            mode = pos.trailing_mode.upper()
            if mode == "ATR" and profile.trail_atr_mult > 0 and atr > 0:
                candidate_sl = (
                    float(close) - atr * profile.trail_atr_mult
                    if is_long
                    else float(close) + atr * profile.trail_atr_mult
                )
            elif mode == "CHANDELIER" and atr > 0:
                mult = profile.trail_atr_mult or self.chandelier_atr_mult
                candidate_sl = (
                    pos.highest_high - atr * mult
                    if is_long
                    else pos.lowest_low + atr * mult
                )
            elif mode == "STRUCTURAL_M15" and structural_m15_level is not None:
                candidate_sl = structural_m15_level
            elif mode == "STRUCTURAL_H1" and structural_h1_level is not None:
                candidate_sl = structural_h1_level

            if candidate_sl is not None:
                if is_long and candidate_sl > pos.current_stop_loss and candidate_sl < float(close):
                    pos.current_stop_loss = candidate_sl
                elif not is_long and candidate_sl < pos.current_stop_loss and candidate_sl > float(close):
                    pos.current_stop_loss = candidate_sl

        return pos

    def evaluate_overnight_continuity(
        self,
        pos: ManagedPositionState,
        *,
        htf_bias: str,
        current_utc_hour: int,
        rollover_hours_utc: Sequence[int] = (21, 22),
        swap_cost_r: float = 0.05,
        gap_risk_high: bool = False,
    ) -> OvernightDecision:
        """Decide whether to hold overnight, tighten to BE, or close before rollover."""
        is_protected = pos.be_armed or (
            pos.side.upper() == "LONG" and pos.current_stop_loss >= pos.entry_price
        ) or (
            pos.side.upper() == "SHORT" and pos.current_stop_loss <= pos.entry_price
        )
        aligned_htf = (
            (pos.side.upper() == "LONG" and htf_bias == "BULLISH")
            or (pos.side.upper() == "SHORT" and htf_bias == "BEARISH")
        )
        in_rollover = current_utc_hour in set(rollover_hours_utc)

        if pos.engine_id == EngineId.SCALPING and in_rollover:
            return OvernightDecision("CLOSE_BEFORE_ROLLOVER", "scalping_no_overnight", is_protected)
        if gap_risk_high and not is_protected:
            return OvernightDecision("CLOSE_BEFORE_ROLLOVER", "unprotected_high_gap_risk", is_protected)
        if swap_cost_r > 0.25 and not aligned_htf:
            return OvernightDecision("CLOSE_BEFORE_ROLLOVER", "high_swap_misaligned_htf", is_protected)
        if in_rollover and not is_protected and aligned_htf:
            return OvernightDecision("TIGHTEN_TO_BE", "rollover_aligned_tighten_protection", is_protected)
        if is_protected and aligned_htf:
            return OvernightDecision("HOLD_OVERNIGHT", "protected_htf_aligned", is_protected)
        return OvernightDecision("CLOSE_BEFORE_ROLLOVER", "default_unprotected_rollover", is_protected)

    def compare_exit_policies(
        self,
        *,
        symbol: str,
        side: str,
        engine_id: EngineId,
        entry_price: float,
        initial_stop_loss: float,
        take_profit: float,
        bars: pd.DataFrame,
        trailing_modes: Sequence[str] = ("ATR", "CHANDELIER", "STRUCTURAL_M15", "STRUCTURAL_H1"),
    ) -> dict[str, dict[str, Any]]:
        """Replay closed bars across multiple trailing modes to compare realized R."""
        closed = filter_closed_candles(bars)
        df = _ensure_indicators(closed)
        results: dict[str, dict[str, Any]] = {}

        for mode in trailing_modes:
            pos = ManagedPositionState(
                position_id=f"cmp-{mode}",
                symbol=symbol,
                side=side,
                engine_id=engine_id,
                entry_price=entry_price,
                initial_stop_loss=initial_stop_loss,
                current_stop_loss=initial_stop_loss,
                take_profit=take_profit,
                trailing_mode=mode,
            )
            for idx in range(len(df)):
                row = df.iloc[idx]
                struct_lvl = float(df["low"].iloc[max(0, idx - 5) : idx + 1].min()) if side.upper() == "LONG" else float(df["high"].iloc[max(0, idx - 5) : idx + 1].max())
                self.step_position(
                    pos,
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    atr=float(row.get("atr_14", 0.0)),
                    structural_m15_level=struct_lvl,
                    structural_h1_level=struct_lvl,
                )
                if pos.closed:
                    break
            results[mode] = {
                "realized_r": round(pos.realized_r, 4),
                "closed": pos.closed,
                "exit_reason": pos.exit_reason,
                "be_armed": pos.be_armed,
                "partial_taken": pos.partial_taken,
                "bars_open": pos.bars_open,
            }
        return results
