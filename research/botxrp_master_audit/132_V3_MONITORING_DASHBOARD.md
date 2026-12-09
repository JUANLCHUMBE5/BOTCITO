# 132 — V3 Monitoring Dashboard y Telemetría

## 1. Contratos de Observabilidad en `UnifiedCycleResult`
Cada ciclo ejecutado por `UnifiedV3System.run_cycle()` produce un contrato inmutable `UnifiedCycleResult` con:
- `cycle_id`, `symbol`, `bar_timestamp_utc`, `config_hash`
- `champion_decision` (`StrategyDecision`) y `champion_execution` (`ExecutionDecision`)
- `router_decision` (`StrategyDecision | None`)
- `risk_decision` (`RiskDecision | None`)
- `profit_protection` (`ProfitProtectionDecision | None`)
- `market_intelligence` (`MarketIntelligenceSnapshot | None`)
- `shadow_results` (`tuple[ShadowResult, ...]`) y `learning_events` (`tuple[LearningEvent, ...]`)
- `shadow_lab_snapshot` y `prospective_runner_snapshot`
- `system_errors` (`tuple[SystemErrorRecord, ...]`)
- Contadores estrictos: `orders_sent_by_v3` y `positions_modified_by_v3`

## 2. Telemetría de Oportunidades y P7 Log-Only
- `OpportunityIntelligenceEngine` registra cada oportunidad detectada (`record_detected`), aceptación o rechazo (`mark_accepted` / `mark_rejected`) y excursiones.
- `PortfolioProfitLogOnlyObserver` registra observaciones hipotéticas de P7 en JSONL (`log_only=True`, `execution_enabled=False`, `apply_modifications=False` cuando P7 está en `LOG_ONLY`/`SHADOW`/`DISABLED`).
- `UnifiedShadowLab.summary()` expone métricas comparativas por modelo y cuenta virtual (`$50`, `$100`, `$500`) listas para consumo del dashboard.
