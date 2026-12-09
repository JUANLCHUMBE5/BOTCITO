# 90 — Reporte de Preparación para Integración V2 (`V2 Integration Readiness Report`)

**Fecha:** 2026-12-04 (America/Lima)  
**Bot Demo activo:** `task-3754` en `xrp-trading-bot` (`trading_mode: "demo"`, `strategy_mode: "zone_bos_retest"`, `6/6` workers, `RAG: 577`, `pytest: 230 passed / 0 failed`, Codex CLI: **APROBADO**)  
**Entorno V2 Shadow:** `xrp-trading-bot-exp` (`pytest: 259 passed / 0 failed`, `test_portfolio_profit.py: 13 passed`, `test_mt5_notion_sync.py: 5 passed`)

---

## 1. Matriz de Componentes: Aprobados, Rechazados y Pendientes

| Componente / Fase | Estado Actual | Veredicto | Evidencia Principal |
| :--- | :--- | :--- | :--- |
| **P0 Base + Hotfix `EURJPYm` (`execution.py:207,369,423,552`)** | Integrado en **Demo** (`task-3754`) | **APROBADO Y EN VIVO (DEMO)** | `230 passed` en `xrp-trading-bot`, Codex CLI **APROBADO**, `0` errores en `EURJPYm`, respaldo `backups/hotfix_eurjpy_20261204/`. |
| **Conflictos `0.04` vs `volume_min` en Índices Standard (`USTECm/US30m=0.05`, `US500m=0.14`)** | Bloqueo activo por `execution.py:287-290` | **RECHAZADO PARA STANDARD `<=$0.04` (Mantener tope)** | Reporte `85`: `0.05–0.14` arriesga `$4.10–$10.19` por trade. En Standard operar solo FX `0.01` (`EURUSDm`, `EURJPYm`) o usar **Standard Cent** (`*c`). |
| **`PortfolioProfitSupervisor P7` + `GlobalProfitTrailingEngine`** | En `xrp-trading-bot-exp` (Shadow) | **APROBADO PARA SHADOW LAB** | Reportes `86` y `87`: mejor combinación en Holdout (`P_Core3 HOLD PF 1.98, Exp +0.439R, Equity $463.82`) y **13/13** pruebas de estrés (`0%` fallos ante gaps, parciales, desconexiones, reinicios). |
| **`AdaptiveStrategyRouter` (`TF + ZBR` sobre `P_Core3`)** | En `xrp-trading-bot-exp` (Shadow) | **APROBADO PARA SHADOW LAB** *(Pendiente Folds 1–3)* | Reporte `86`: supera ampliamente a `Champion` (`HOLD PF 1.86` vs `0.67`), pero `ALL PF=0.92` por Folds 1–3 (`EURUSDm` `-14.59R`, `RANGE_MEAN_REVERT` `-12.64R`). |
| **`AdaptiveCapitalManager`** | En `xrp-trading-bot-exp` (Shadow) | **PENDIENTE DE AJUSTE DE UMBRAL EN SHADOW** | Reduce `MaxDD%` de `28.2%` a `18.2%`, pero su regla `score >= 85` en `RECOVERY` bloqueó `120` señales de `intraday_zbr` (`score=75`). |
| **`RAG Experience 24D`** | En `xrp-trading-bot-exp` (Shadow) | **PENDIENTE DE CALENTAMIENTO DE MEMORIA** | En `P_Core3` en frío vetó `254` candidatos; en `TOP6` preservó mejor capital (`$476.59`, `MDD 12.5%`, `n=75`). |
| **`mt5_notion_sync.py` (Read-Only)** | En `xrp-trading-bot-exp` (Shadow) | **APROBADO PARA SHADOW LAB (READ-ONLY)** | Reporte `88`: `5 passed`, sin llamadas de ejecución, lectura exclusiva de `NOTION_API_KEY` env + sanitización. MCP `mt5-terminal` nativo (`127.0.0.1:22346`) **NO** debe usarse en vivo porque expone herramientas de órdenes. |
| **Escalamiento `$50–$100` a `S/1,130–S/1,230` (`$305+`) en 1–2 sem.** | Investigación cuantitativa (`89`) | **RECHAZADO (Inviable matemáticamente)** | Reporte `89`: con `2–10` trades/día realistas y días sin entradas, `P(>=$305) = 0.0%` en `$50` y `$100` (`1–4` semanas). Al `1%` en Standard Cent, `$50 -> $51.14–$55.58` y `$100 -> $102.08–$111.14` (`0.0%` ruina). |
| **Modo `real` / Despliegue completo V2** | Desactivado | **BLOQUEADO (No autorizado)** | Requiere acumulación de evidencia OOS en Shadow Lab y autorización explícita del operador. |

---

## 2. Resumen de Verificación (`84–89`)

- **FASE 1 (`84`):** Hotfix `EURJPYm` aplicado en `backend/execution/execution.py` con respaldo previo; `230 passed` en `xrp-trading-bot`; Codex CLI **APROBADO**; `task-3754` activo con `6/6` workers sin errores.
- **FASE 2 (`85`):** Confirmado conflicto `0.04` vs `volume_min` de índices (`USTECm/US30m=0.05`, `US500m=0.14`) en Exness Standard.
- **FASE 3 (`86`):** `V2_Core + PortfolioSup_P7` (`P_Core3`) lidera en Holdout (`PF 1.98, +0.439R`); identificados los 3 folds negativos en `TREND_STRONG` (`XAUUSDm`/`EURUSDm` Fold 1–2) y `RANGE_MEAN_REVERT` (`scalping`/`trend_reversal` Fold 3).
- **FASE 4 (`87`):** `P7` supera los 8 escenarios de estrés (`13 passed`, persistencia atómica, idempotencia y reconciliación).
- **FASE 5 (`88`):** Resuelta discrepancia MCP (`127.0.0.1:22346` de MetaQuotes inactivo cuando MT5 cierra y con herramientas de ejecución); `mt5_notion_sync.py` validado read-only (`5 passed`).
- **FASE 6 (`89`):** Simulaciones realistas (`2, 4, 6, 10` trades/día con días `0`) confirman `0.0%` ruina en Standard Cent al `1%–2%`, pero `0.0%` probabilidad de `$305+` en `1–4` semanas con `$50–$100`.
