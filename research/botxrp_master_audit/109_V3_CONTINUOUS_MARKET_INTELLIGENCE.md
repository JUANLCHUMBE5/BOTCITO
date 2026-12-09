# 109 — V3 Continuous Market Intelligence (`BOTXRP v3.0`)

**Rama experimental:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Módulo:** `backend/v3/intelligence.py` (`ContinuousMarketIntelligence`)  
**Base reutilizada:** Hallazgos `00`–`105` (V2.1 observación controlada), `backend/signals/indicators.py` (`add_indicators`), `backend/signals/adaptive_router.py`.

---

## 1. Principio Rector: Analizar Continuamente != Operar Continuamente

`ContinuousMarketIntelligence` procesa cierres de vela y eventos de mercado de forma continua (`analysis_active=True`, `analysis_mode="CONTINUOUS_OBSERVATION"`), pero desacopla explícitamente la observación del permiso de ejecución (`trading_allowed`).

- **Deduplicación causal:** Registra el último timestamp cerrado por `(symbol, timeframe)` en `_last_processed_ts` para evitar re-evaluar la misma vela o reaccionar a velas en formación (`filter_closed_candles`).
- **Dimensiones evaluadas por cierre de vela:**
  - Tendencia (`BULLISH`, `BEARISH`, `NEUTRAL`) y estructura (`HH_HL`, `LH_LL`, `MIXED`).
  - Momentum (`ACCELERATING`, `DECELERATING`, `NEUTRAL` vía `macd_hist`).
  - Volatilidad (`COMPRESSION`, `EXPANSION`, `NORMAL` vía `atr_ratio_20` y `bb_width_pct`).
  - Liquidez (`LiquidityAnalysisResult` integrado).
  - Costo de ejecución (`spread_to_atr_ratio`) y sesión UTC (`ASIA`, `LONDON`, `NEW_YORK`, `OFF_HOURS`).

## 2. Compuertas de Abstención

Cuando `spread_to_atr_ratio > max_spread_atr_ratio`, la sesión está bloqueada o el mercado está en `RANGING_NO_TRADE` con `COMPRESSION`, el snapshot mantiene `analysis_active=True` pero marca `trading_allowed=False` con `abstention_reason` trazable.
