# 129 — V3 Trade Forensics (Consolidación, Cuarentena y Reconstrucción)

**Fecha:** 2026-12-04  
**Rama / Repositorio objetivo:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Reutilización de auditorías previas (`00–105`):** [`02_RECONCILIACION_DATOS.md`](02_RECONCILIACION_DATOS.md), [`03_CAUSAS_DE_PERDIDAS.md`](03_CAUSAS_DE_PERDIDAS.md), [`73_PROFIT_GIVEBACK_FORENSICS.md`](73_PROFIT_GIVEBACK_FORENSICS.md), [`77_CURRENT_WINNING_TRADES_FORENSICS.md`](77_CURRENT_WINNING_TRADES_FORENSICS.md), [`78_ENTRY_DECISION_RECONSTRUCTION.md`](78_ENTRY_DECISION_RECONSTRUCTION.md).

---

## 1. Hallazgos Reutilizados (`00–105`)

1. [`02_RECONCILIACION_DATOS.md`](02_RECONCILIACION_DATOS.md) y [`42_CONTINUOUS_LEARNING_ARCHITECTURE.md`](42_CONTINUOUS_LEARNING_ARCHITECTURE.md) identificaron que sin agrupar parciales por `position_id` ni aislar `exchange_desync_closed`, la contabilidad por filas individuales distorsiona `WR`, `PF` y el aprendizaje de ML/RAG.
2. [`73_PROFIT_GIVEBACK_FORENSICS.md`](73_PROFIT_GIVEBACK_FORENSICS.md) y [`77_CURRENT_WINNING_TRADES_FORENSICS.md`](77_CURRENT_WINNING_TRADES_FORENSICS.md) documentaron la devolución de profit flotante y la necesidad de reconstruir decisiones de entrada/salida con costos reales.

---

## 2. Capacidad Forense en V3

- **Consolidación Determinista (`ContinuousLearningPipeline.consolidate_partials`):** Une múltiples piernas de cierre parcial bajo un único `position_id`, calcula `gross_pnl_usd`, `net_pnl_usd` (descontando `commission_usd` y `swap_usd`) y `pnl_r`, y etiqueta `quarantined=True` con motivo explícito (`disallowed_close_reason`, `outlier_pnl_gt_5r`, `invalid_risk_usd`, `mixed_trading_mode`).
- **Trazabilidad en Vivo sin Interferencia:** `PortfolioProfitLogOnlyObserver` (`backend/risk/portfolio_profit_observer.py`) y `ProspectiveShadowRunner` (`backend/services/prospective_shadow_runner.py`) registran snapshots y decisiones hipotéticas en `data/shadow/` para análisis post-mortem sin tocar órdenes reales.
- **Retroalimentación Segura hacia `RAGKnowledgeIntelligence`:** Las conclusiones forenses verificadas pueden registrarse como `KnowledgeEntry` (`evidence_tier="internal_verified_audit"`) bajo versionado explícito y nunca alteran directamente parámetros de ejecución.
