# 131 — V3 Backtesting, Replay Equivalence y Validación

## 1. Validación de Equivalencia en Replay (`Champion` solo vs `Champion + V3`)
- `UnifiedV3System.evaluate_champion()` evalúa exclusivamente sobre contratos inmutables (`MarketSnapshot`, `TradingSignal`, `PortfolioState`) utilizando un clasificador de régimen privado (`_champion_regime_classifier`) desacoplado de `adaptive_router`.
- El test `test_replay_identical_champion_only_vs_champion_plus_v3` verifica barra a barra (incluyendo bloqueos macro/noticias) que las decisiones del Champion son idénticas con y sin el stack V3 activo, manteniendo `orders_sent_by_v3 == 0` y `positions_modified_by_v3 == 0`.

## 2. Validación Prospectiva sin Lookahead
- `ProspectiveShadowRunner` mantiene el freeze V2.1 (`2026-12-04T18:55:00Z`).
- `UnifiedShadowLab` impone el freeze V3 (`2026-12-04T19:15:00Z`), validando orden monótono por símbolo y ausencia de lookahead en `TradingSignal.as_of_utc`.

## 3. Higiene de Datos y Consolidación de Parciales
- `ContinuousLearningPipeline.consolidate_partials()` consolida piernas parciales por `position_id`, valida `risk_usd > 0`, detecta modos mixtos (`MIXED_ERROR`), outliers (`|net_pnl| > 5R`) y motivos de cierre permitidos (`ALLOWED_CLOSE_REASONS`).
- Los registros fuera de norma quedan marcados con `quarantined=True` sin contaminar métricas ni modelos.
