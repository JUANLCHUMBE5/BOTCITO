# 148 — Dimensionamiento Adaptativo por Instrumento y Estabilización Shadow

**Entorno experimental:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp` (rama `v3.0-unified`)

---

## 1. Prioridad 1 — Corrección de los 518 Errores Shadow

1. **Deduplicación persistente (`backend/v3/live_bridge.py`):**
   - Clave `(symbol, timeframe)` -> `bar_timestamp_utc` persistida en `data/v3_dedup_state.json` (idempotente tras reinicios).
   - Polling repetido sobre la misma vela cerrada incrementa `duplicates_ignored_count` y `ignored_events_count`, **nunca `critical_errors_count`** ni estadísticas Shadow.
2. **Timestamp monotónico para `P7` multi-símbolo (`backend/v3/unified_system.py`):**
   - `UnifiedV3System._last_p7_obs_ts` garantiza orden estrictamente creciente cuando workers de distintos símbolos reportan velas con minutos distintos (`US500m 21:53Z` tras `EURUSDm 21:57Z`).

---

## 2. Prioridad 2 — `SymbolAdaptiveSizingEngine` (`backend/risk/symbol_adaptive_sizing.py`)

Reemplaza el tope global arbitrario de `0.04` lotes calculando el volumen por símbolo a partir de:
- `equity_usd`, `available_margin_usd` y `authorized_risk_pct` (`0.5%`, `1.0%`, `2.0%`).
- `SymbolSpec` real (`volume_min`, `volume_max`, `volume_step`, `contract_size`, `tick_value`, `tick_size`).
- Distancia del `SL`, volatilidad (`atr_ratio`), exposición acumulada (`max_portfolio_exposure_r`) y `correlation_factor`.
- **Regla estricta:** Si `volume_min * loss_per_lot > risk_budget_usd`, rechaza con `volume_min_exceeds_risk_budget` sin acortar SL ni inflar riesgo.
