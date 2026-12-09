# 230 — BOTXRP Exit & Profit Protection Intelligence

- **Objetivo:** Comparar gestión actual, SL/TP original, Break Even adaptativo, Trailing estructural, cierres parciales y P7 sobre las mismas entradas.
- **Evidencia disponible:** `positions` registra `favorable_peak_pnl_usd`, `breakeven_armed` y `profit_lock_armed`. El replay histórico completo requiere cruzar las `673` posiciones consolidadas de MT5 con `prices` (`1,661,607` filas) en `xrp-trading-bot-exp` sin presentar beneficios hipotéticos como realizados.
