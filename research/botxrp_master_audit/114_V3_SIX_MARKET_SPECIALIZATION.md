# 114 — V3 Six-Market Specialization (`BOTXRP v3.0`)

**Referencia base:** Hallazgos `89`–`94`, `97` (`DEFAULT_MARKET_PROFILES` en `backend/signals/adaptive_router.py` y `SYMBOL_EXPOSURE_BUCKETS` en `backend/risk/risk.py`).

---

## 1. Especialización por Mercado y Sesión

El enrutamiento V3 hereda los perfiles de `DEFAULT_MARKET_PROFILES` (horarios permitidos/bloqueados en `America/Lima`, `min_lot_risk_usd`, `max_spread_sl_ratio`, `allowed_engines` y `cluster`), cubriendo los grupos principales:
- **Índices US (`US_INDICES`):** `USTECm`, `US500m`, `US30m` — ventanas de apertura NY/Asia según perfil, prioridad en `trend_following`, `momentum_breakout` e `intraday_zbr`.
- **Metales (`XAUUSDm`, `XAGUSDm`):** Sesiones Londres/NY y sensibilidad a `LiquidityIntelligenceEngine` (sweeps de PDH/PDL/sesiones).
- **FX Majors / Crosses (`EURUSDm`, `GBPUSDm`, `USDJPYm`, etc.):** Control de exposición USD/EUR/JPY vía `get_exposure_keys`.
- **Crypto (`BTCUSDTm`, `ETHUSDm`, `SOLUSDm`):** Diferenciación de fuente de volumen (`CENTRALIZED_EXCHANGE` vs `TICK_VOLUME_CFD`) y compuertas de volatilidad.

## 2. Regla de Cuenta Pequeña y Spread

Ningún mercado opera si `min_lot_risk_usd` o `spread_to_atr_ratio` exceden los umbrales del perfil; `ContinuousMarketIntelligence` sigue observando el mercado sin abrir posiciones.
