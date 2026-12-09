# 113 — V3 Adaptive Strategy Router (`BOTXRP v3.0`)

**Módulo existente reutilizado:** `backend/signals/adaptive_router.py` (`MarketRegime`, `EngineId`, pipeline determinístico de 5 compuertas).  
**Integración V3:** `ContinuousMarketIntelligence` + `OpportunityIntelligenceEngine` (`backend/v3/intelligence.py`).

---

## 1. Pipeline de 5 Compuertas

1. **Gate 0:** Viabilidad operativa, sesión, costo spread/SL (`max_spread_sl_ratio`) y viabilidad de cuenta pequeña (`min_lot_risk_usd`).
2. **Gate 1:** Clasificación mutuamente excluyente en 6 regímenes (`TREND_STRONG`, `TREND_MODERATE`, `COMPRESSION_SQUEEZE`, `RANGE_MEAN_REVERT`, `EXHAUSTION_EXTREME`, `NO_TRADE_TOXIC`).
3. **Gate 2:** Selección de motores elegibles por `(Market x Regime x Session)`.
4. **Gate 3:** Arbitraje de conflictos (abstención en conflicto `LONG` vs `SHORT`, prioridad en misma dirección).
5. **Gate 4:** Control de portafolio, clusters de correlación (`SYMBOL_EXPOSURE_BUCKETS` en `backend/risk/risk.py`), cooldowns y circuit breakers diarios.

## 2. Trazabilidad en V3

Cada decisión (aceptada o rechazada por cualquier compuerta) se registra en `OpportunityIntelligenceEngine` con su latencia y motivo exacto para auditoría contrafactual.
