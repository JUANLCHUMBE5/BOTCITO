import urllib.request
import json

req = urllib.request.Request(
    "http://localhost:8080/api/trades?limit=40",
    headers={"Authorization": "Bearer nexus100"},
)
with urllib.request.urlopen(req) as resp:
    data = json.loads(resp.read().decode())

print(f"{'FECHA':<20} | {'SIMBOLO':<10} | {'LADO':<12} | {'PNL (USD)':<10} | {'RAZON'}")
print("-" * 75)
total_pnl = 0.0
for t in reversed(data.get("trades", [])):
    side = t.get("side", "")
    if "CLOSE" in side:
        pnl = float(t.get("pnl") or 0.0)
        total_pnl += pnl
        print(f"{t.get('created_at', '')[:19]:<20} | {t.get('symbol', ''):<10} | {side:<12} | {pnl:>8.2f} USD | {t.get('reason', '')}")
print("-" * 75)
print(f"TOTAL PNL ÚLTIMOS TRADES CERRADOS: {total_pnl:.2f} USD")
