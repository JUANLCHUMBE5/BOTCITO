# 116 — V3 Win Rate and Expectancy (`BOTXRP v3.0`)

**Referencia base:** Hallazgos `38`–`41`, `91`–`98` y `100`–`105` (enfoque en Expectancy neta y Profit Factor sobre win rate aislado).

---

## 1. Marco Cuantitativo en V3

De acuerdo con los hallazgos previos (`105_V21_PROMOTION_READINESS.md`), la promoción de cualquier regla en `v3.0-unified` exige superar al `Champion` en **Expectancy neta (en R)**, **Profit Factor neto** y **Drawdown**, sin degradar la captura de *runners*.

## 2. Palancas de V3 sobre Expectancy

1. **Reducción de pérdidas evitables (MAE):** `ContinuousMarketIntelligence` bloquea entradas con `spread_to_atr_ratio` excesivo o compresión `RANGING_NO_TRADE`, sin detener la observación.
2. **Asimetría de R (MFE capture):** `AdaptivePositionManager` combina BE basado en `be_trigger_r`, toma parcial en `partial_r` y *trailing* del *runner* (`ATR`, `CHANDELIER`, `STRUCTURAL_M15`, `STRUCTURAL_H1`).
3. **Auditoría contrafactual (`OpportunityIntelligenceEngine`):** Permite comparar `accepted_expectancy_r` vs `rejected_counterfactual_expectancy_r` antes de ajustar umbrales.
