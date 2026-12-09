# 183 — V3.1A/B Final Targeted Fix & Deployment Gate

- **Fecha:** 2026-12-05
- **Repositorio experimental:** `xrp-trading-bot-exp` (rama `v3.0-unified`)
- **Repositorio operativo (intacto):** `xrp-trading-bot` (rama `main`, commit `92e6531`, detenido, respaldo `backups/pre_v31_final_20261205/` de 309 archivos verificado)
- **Estado V3.1A/B:** `READY_FOR_DEMO` (modular, con `V3.1C/D` congelado y `real_trading=DISABLED`)
- **Veredicto Codex CLI (`gpt-6.2-sol`, `high`, `01a246d6-178b-7b70-b618-88ef9f31a85d`):** **APPROVED** (`85,386` tokens)

## 1. Correcciones realizadas (exclusivamente V3.1A/B)

1. **Presupuesto de riesgo ajustado (`backend/risk/symbol_adaptive_sizing.py:117, 135`)**
   - Reemplazado `base_budget` por `adjusted_budget` en el guard de lote mínimo (`L117`) y en el guard de pérdida redondeada (`L135`).
   - Reproducción previa: `equity=1000.0`, `authorized_risk_pct=0.01`, `atr_ratio=4.0`, `correlation_factor=4.0` (`adjusted_budget=0.625`) aceptaba `0.14` lotes con riesgo `$1.40`.
   - Post-fix: `allowed=False`, `rejection_reason="volume_min_exceeds_risk_budget"`.

2. **Integración `AdaptiveRiskRewardEngine` y eliminación de techo rígido `0.04` (`backend/execution/execution.py:18, 380-403`, `config/settings.json:266, 303, 557`)**
   - `execute_entry()` evalúa `AdaptiveRiskRewardEngine` cuando `tp_price > 0`, `stop_distance > 0` y `not risk_overridden`, rechazando entradas `< 1:2` RR y propagando `target_tp_price` (1:2–1:4) a la orden.
   - `config/settings.json`: actualizado `max_trade_volume_lots` de `0.04` a `0.5` (`EURUSDm`, `EURJPYm`) y `0.2` (`XAUUSDm`).

3. **Preservación de timestamps de noticias (`backend/v3/live_bridge.py:918-919`)**
   - `last_news_events` ahora preserva `published_at_utc` y `received_at_utc` en snapshots de cuenta y globales.

4. **Seguridad y Shadow**
   - `BTCUSDTm` se mantiene exclusivamente en Shadow (`analysis_enabled=true`, `execution_enabled=false`, `orders_sent=0`).
   - `real_trading=DISABLED` y `V3.1C/D` sin modificaciones.

## 2. Validación local y pruebas

- **Reproducción y fix A/B:** verificado (`FIX_A: False 0.0 0.625 1.4 volume_min_exceeds_risk_budget`).
- **Validación 6 mercados (`USTECm`, `US500m`, `US30m`, `XAUUSDm`, `EURUSDm`, `EURJPYm`) en capitales `$50`, `$100`, `$330.61`:** ejecutada sin envío de órdenes reales.
- **Suite completa `python -m pytest -q`:** **`373 passed, 0 failed in 130.81s`**.
- **Codex CLI (`task-5306`, `gpt-6.2-sol`, `high`):** **`APPROVED`** (`85,386` tokens; acumulado R9–R13 focalizada: `619,974` tokens).

## 3. Plan de despliegue controlado en Exness Demo y Rollback

1. **Despliegue (pendiente de autorización explícita del usuario):**
   - Promover únicamente los cambios modulares `V3.1A/B` hacia `xrp-trading-bot` manteniendo `real_trading=DISABLED`, `BTCUSDTm` en Shadow (`execution_enabled=false`) y `enable_v31c_tx=False`.
   - Iniciar `main.py` en Exness Demo (`480694529`) y verificar Dashboard `localhost:8082` HTTP 200.
2. **Rollback inmediato:**
   - Detener `main.py` y restaurar `backups/pre_v31_final_20261205/` (`commit_sha=92e6531`, 309 archivos verificados).
