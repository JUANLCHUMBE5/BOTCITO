# 189 — V3.1B Crypto Shadow Recovery & Deployment Gate

- **Fecha:** 2026-12-05
- **Estado:** **READY_FOR_DEMO_SHADOW** (pendiente de autorización explícita para promover a `xrp-trading-bot` operativo; `BTCUSDTm` estrictamente `execution_enabled=false`, `real_trading=DISABLED`, `V3.1C/D` congelado).

## 1. Causa Raíz de Inactividad en Operativo
- El informe 184 indicó `BTCUSDTm` Shadow-only por configuración (`execution_enabled=false` en `config/settings.json:210`), pero en `xrp-trading-bot` operativo se omitieron:
  1. `analysis_enabled: true` en `config/settings.json` y `backend/config/config.py:768`.
  2. `main.py` filtro `analysis_enabled` y `get_shared_v3_bridge().start_weekend_scheduler(...)`.
  3. Módulos de `-exp`: `crypto_intelligence.py`, `weekend_intelligence.py`, `news_intelligence.py`.

## 2. Validación en `xrp-trading-bot-exp` (Shadow-Only)
- **Pruebas Crypto Shadow:** `6 passed in 3.45s` (`test_v31_crypto_and_news.py`, `test_v31_weekend_virtual_multiaccount.py`) + `2 passed in 3.26s` (`test_v31_blockers_e2e.py`, `test_v31_round12_final_stabilization.py`).
- **V3/V3.1 Core & Intelligence:** `36/36 PASSED in 7.16s`; **Blockers & Stabilization:** `18/18 PASSED in 6.95s`.
- **Simulación sobre `BTCUSDTm_M1.csv.gz` (99,999 barras):**
  - `CryptoIntelligenceEngine`: `market_open_24_7=True`, `structure_bias="BEARISH"`, `orders_sent=0`.
  - `WeekendIntelligenceMode` (sábado UTC): `is_weekend_window=True`, `offline_only=True`, `orders_sent=0`, `bars_analyzed_total=600`.
  - `MultiTimeframeAnalyzer` (`D1/H4/H1/M15/M5`): `htf_bias="BEARISH"`, `ltf_trigger="BEARISH"`, `alignment_score=0.25`.
  - 6 Estrategias (`UnifiedShadowLab`): `trend_following=26`, `scalping=19`, `trend_reversal=5`, `smc_ict=3`, `momentum_breakout=2`, `orders_sent_by_v3=0`.
- **Nota técnica:** `AdaptiveStrategyRouter` inicia con `allow_experimental=False` (`experimental_market_disabled:BTCUSDTm`); al habilitar `allow_experimental=True` en Shadow-only aprueba `18/30` ciclos con `orders_sent_by_v3=0`.

## 3. Plan de Despliegue y Rollback
- **Despliegue (requiere autorización):** Promover `crypto_intelligence.py`, `weekend_intelligence.py`, `news_intelligence.py`, `analysis_enabled=true` y `start_weekend_scheduler` manteniendo `execution_enabled=false`, `real_trading=DISABLED` y `enable_v31c_tx=False`. Requiere reinicio controlado de `PID 25888`.
- **Rollback:** Restaurar `backups/pre_v31ab_deploy_20261205/` o `backups/pre_v31_final_20261205/`.
