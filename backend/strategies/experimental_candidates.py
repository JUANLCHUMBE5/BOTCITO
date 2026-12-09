"""Experimental candidate strategies (Fase 4) and 7-market profiles (Fase 5).

Isolated from Champion; evaluates BUY / SELL / WAIT deterministically.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence


@dataclass(frozen=True)
class StrategySignal:
    strategy: str
    direction: str  # "BUY" | "SELL" | "WAIT"
    reason: str
    knowledge_refs: tuple[str, ...]


def compute_efficiency_ratio(closes: Sequence[float], period: int = 10) -> float:
    """Kaufman Efficiency Ratio in [0.0, 1.0]."""
    if len(closes) <= period or period <= 0:
        return 0.0
    window = closes[-(period + 1) :]
    net_change = abs(float(window[-1]) - float(window[0]))
    volatility = sum(abs(float(window[i]) - float(window[i - 1])) for i in range(1, len(window)))
    if volatility <= 1e-12:
        return 0.0
    return min(1.0, net_change / volatility)


def eval_zone_bos_retest_er(
    *,
    bos_direction: str,
    retest_confirmed: bool,
    closes: Sequence[float],
    min_er: float = 0.35,
) -> StrategySignal:
    """Zone BOS Retest + Kaufman Efficiency Ratio / Chop Filter."""
    er = compute_efficiency_ratio(closes, period=min(10, max(2, len(closes) - 1)))
    if er < min_er:
        return StrategySignal("zone_bos_retest_er", "WAIT", f"chop_filter_er={er:.2f}<{min_er:.2f}", ("sensei_profe", "perry_kaufman"))
    if not retest_confirmed:
        return StrategySignal("zone_bos_retest_er", "WAIT", "retest_not_confirmed", ("sensei_profe", "perry_kaufman"))
    d = bos_direction.upper()
    if d in {"BUY", "LONG"}:
        return StrategySignal("zone_bos_retest_er", "BUY", f"bos_retest_er={er:.2f}", ("sensei_profe", "perry_kaufman"))
    if d in {"SELL", "SHORT"}:
        return StrategySignal("zone_bos_retest_er", "SELL", f"bos_retest_er={er:.2f}", ("sensei_profe", "perry_kaufman"))
    return StrategySignal("zone_bos_retest_er", "WAIT", "no_bos_direction", ("sensei_profe", "perry_kaufman"))


def eval_orb_retest(*, price: float, or_high: float, or_low: float, retest_ok: bool) -> StrategySignal:
    """Opening Range Breakout + Retest (Larry Williams)."""
    if not retest_ok or or_high <= or_low:
        return StrategySignal("orb_retest", "WAIT", "no_orb_retest", ("larry_williams",))
    if price > or_high:
        return StrategySignal("orb_retest", "BUY", "orb_breakout_long", ("larry_williams",))
    if price < or_low:
        return StrategySignal("orb_retest", "SELL", "orb_breakout_short", ("larry_williams",))
    return StrategySignal("orb_retest", "WAIT", "inside_opening_range", ("larry_williams",))


def eval_liquidity_sweep_reversal(*, swept_side: str, displacement_confirmed: bool) -> StrategySignal:
    """Liquidity Sweep Reversal (ICT / Wyckoff)."""
    if not displacement_confirmed:
        return StrategySignal("liquidity_sweep_reversal", "WAIT", "no_displacement", ("ict", "richard_wyckoff"))
    s = swept_side.upper()
    if s == "SSL":
        return StrategySignal("liquidity_sweep_reversal", "BUY", "ssl_sweep_reversal", ("ict", "richard_wyckoff"))
    if s == "BSL":
        return StrategySignal("liquidity_sweep_reversal", "SELL", "bsl_sweep_reversal", ("ict", "richard_wyckoff"))
    return StrategySignal("liquidity_sweep_reversal", "WAIT", "no_sweep", ("ict", "richard_wyckoff"))


def eval_volatility_squeeze_expansion(*, squeeze_active: bool, close: float, upper_band: float, lower_band: float) -> StrategySignal:
    """Volatility Squeeze + Expansion (John Bollinger)."""
    if not squeeze_active:
        return StrategySignal("volatility_squeeze_expansion", "WAIT", "no_squeeze", ("john_bollinger",))
    if close > upper_band:
        return StrategySignal("volatility_squeeze_expansion", "BUY", "squeeze_breakout_up", ("john_bollinger",))
    if close < lower_band:
        return StrategySignal("volatility_squeeze_expansion", "SELL", "squeeze_breakout_down", ("john_bollinger",))
    return StrategySignal("volatility_squeeze_expansion", "WAIT", "inside_bands", ("john_bollinger",))


def eval_mean_reversion_zscore(*, zscore: float, adx: float, max_adx: float = 22.0, entry_z: float = 2.0) -> StrategySignal:
    """Mean Reversion Z-score (Ernest Chan)."""
    if adx > max_adx:
        return StrategySignal("mean_reversion_zscore", "WAIT", f"trending_adx={adx:.1f}", ("ernest_chan",))
    if zscore <= -entry_z:
        return StrategySignal("mean_reversion_zscore", "BUY", f"zscore={zscore:.2f}", ("ernest_chan",))
    if zscore >= entry_z:
        return StrategySignal("mean_reversion_zscore", "SELL", f"zscore={zscore:.2f}", ("ernest_chan",))
    return StrategySignal("mean_reversion_zscore", "WAIT", "zscore_neutral", ("ernest_chan",))


def eval_trend_pullback_adx(*, trend_dir: str, adx: float, pullback_to_ema20: bool, min_adx: float = 25.0) -> StrategySignal:
    """Trend Pullback (Linda Bradford Raschke Holy Grail + Wilder ADX)."""
    if adx < min_adx or not pullback_to_ema20:
        return StrategySignal("trend_pullback_adx", "WAIT", "adx_or_pullback_missing", ("linda_raschke", "j_welles_wilder"))
    d = trend_dir.upper()
    if d in {"BUY", "LONG", "BULL"}:
        return StrategySignal("trend_pullback_adx", "BUY", "holy_grail_pullback_long", ("linda_raschke", "j_welles_wilder"))
    if d in {"SELL", "SHORT", "BEAR"}:
        return StrategySignal("trend_pullback_adx", "SELL", "holy_grail_pullback_short", ("linda_raschke", "j_welles_wilder"))
    return StrategySignal("trend_pullback_adx", "WAIT", "no_trend_dir", ("linda_raschke", "j_welles_wilder"))


MARKET_PROFILES: dict[str, dict[str, Any]] = {
    "XAUUSDm": {
        "family": "gold",
        "preferred_lima_slots": ("Madrugada", "Mañana", "Tarde"),
        "strategies": ("zone_bos_retest_er", "liquidity_sweep_reversal", "trend_pullback_adx"),
        "min_er": 0.35,
        "min_adx": 22.0,
    },
    "USTECm": {
        "family": "indices",
        "preferred_lima_slots": ("Mañana", "Tarde"),
        "strategies": ("orb_retest", "trend_pullback_adx", "volatility_squeeze_expansion"),
        "min_er": 0.38,
        "min_adx": 25.0,
    },
    "US500m": {
        "family": "indices",
        "preferred_lima_slots": ("Mañana", "Tarde"),
        "strategies": ("orb_retest", "zone_bos_retest_er", "trend_pullback_adx"),
        "min_er": 0.38,
        "min_adx": 24.0,
    },
    "US30m": {
        "family": "indices",
        "preferred_lima_slots": ("Mañana", "Tarde"),
        "strategies": ("orb_retest", "trend_pullback_adx", "zone_bos_retest_er"),
        "min_er": 0.36,
        "min_adx": 24.0,
    },
    "EURUSDm": {
        "family": "forex",
        "preferred_lima_slots": ("Madrugada", "Mañana"),
        "strategies": ("liquidity_sweep_reversal", "mean_reversion_zscore", "zone_bos_retest_er"),
        "min_er": 0.32,
        "min_adx": 20.0,
    },
    "EURJPYm": {
        "family": "forex",
        "preferred_lima_slots": ("Madrugada", "Mañana", "Noche"),
        "strategies": ("trend_pullback_adx", "liquidity_sweep_reversal", "zone_bos_retest_er"),
        "min_er": 0.34,
        "min_adx": 22.0,
    },
    "BTCUSDTm": {
        "family": "crypto",
        "preferred_lima_slots": ("Madrugada", "Mañana", "Tarde", "Noche"),
        "strategies": ("volatility_squeeze_expansion", "trend_pullback_adx", "liquidity_sweep_reversal"),
        "min_er": 0.35,
        "min_adx": 23.0,
    },
}
