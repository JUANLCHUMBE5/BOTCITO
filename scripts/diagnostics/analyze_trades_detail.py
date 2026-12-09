import json
from datetime import datetime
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

    # Consultar trades de hoy con detalles
    cursor.execute("""
        SELECT id, symbol, side, price, reason, pnl, created_at, context_json
        FROM trades
        WHERE DATE(created_at) = CURRENT_DATE
        ORDER BY created_at ASC
    """)
    rows = cursor.fetchall()

    print("=" * 80)
    print("ANÁLISIS DETALLADO DE TRADES DE HOY")
    print("=" * 80)
    print()

    for row in rows:
        trade_id, symbol, side, price, reason, pnl, created_at, context_json = row
        print(f"{'='*80}")
        print(f"ID: {trade_id} | {symbol} | {side} @ {price}")
        print(f"Hora: {created_at.strftime('%H:%M:%S')} | PnL: ${pnl:+.2f}")
        print(f"Razón: {reason}")
        print()

        if context_json:
            try:
                ctx = json.loads(context_json)
                print("Detalles de la entrada:")
                print(f"  Score: {ctx.get('score', 'N/A')}")
                print(f"  Dirección: {ctx.get('direction', 'N/A')}")
                print(f"  Confidence: {ctx.get('confidence', 'N/A')}")
                print(f"  Leverage: {ctx.get('leverage', 'N/A'):.2f}")
                print(f"  Risk Budget: ${ctx.get('risk_budget', 'N/A'):.2f}")
                print(f"  Potential Loss: ${ctx.get('potential_loss', 'N/A'):.2f}")
                print(f"  Initial SL: {ctx.get('initial_stop_loss', 'N/A')}")
                print()

                reasons = ctx.get('reasons', '')
                if reasons:
                    print("  Razones técnicas:")
                    for line in reasons.split('.'):
                        if line.strip():
                            print(f"    - {line.strip()}")
                print()

                signal_fusion = ctx.get('signal_fusion', {})
                if signal_fusion:
                    print("  Signal Fusion:")
                    print(f"    Primary Setup: {signal_fusion.get('primary_setup', 'N/A')}")
                    print(f"    ML Probability: {signal_fusion.get('ml_probability', 'N/A')}")
                    print(f"    ML Approved: {signal_fusion.get('ml_approved', 'N/A')}")
                    print()
            except:
                print("  No se pudo parsear el contexto JSON")

    conn.close()
except Exception as e:
    print(f"Error: {e}")
