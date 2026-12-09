import sys
import os
sys.path.insert(0, os.path.abspath("."))

import pandas as pd
import numpy as np

from backend.signals.institutional_price_action import (
    calculate_50_equilibrium,
    calculate_atr,
    is_h1_hammer_candle,
    detect_m5_microstructure,
    detect_setup_1_hammer_fvg,
    detect_setup_2_equilibrium_50,
    update_setup_1_state,
    update_setup_2_state,
    STATE_WAITING_RETEST,
    STATE_TRIGGER_CONFIRMED,
    STATE_INVALIDATED,
)
from backend.signals.institutional_volume import (
    calculate_fixed_range_volume_profile,
    detect_all_m15_volume_imbalances,
    detect_volume_profile_poc_setup,
)
from backend.signals.institutional_tracker import (
    InstitutionalSetupTracker,
    InstitutionalSetup,
)
from backend.services.position_evaluator import (
    evaluate_institutional_invalidation,
)
from backend.storage.models import Position

def test_equilibrium_math():
    print("--- 1. Testing 50% Equilibrium Math ---")
    h, l = 2.500000, 2.300000
    eq = calculate_50_equilibrium(h, l)
    assert eq == 2.400000, f"Expected 2.4, got {eq}"
    print(f"PASS: 50% Equilibrium for ({h}, {l}) = {eq}")

def test_volume_profile_and_poc():
    print("--- 2. Testing Volume Profile & POC Math ---")
    # Construct 10 candles with known volume concentration at price 2.50
    candles = [
        {"high": 2.10, "low": 2.00, "close": 2.05, "volume": 100},
        {"high": 2.20, "low": 2.10, "close": 2.15, "volume": 100},
        {"high": 2.35, "low": 2.25, "close": 2.30, "volume": 150},
        {"high": 2.55, "low": 2.45, "close": 2.50, "volume": 5000}, # Heavy volume concentration here
        {"high": 2.53, "low": 2.47, "close": 2.50, "volume": 4000}, # Heavy volume concentration here
        {"high": 2.70, "low": 2.60, "close": 2.65, "volume": 100},
        {"high": 2.90, "low": 2.80, "close": 2.85, "volume": 100},
        {"high": 3.00, "low": 2.90, "close": 2.95, "volume": 100},
    ]
    df = pd.DataFrame(candles)
    res = calculate_fixed_range_volume_profile(df, num_bins=20)
    print(f"Calculated POC: {res.poc}, Total Volume: {res.total_volume}, VAH: {res.vah}, VAL: {res.val}")
    # POC must be in [2.45, 2.55]
    assert 2.45 <= res.poc <= 2.55, f"POC {res.poc} outside expected cluster [2.45, 2.55]"
    # Bin with is_poc=True must have maximum volume
    poc_bins = [b for b in res.bins if b.is_poc]
    assert len(poc_bins) == 1, "Exactly one bin must be marked as POC"
    max_vol_bin = max(res.bins, key=lambda b: b.volume)
    assert poc_bins[0].price == max_vol_bin.price, "POC bin does not match maximum volume bin"
    print("PASS: Volume Profile binned distribution and POC peak detection verified!")

def test_fvg_calculation():
    print("--- 3. Testing FVG Bounds & Microstructure ---")
    # Microstructure:
    # Prior swing low at 2.00, sweep candle sweeps down to 1.95, then BOS candle closes at 2.20
    # Bullish FVG between candle 1 high (2.05) and candle 3 low (2.12)
    # ATR is approx 0.10
    m5_candles = [
        {"open": 2.04, "high": 2.06, "low": 2.00, "close": 2.02, "volume": 100}, # 0
        {"open": 2.02, "high": 2.04, "low": 2.01, "close": 2.03, "volume": 100}, # 1
        {"open": 2.03, "high": 2.05, "low": 1.95, "close": 2.01, "volume": 200}, # 2: Sweep low 1.95 (< 2.00)
        {"open": 2.01, "high": 2.05, "low": 2.00, "close": 2.04, "volume": 150}, # 3: c1 of FVG (high: 2.05)
        {"open": 2.04, "high": 2.20, "low": 2.04, "close": 2.18, "volume": 500}, # 4: c2 massive expansion (BOS > 2.06)
        {"open": 2.18, "high": 2.22, "low": 2.12, "close": 2.20, "volume": 300}, # 5: c3 (low: 2.12)
    ]
    df_m5 = pd.DataFrame(m5_candles)
    micro = detect_m5_microstructure(df_m5, direction="LONG", atr_m5=0.10)
    assert micro is not None, "Microstructure should be detected"
    assert micro["sweep_price"] == 1.95, f"Expected sweep 1.95, got {micro['sweep_price']}"
    assert micro["fvg_bottom"] == 2.05, f"Expected fvg_bottom 2.05, got {micro['fvg_bottom']}"
    assert micro["fvg_top"] == 2.12, f"Expected fvg_top 2.12, got {micro['fvg_top']}"
    print(f"PASS: FVG bounds correctly calculated: [{micro['fvg_bottom']}, {micro['fvg_top']}], sweep: {micro['sweep_price']}")

