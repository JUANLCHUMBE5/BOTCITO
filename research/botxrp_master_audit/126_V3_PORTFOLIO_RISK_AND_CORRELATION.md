# 126 — V3 Portfolio Risk & Correlation (`SYMBOL_EXPOSURE_BUCKETS` + Clústeres)

**Fecha:** 2026-12-04  
**Rama / Repositorio objetivo:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Reutilización de auditorías previas (`00–105`):** [`69_MULTI_MARKET_PORTFOLIO_OPTIMIZATION.md`](69_MULTI_MARKET_PORTFOLIO_OPTIMIZATION.md), [`74_CORRELATED_PORTFOLIO_PROTECTION.md`](74_CORRELATED_PORTFOLIO_PROTECTION.md), [`80_CORRELATED_MARKET_MOVEMENT_ANALYSIS.md`](80_CORRELATED_MARKET_MOVEMENT_ANALYSIS.md), [`93_PORTFOLIO_INTELLIGENCE_V21.md`](93_PORTFOLIO_INTELLIGENCE_V21.md).

---

## 1. Controles Verificados en `backend/risk/`

- `backend/risk/portfolio_profit.py` importa `SYMBOL_EXPOSURE_BUCKETS`, `get_exposure_keys` e `is_position_protected` desde `backend/risk/risk.py` para agrupar exposición simultánea por clústeres correlacionados y emitir acciones `REDUCE_CORRELATION` o `BLOCK_NEW_ENTRIES` cuando se supera la exposición segura.
- `tests/test_ml_v2_and_correlation_guard.py` y `tests/test_portfolio_profit.py` cubren la lógica de protección por correlación.

---

## 2. Alineación con Literatura (`CAR15`) y Hallazgos `00–105`

- Tal como documentan [`36_TRADING_KNOWLEDGE_BASE.md`](36_TRADING_KNOWLEDGE_BASE.md) (H6) y [`74_CORRELATED_PORTFOLIO_PROTECTION.md`](74_CORRELATED_PORTFOLIO_PROTECTION.md), abrir `USTECm + US500m + US30m` en paralelo en la misma dirección multiplica el riesgo de un único factor (`US_EQUITY`).
- En `v3.0-unified`, la regla de clúster correlacionado subordinado (`US500m`/`US30m` frente a `USTECm`) y el tope de exposición conjunta forman parte de la capa de riesgo prioritaria (`Hard Risk / Capital Guard`).
