# 120 — V3 Macro & News Intelligence (`macro_calendar`, `market_news_advisor`, `news_service`)

**Fecha:** 2026-12-04  
**Rama / Repositorio objetivo:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Reutilización de auditorías previas (`00–105`):** [`14_ANALISIS_SESIONES.md`](14_ANALISIS_SESIONES.md), [`65_CONTINUOUS_MARKET_INTELLIGENCE.md`](65_CONTINUOUS_MARKET_INTELLIGENCE.md), [`97_MARKET_REGIME_PERFORMANCE_V21.md`](97_MARKET_REGIME_PERFORMANCE_V21.md).

---

## 1. Superficie Verificada en `xrp-trading-bot-exp`

El repositorio mantiene tres módulos dedicados en `backend/services/`:
- `backend/services/macro_calendar.py` (con cobertura unitaria en `tests/test_macro_calendar.py`)
- `backend/services/market_news_advisor.py` (con cobertura unitaria en `tests/test_market_news_advisor.py`)
- `backend/services/news_service.py`

---

## 2. Rol en la Arquitectura V3

1. **Filtro de Ventanas de Riesgo Macro:** Evitar entradas de baja calidad o spreads anómalos alrededor de eventos de alto impacto (NFP, CPI, FOMC), complementando los hallazgos horarios de [`14_ANALISIS_SESIONES.md`](14_ANALISIS_SESIONES.md) y [`29_MOMENTUM_BREAKOUT_ENGINE.md`](29_MOMENTUM_BREAKOUT_ENGINE.md) (donde `05:00–08:59` Lima concentra el edge y `12:00–14:59` / `20:00–23:59` destruyen capital).
2. **Separación de Autoridad:** La capa de noticias/macro actúa como contexto y veto preventivo o input de régimen; **no genera órdenes autónomas** ni puede anular los límites duros de `AdaptiveCapitalConfig` o `RiskManager`.
3. **Trazabilidad para Forensics y Continuous Learning:** Las entradas bloqueadas o ejecutadas cerca de eventos macro deben conservar su contexto de sesión y spread al momento de entrada para que `ContinuousLearningPipeline.consolidate_partials()` distinga fallos de ejecución/spread de fallos de señal.
