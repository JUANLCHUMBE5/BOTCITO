# 115 — V3 Opportunity Intelligence (`BOTXRP v3.0`)

**Módulo:** `backend/v3/intelligence.py` (`OpportunityIntelligenceEngine`, `OpportunityRecord`)  
**Reutiliza:** Convención de observación y shadow tracking de `103_P7_LOG_ONLY_OBSERVATION.md` y `104_PROSPECTIVE_SHADOW_PERFORMANCE.md`.

---

## 1. Registro Estructurado de Oportunidades

Toda señal candidata detectada genera un `OpportunityRecord` con:
- Identidad: `opportunity_id`, `timestamp`, `symbol`, `timeframe`, `engine_id`, `direction`, `entry_price`, `stop_loss`, `take_profit`.
- Decisión: `status` (`DETECTED`, `ACCEPTED`, `REJECTED`), `decision_latency_ms`, `reason`.
- Excursión causal barra a barra (`update_excursions`): `mfe_r` (Maximum Favorable Excursion en R) y `mae_r` (Maximum Adverse Excursion en R).
- Resultado contrafactual: `counterfactual_hit` (`OPEN`, `TP`, `SL`, `EXPIRED`) y `counterfactual_outcome_r` (desempate conservador a favor de `SL` si ambos tocan en la misma vela).

## 2. Métricas Agregadas (`summary()`)

Permite auditar `acceptance_rate`, `avg_latency_ms`, `accepted_avg_mfe_r`, `accepted_expectancy_r` y `rejected_counterfactual_expectancy_r` para detectar filtros que estén bloqueando oportunidades rentables o aceptando entradas con alta MAE.
