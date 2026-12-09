# 155 — BOTXRP V3.1: Adaptive Position Scaling Engine (`×1..×4`) y Simulación `$50–$1,000`

**Fecha:** 2026-12-04  
**Módulo experimental:** `backend/risk/adaptive_position_scaling.py` (`AdaptivePositionScalingEngine`)  
**Estado:** Implementado y probado en `xrp-trading-bot-exp`; **NO desplegado en Demo activo (`task-4345` intacto)**.

---

## 1. Integración con Riesgo (`min(riesgo, margen, exposición, correlación, broker)`)

- **Volúmenes candidatos:**
  - `USTECm` / `US30m`: `0.05` (`×1`), `0.10` (`×2`), `0.15` (`×3`), `0.20` (`×4`)
  - `US500m`: `0.14` (`×1`), `0.28` (`×2`), `0.42` (`×3`), `0.56` (`×4`)
  - `XAUUSDm` / `EURUSDm` / `EURJPYm`: `0.01` (`×1`), `0.02` (`×2`), `0.03` (`×3`), `0.04` (`×4`)
- **Calibración estadística obligatoria:** `calibrated_multiplier()` exige `pattern_oos_expectancy_r > 0` y `spread_ratio <= 1.8` antes de solicitar `×2..×4`; patrones no calibrados o con expectancy OOS negativa quedan bloqueados en `×1`.
- **Protección estricta:** Integra `SymbolAdaptiveSizingEngine` + `AdaptiveCapitalManager(enforce_recovery_risk_cap=True)`. Si `×4` excede el presupuesto, degrada (`×4 -> ×3 -> ×2 -> ×1`); si `volume_min` excede el presupuesto, rechaza la entrada.

---

## 2. Simulación por Capital (`$50` a `$1,000`) con Señal de Alta Calidad (`USTECm SL 30pt`, `XAUUSDm SL $10`)

| Capital | `USTECm` (Resultado / Mult / Lote / Riesgo) | `XAUUSDm` (Resultado / Mult / Lote / Riesgo) | Lectura |
| :--- | :--- | :--- | :--- |
| **`$50`** | Rechazada (`×0`, `0.00`, `$1.50 > 2%`) | Rechazada (`×0`, `0.00`, `$10.00 > 2%`) | Requiere Standard Cent |
| **`$60`** | Rechazada (`×0`, `0.00`, `$1.50 > 2%`) | Rechazada (`×0`, `0.00`, `$10.00 > 2%`) | Requiere Standard Cent |
| **`$90`–`$330.61`** | **Aprobada `×1` (`0.05` lote, `$1.50`)** | Rechazada (`×0`, `0.00`, `$10.00 > 2%`) | `×2..×4` bloqueado por techo de riesgo |
| **`$500`–`$1,000`** | **Aprobada `×1` (`0.05` lote, `$1.50`)** | **Aprobada `×1` (`0.01` lote, `$10.00`)** | `AdaptiveCapitalManager` (`RECOVERY` cap) limita a `×1` hasta validar OOS |

---

## 3. Veredicto sobre Multiplicación Adaptativa (`×1..×4`)

- **No es viable ni seguro multiplicar `×2..×4` en cuentas de `$50–$100` Standard**, porque incluso `×1` ya consume entre el `75%` y el `100%` del presupuesto de `2%`.
- Multiplicar volumen **solo** aporta valor en cuentas **`>= $300–$1,000` Standard** (o en Standard Cent) cuando el patrón tiene **expectancy OOS positiva demostrada**, en cuyo caso `AdaptivePositionScalingEngine` escala de `×1` a `×4` sin violar nunca el presupuesto monetario autorizado.
- **Auditoría Codex CLI:** No disponible temporalmente por límite de cuota externa (`try again at 6:56 PM` en `task-4420`), documentado para re-ejecución previa a cualquier despliegue.
