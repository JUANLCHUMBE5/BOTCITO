from datetime import datetime, timedelta
from pathlib import Path
import sys
import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.config import load_config

try:
    db = load_config("config/settings.json").database
    conn = psycopg2.connect(
        host=db.host,
        port=db.port,
        user=db.user,
        password=db.password,
        database=db.database,
    )
    cursor = conn.cursor()

    # Consultar datos de precios alrededor de los trades problemáticos
    # XAUUSDm SHORT @ 3462.97 a las 10:11:48 - pérdida -$3.24
    # USDJPYm LONG @ 159.393 a las 09:17:11 - pérdida -$1.83

    print("=" * 80)
    print("VERIFICANDO DATOS DE MERCADO HTF PARA TRADES PROBLEMÁTICOS")
    print("=" * 80)
    print()

    # Para XAUUSDm alrededor de las 10:11
    print("XAUUSDm - Datos alrededor de 10:11 (trade SHORT @ 3462.97):")
    cursor.execute("""
        SELECT timestamp, close, high, low, ema_20, ema_50, ema_200, rsi_14
        FROM prices
        WHERE symbol = 'XAUUSDm'
        AND timestamp >= '2026-11-25 09:30:00'
        AND timestamp <= '2026-11-25 10:30:00'
        ORDER BY timestamp DESC
        LIMIT 20
    """)
    rows = cursor.fetchall()
    if rows:
        print(f"{'Timestamp':<20} {'Close':<10} {'High':<10} {'Low':<10} {'EMA20':<10} {'EMA50':<10} {'RSI':<8}")
        print("-" * 80)
        for row in rows:
            ts, close, high, low, ema20, ema50, ema200, rsi = row
            print(f"{str(ts):<20} {close:<10.2f} {high:<10.2f} {low:<10.2f} {ema20:<10.2f} {ema50:<10.2f} {rsi:<8.2f}")
    else:
        print("No hay datos de precios para XAUUSDm en ese rango")
    print()

    # Para USDJPYm alrededor de las 09:17
    print("USDJPYm - Datos alrededor de 09:17 (trade LONG @ 159.393):")
    cursor.execute("""
        SELECT timestamp, close, high, low, ema_20, ema_50, ema_200, rsi_14
        FROM prices
        WHERE symbol = 'USDJPYm'
        AND timestamp >= '2026-11-25 08:30:00'
        AND timestamp <= '2026-11-25 09:30:00'
        ORDER BY timestamp DESC
        LIMIT 20
    """)
    rows = cursor.fetchall()
    if rows:
        print(f"{'Timestamp':<20} {'Close':<10} {'High':<10} {'Low':<10} {'EMA20':<10} {'EMA50':<10} {'RSI':<8}")
        print("-" * 80)
        for row in rows:
            ts, close, high, low, ema20, ema50, ema200, rsi = row
            print(f"{str(ts):<20} {close:<10.3f} {high:<10.3f} {low:<10.3f} {ema20:<10.3f} {ema50:<10.3f} {rsi:<8.2f}")
    else:
        print("No hay datos de precios para USDJPYm en ese rango")
    print()

    # Verificar si hay datos de audit events con contexto HTF
    print("Últimos eventos de audit con contexto HTF:")
    cursor.execute("""
        SELECT id, event_type, context_json, created_at
        FROM audit_events
        WHERE context_json::text LIKE '%trend_1h%'
        OR context_json::text LIKE '%trend_15m%'
        ORDER BY created_at DESC
        LIMIT 10
    """)
    rows = cursor.fetchall()
    if rows:
        for row in rows:
            aid, event_type, ctx, created_at = row
            print(f"ID: {aid} | {event_type} | {created_at}")
            print(f"  Contexto: {ctx[:200]}...")
    else:
        print("No hay eventos de audit con contexto HTF")

    conn.close()
except Exception as e:
    print(f"Error: {e}")
    import traceback
    traceback.print_exc()
