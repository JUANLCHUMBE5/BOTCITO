# 178 — V3.1A: Recuperación Modular de Mercados, Lotajes y Riesgo

**Fecha:** 2026-12-05  
**Repositorio:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Estado:** **BLOCKED** (Pruebas locales PASS; Codex Paquete A/B `REJECTED` por 3 hallazgos en `execution.py` / `symbol_adaptive_sizing.py`)  

## 1. Evidencia de Pruebas Locales (Subagente A)
- **48/48** checks locales aprobados en `USTECm`, `US500m`, `US30m`, `XAUUSDm`, `EURUSDm`, `EURJPYm` (`Decimal` step `0.01`, ×1–×4, RR 1:2–1:4, rechazo por presupuesto insuficiente en `$50`/`$60` sobre `US500m`, y límites de correlación/exposición).
- **10/10** pruebas aisladas (`test_p0_isolated.py`, `test_v31_rr_and_scaling.py`, `test_equity_scaling_risk.py`) sin importar `V3.1C/D`.
- **Warning `loky`:** Benigno (`joblib/externals/loky/backend/context.py:131` busca `wmic.exe`, ausente en Windows 11).

## 2. Hallazgos Codex CLI (`gpt-6.2-sol`, `high`)
1. `XAUUSDm`, `EURUSDm`, `EURJPYm` mantienen techo explícito `0.04` en `config/settings.json` (solo los 3 índices superan `0.04`), y `execution.py:287` puede asignar el mínimo configurado tras normalizar volumen.
2. El path normal de entrada (`execution.py:369`) no aplica `AdaptiveRiskRewardEngine` ni `AdaptivePositionScalingEngine` (permanecen en Shadow en `live_bridge.py:657, 689`).
3. `symbol_adaptive_sizing.py:131` valida el fallback de lote mínimo contra el presupuesto **sin ajustar** en lugar del presupuesto ajustado por volatilidad/correlación (`$1.40 > $0.625` aceptado).
