"""Master coordination & lifecycle evaluation for price-action setups."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional, Union

import numpy as np
import pandas as pd

from backend.signals.institutional_tracker import InstitutionalSetup
from backend.signals.institutional_price_action_models import (
    DIRECTION_BUY,
    DIRECTION_SELL,
    SETUP_TYPE_EQUILIBRIUM_50,
    SETUP_TYPE_HAMMER_M5_FVG,
    STATE_INVALIDATED,
    STATE_TRIGGER_CONFIRMED,
    STATE_WAITING_RETEST,
    SetupLifecycleState,
    SetupType,
    calculate_50_equilibrium,
    calculate_atr,
    extract_candle_ohlc,
    parse_timestamp_to_seconds,
)

from backend.signals.institutional_price_action_hammer import (
    detect_setup_1_hammer_fvg,
    update_setup_1_state,
)
from backend.signals.institutional_price_action_equilibrium import (
    detect_setup_2_equilibrium_50,
    update_setup_2_state,
)

# ============================================================================
# MASTER COORDINATION & LIFECYCLE EVALUATION
# ============================================================================

def evaluate_price_action_setup(
    setup: InstitutionalSetup,
    m5_candle: Union[dict, pd.Series],
) -> InstitutionalSetup:
    """Dispatches lifecycle update to the appropriate setup logic."""
    if setup.setup_type == SETUP_TYPE_HAMMER_M5_FVG:
        return update_setup_1_state(setup, m5_candle)
    elif setup.setup_type == SETUP_TYPE_EQUILIBRIUM_50:
        return update_setup_2_state(setup, m5_candle)
    return setup


def detect_price_action_setups(
    df_h1: pd.DataFrame,
    df_m5: pd.DataFrame,
    symbol: str = "XRP/USDT",
    spread: float = 0.0,
) -> list[InstitutionalSetup]:
    """
    Scans H1 and M5 market DataFrames for both Setup 1 (Hammer + M5 FVG)
    and Setup 2 (Institutional Candle 50% Equilibrium).
    Returns all valid active setups.
    """
    setups: list[InstitutionalSetup] = []

    s1 = detect_setup_1_hammer_fvg(df_h1, df_m5, symbol=symbol, spread=spread)
    if s1 is not None:
        setups.append(s1)

    s2 = detect_setup_2_equilibrium_50(df_h1, df_m5, symbol=symbol, spread=spread)
    if s2 is not None:
        setups.append(s2)

    return setups

__all__ = [
    "evaluate_price_action_setup",
    "detect_price_action_setups",
]
