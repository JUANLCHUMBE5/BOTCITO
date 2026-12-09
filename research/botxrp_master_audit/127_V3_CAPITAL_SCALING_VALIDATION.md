# 127 — V3 Capital Scaling Validation (`$50–$200` -> Escala Progresiva)

**Fecha:** 2026-12-04  
**Rama / Repositorio objetivo:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Reutilización de auditorías previas (`00–105`):** [`57_CAPITAL_SCALING_PLAN.md`](57_CAPITAL_SCALING_PLAN.md), [`64_CAPITAL_GROWTH_AND_RUIN_SIMULATION.md`](64_CAPITAL_GROWTH_AND_RUIN_SIMULATION.md), [`89_SMALL_CAPITAL_REALISTIC_SCALING.md`](89_SMALL_CAPITAL_REALISTIC_SCALING.md), [`98_CAPITAL_SCALING_VALIDATION_V21.md`](98_CAPITAL_SCALING_VALIDATION_V21.md), [`SIM_94_98_V21_SNAPSHOT.json`](SIM_94_98_V21_SNAPSHOT.json).

---

## 1. Marco de Validación Reutilizado (`00–105`)

- Las auditorías `57`, `64`, `89`, `94` y `98` ya establecieron las restricciones matemáticas de cuentas pequeñas (`$50–$200`) con lote mínimo `0.01`:
  - Riesgo de ruina si se operan símbolos cuyo `volume_min = 0.01` supera `> 2–5%` del capital (ej. `XAUUSDm` en cuentas `$50–$200`).
  - Imposibilidad de parciales en `0.01` sin cerrar el `100%` de la posición.
- En `xrp-trading-bot-exp`, `scripts/sim_94_98_v21.py` y `research/botxrp_master_audit/SIM_94_98_V21_SNAPSHOT.json` conservan la línea base de simulación sin necesidad de re-auditar `00–105`.

---

## 2. Integración con `AdaptiveCapitalConfig` y `ContinuousLearningPipeline`

1. **Bloqueo en Entrada:** `AdaptiveCapitalConfig.hard_vmin_risk_cap_pct = 0.02` bloquea automáticamente cualquier símbolo que viole el techo de riesgo por lote mínimo.
2. **Escalado por Tiers (`AccountTier`):** El paso entre `MICRO_CENT` -> `SMALL_FOREX` -> `GROWTH` -> `SCALE` -> `PRO` ocurre de forma determinista por equity y drawdown (`caution_dd_pct=0.05`, `recovery_dd_pct=0.10`, `preservation_dd_pct=0.15`, `halt_dd_pct=0.20`), nunca por sobreapalamiento ni martingala.
3. **Validación Prospectiva:** Cualquier ajuste de umbrales de escalado se evalúa primero en `ProspectiveShadowRunner` (`backend/services/prospective_shadow_runner.py`) y `ContinuousLearningPipeline` antes de promoción humana.
