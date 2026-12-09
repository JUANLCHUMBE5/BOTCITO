from backend.signals.institutional_tracker import InstitutionalSetupTracker, InstitutionalSetup, STATE_INVALIDATED
from backend.storage.models import Position


def test_no_false_invalidation_for_unrelated_positions():
    tracker = InstitutionalSetupTracker(symbol="XAUUSDm")
    
    # Register an invalidated setup
    setup = InstitutionalSetup(
        setup_id="setup_sell_123",
        symbol="XAUUSDm",
        setup_type="volume_imbalance",
        direction="SELL",
        timeframe_origin="15m",
        key_level=4340.0,
        entry_price=4338.0,
        stop_loss_price=4345.0,
        take_profit_price=4320.0,
        state=STATE_INVALIDATED,
        created_at=1000.0,
        updated_at=1000.0,
    )
    tracker._setups[setup.setup_id] = setup
    tracker._active_position_setup_id = setup.setup_id

    # Create an unrelated scalping/SMC long position
    pos = Position(
        account_name="test_acc",
        symbol="XAUUSDm",
        quantity=0.02,
        initial_quantity=0.02,
        entry_price=4350.0,
        cost_usdt=87.0,
        stop_loss_price=4345.0,
        take_profit_price=4360.0,
        mode="real",
        side="LONG",
        opened_at="2026-09-14 06:00:00",
        entry_order_id="regular_trade_999",
    )

    invalidated, reason = tracker.check_position_invalidation(pos, current_price=4350.5)
    assert not invalidated, "Unrelated position should never be invalidated by an old setup"


def test_no_cross_directional_invalidation():
    tracker = InstitutionalSetupTracker(symbol="XAUUSDm")
    
    setup = InstitutionalSetup(
        setup_id="setup_sell_456",
        symbol="XAUUSDm",
        setup_type="volume_imbalance",
        direction="SELL",
        timeframe_origin="15m",
        key_level=4340.0,
        entry_price=4338.0,
        stop_loss_price=4345.0,
        take_profit_price=4320.0,
        state=STATE_INVALIDATED,
        created_at=1000.0,
        updated_at=1000.0,
    )
    tracker._setups[setup.setup_id] = setup

    # Position pointing to this setup id but with opposite direction
    pos = Position(
        account_name="test_acc",
        symbol="XAUUSDm",
        quantity=0.02,
        initial_quantity=0.02,
        entry_price=4350.0,
        cost_usdt=87.0,
        stop_loss_price=4345.0,
        take_profit_price=4360.0,
        mode="real",
        side="LONG",
        opened_at="2026-09-14 06:00:00",
        entry_order_id="inst:setup_sell_456",
    )

    invalidated, reason = tracker.check_position_invalidation(pos, current_price=4350.5)
    assert not invalidated, "LONG position must not be invalidated by a SELL setup"
