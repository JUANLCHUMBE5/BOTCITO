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

    # Listar tablas
    cursor.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
    tables = cursor.fetchall()
    print("Tablas en PostgreSQL:", tables)

    # Consultar trades de hoy
    cursor.execute("SELECT * FROM trades WHERE DATE(created_at) = CURRENT_DATE ORDER BY created_at DESC")
    rows = cursor.fetchall()
    print(f"\nTotal trades hoy: {len(rows)}")

    # Obtener columnas
    cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = 'trades'")
    columns = [row[0] for row in cursor.fetchall()]
    print("Columnas:", columns)

    for row in rows[:20]:
        print(dict(zip(columns, row)))

    conn.close()
except Exception as e:
    print(f"Error: {e}")