def test_volume_imbalance_math():
    print("--- 4. Testing Volume Imbalance Body Gap Math ---")
    # 2 consecutive M15 candles with body gap:
    # c1: open=2.00, close=2.10 (body range [2.00, 2.10])
    # c2: open=2.15, close=2.25 (body range [2.15, 2.25])
    # Body gap between 2.10 (c1 close) and 2.15 (c2 open), gap = 0.05
    candles_m15 = [
        {"open": 1.95, "high": 2.05, "low": 1.90, "close": 2.00, "volume": 100},
        {"open": 2.00, "high": 2.12, "low": 1.98, "close": 2.10, "volume": 200}, # c1
        {"open": 2.15, "high": 2.28, "low": 2.13, "close": 2.25, "volume": 300}, # c2
    ]
    df_m15 = pd.DataFrame(candles_m15)
    setups = detect_all_m15_volume_imbalances(df_m15, atr_value=0.10)
    assert len(setups) == 1, f"Expected 1 setup, got {len(setups)}"
    s = setups[0]
    assert s.zone_low == 2.10, f"Expected zone_low 2.10, got {s.zone_low}"
    assert s.zone_high == 2.15, f"Expected zone_high 2.15, got {s.zone_high}"
    assert s.direction == "buy", f"Expected direction buy, got {s.direction}"
    print(f"PASS: Volume Imbalance band correctly identified: [{s.zone_low}, {s.zone_high}]")

def test_invalidation_lifecycle():
    print("--- 5. Testing Invalidation Lifecycle & Protective Exit ---")
    # Test Setup 2 invalidation:
    # Long setup with level_50 = 2.40
    setup = InstitutionalSetup(
        setup_id="test_s2",
        setup_type="equilibrium_50",
        symbol="XRP/USDT",
        direction="buy",
        state=STATE_WAITING_RETEST,
        timeframe_origin="1h",
        created_at=1000.0,
        key_level=2.40,
        entry_price=2.40,
        stop_loss_price=2.30,
        take_profit_price=2.60,
        level_50=2.40,
    )
    # Candle closing below 50% line (e.g. close=2.38) must trigger invalidation
    bad_m5 = {"open": 2.41, "high": 2.41, "low": 2.37, "close": 2.38}
    updated = update_setup_2_state(setup, bad_m5)
    assert updated.state == STATE_INVALIDATED, f"Expected {STATE_INVALIDATED}, got {updated.state}"
    print(f"PASS: Setup 2 invalidated on M5 close below 50%: {updated.state}")

    # Position Evaluator invalidation check
    pos = Position(
        account_name="test",
        symbol="XRP/USDT",
        quantity=100.0,
        initial_quantity=100.0,
        entry_price=2.40,
        cost_usdt=240.0,
        stop_loss_price=2.30,
        take_profit_price=2.60,
        mode="paper",
        side="LONG",
    )
    setattr(pos, "institutional_setup_id", "test_s2")
    setattr(pos, "invalidation_price", 2.40)

    # Current price 2.38 (< invalidation_price 2.40)
    eval_res = evaluate_institutional_invalidation(pos, pd.Series({"close": 2.38, "open": 2.40}), setup=setup)
    assert eval_res["should_close"] is True, "Position evaluator should immediately trigger protective close"
    assert eval_res["reason"] == "institutional_idea_invalidated"
    print(f"PASS: Position evaluator triggered protective exit: {eval_res['reason']}")

if __name__ == "__main__":
    test_equilibrium_math()
    test_volume_profile_and_poc()
    test_fvg_calculation()
    test_volume_imbalance_math()
    test_invalidation_lifecycle()
    print("\nALL MATHEMATICAL AND LOGICAL CHECKS PASSED EMPIRICALLY!")
