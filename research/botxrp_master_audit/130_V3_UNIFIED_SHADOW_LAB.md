# 130 — V3 Unified Shadow Lab (`UnifiedShadowLab`)

## 1. Propósito y Alcance
`UnifiedShadowLab` (implementado en `backend/v3/unified_system.py` dentro del repositorio experimental `xrp-trading-bot-exp`, rama `v3.0-unified`) ejecuta en paralelo la evaluación prospectiva de estrategias y motores individuales sin enviar órdenes reales (`orders_sent == 0`) y sin requerir credenciales (`zero_credentials == True`).

## 2. Congelación Temporal y Cuentas Virtuales
- **Freeze V2.1 preservado:** `2026-12-04T18:55:00Z` (`V21_FREEZE_TIMESTAMP_UTC`, consumido por `ProspectiveShadowRunner`).
- **Freeze V3 propio:** `2026-12-04T19:15:00Z` (`V3_FREEZE_TIMESTAMP_UTC`, exigido por `UnifiedShadowLab.evaluate_bar`).
- **Causalidad prospectiva:** Rechaza barras anteriores a `2026-12-04T19:15:00Z`, barras duplicadas o fuera de orden por símbolo y señales con `as_of_utc > bar_timestamp_utc`.
- **Cuentas virtuales paralelas:** `$50`, `$100`, `$500` (`VIRTUAL_ACCOUNTS_USD = (50.0, 100.0, 500.0)`), cada una con estado independiente (`VirtualAccountState`: `equity_usd`, `peak_equity_usd`, `realized_r`, `realized_pnl_usd`, `max_drawdown_pct`, `win_rate`, `profit_factor`, `expectancy_r`, `orders_sent = 0`).

## 3. Modelos y Motores Comparados (`SHADOW_LAB_MODELS`)
1. `Champion` (Intraday ZBR aislado)
2. `P_Core3+P7` (Core-3 `USTECm`, `XAUUSDm`, `EURJPYm` + supervisión P7 en observación)
3. `V21_Calibrated_NoRAG` (Core-3 + `AdaptiveCapitalManager` calibrado, sin autoridad RAG)
4. `V3_Unified_System` (Router + alineación MTF + inteligencia de liquidez + `AdaptiveCapitalManager`)
5. `TF` (`trend_following`)
6. `MB` (`momentum_breakout`)
7. `TR` (`trend_reversal`)
8. `SMC/ICT` (`smc_ict`)
9. `Scalping` (`scalping`)

## 4. Invariantes de Seguridad
- `UnifiedShadowLabConfig` prohíbe `shadow_only=False`, `zero_credentials=False` y `orders_sent_allowed=True`.
- `UnifiedShadowLab.orders_sent` permanece permanentemente en `0`.
- `RAGKnowledgeIntelligence` y `ContinuousLearningPipeline` operan únicamente en observación pasiva (`rag_observed_only`, `ml_prob_observed_only`).
