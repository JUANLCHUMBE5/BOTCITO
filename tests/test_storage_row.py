import sqlite3
import pytest
from backend.storage.storage import Storage
from backend.storage.models import Position


def test_row_to_position_with_sqlite_row(tmp_path):
    # Crear una BD temporal en memoria
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE positions (
            id INTEGER PRIMARY KEY,
            account_name TEXT,
            symbol TEXT,
            quantity REAL,
            initial_quantity REAL,
            entry_price REAL,
            cost_usdt REAL,
            stop_loss_price REAL,
            take_profit_price REAL,
            mode TEXT,
            side TEXT,
            leverage REAL,
            margin_used_usdt REAL,
            liquidation_price REAL,
            highest_price REAL,
            trailing_stop_price REAL,
            breakeven_armed INTEGER,
            favorable_peak_pnl_usd REAL,
            favorable_peak_at TEXT,
            profit_lock_armed INTEGER,
            ladder_step INTEGER,
            realized_pnl REAL,
            opened_at TEXT,
            last_funding_at TEXT,
            status TEXT,
            entry_order_id TEXT,
            macro_aligned INTEGER
        )
    """)
    cur.execute("""
        INSERT INTO positions VALUES (
            1, 'test_acc', 'XAUUSDm', 0.01, 0.01, 4330.0, 43.3, 4325.0, 4340.0,
            'real', 'LONG', 20.0, 2.165, 4100.0, 4335.0, 0.0, 0,
            0.50, '2026-09-10T12:00:00Z', 1, 0, 0.0,
            '2026-09-10T11:55:00Z', '2026-09-10T11:55:00Z', 'OPEN', '12345', 1
        )
    """)
    cur.execute("SELECT * FROM positions WHERE id = 1")
    sqlite_row = cur.fetchone()
    assert isinstance(sqlite_row, sqlite3.Row)

    # Verificar que _row_to_position convierta sqlite_row sin arrojar AttributeError
    storage = Storage(db_path=tmp_path / "test.db")
    pos = storage._row_to_position(sqlite_row)
    assert pos.symbol == "XAUUSDm"
    assert pos.favorable_peak_pnl_usd == 0.50
    assert pos.profit_lock_armed is True
    assert pos.macro_aligned is True


def test_upsert_multiple_positions_same_symbol(tmp_path):
    storage = Storage(db_path=tmp_path / "bot_test.db")
    
    # 1. Insertar una posición cerrada
    pos1 = Position(
        account_name="acc1",
        symbol="XAUUSDm",
        quantity=0.01,
        initial_quantity=0.01,
        entry_price=2000.0,
        cost_usdt=20.0,
        stop_loss_price=1990.0,
        take_profit_price=2020.0,
        mode="real",
        side="LONG",
        leverage=10.0,
        margin_used_usdt=2.0,
        liquidation_price=0.0,
        highest_price=2005.0,
        trailing_stop_price=0.0,
        breakeven_armed=False,
        ladder_step=0,
        realized_pnl=-5.0,
        opened_at="2026-09-10T10:00:00Z",
        last_funding_at=None,
        status="CLOSED",
        entry_order_id="order_101",
        macro_aligned=False,
    )
    storage.upsert_position(pos1)

    # 2. Insertar una segunda posición (OPEN) para el mismo account y symbol
    pos2 = Position(
        account_name="acc1",
        symbol="XAUUSDm",
        quantity=0.02,
        initial_quantity=0.02,
        entry_price=2010.0,
        cost_usdt=40.2,
        stop_loss_price=2000.0,
        take_profit_price=2030.0,
        mode="real",
        side="SHORT",
        leverage=10.0,
        margin_used_usdt=4.02,
        liquidation_price=0.0,
        highest_price=2010.0,
        trailing_stop_price=0.0,
        breakeven_armed=False,
        ladder_step=0,
        realized_pnl=0.0,
        opened_at="2026-09-10T11:00:00Z",
        last_funding_at=None,
        status="OPEN",
        entry_order_id="order_102",
        macro_aligned=True,
    )
    # Debe tener éxito sin IntegrityError
    storage.upsert_position(pos2)

    open_positions = storage.get_open_positions("acc1")
    assert len(open_positions) == 1
    assert open_positions[0].entry_order_id == "order_102"
    assert open_positions[0].side == "SHORT"
