# 99 — Readiness y Propuesta de Integración Controlada (`BOTXRP V2.1`)

**Fecha:** 2026-12-04 (America/Lima)  
**Bot Demo activo (intacto):** `task-3754` en `xrp-trading-bot` (`230 passed`, `6/6` workers, `MT5 Open=2`, sin reinicio)  
**Entorno V2.1 Shadow:** `xrp-trading-bot-exp` (`264 passed, 0 failed`, Codex CLI **APROBADO PARA SHADOW LAB**)

---

## 1. Criterios Predefinidos de Promoción (Codex CLI + Plan 22)

Para promover un componente desde **Shadow Lab** hacia **Demo intensiva**:
1. `>= 3` ventanas OOS cronológicas con purga de solapamiento + *holdout* sellado y `>= 100` operaciones OOS efectivas (o muestra histórica suficiente por régimen).
2. `PF neto > 1.0` y `Expectancy neta > 0` con costos reales/estresados, sin deterioro de `MaxDD` frente al Champion.
3. Cero fallos críticos de riesgo/ejecución, lotaje verificado (`max_trade_volume_lots=0.04`), persistencia/idempotencia y rollback probado.

---

## 2. Matriz de Componentes V2.1 (Aprobados, Rechazados, Pendientes)

| Componente | Evidencia (`91–98`) | Estado / Veredicto | Siguiente Acción |
| :--- | :--- | :--- | :--- |
| **P0 + Hotfix `EURJPYm`** | `230 passed`, `task-3754` en vivo (`EURJPYm` + `XAUUSDm`) | **APROBADO Y EN VIVO (DEMO)** | Mantener operando sin cambios. |
| **`PortfolioProfitSupervisor P7` + `GlobalProfitTrailingEngine`** | `13/13` stress tests (`87`), `P_Core3+P7` OOS nov `PF=1.60, +0.272R, MDD 7.4%` (`92`), `+$105.96` (`+78.7%`) vs `P0` (`93`) | **APROBADO PARA INTEGRACIÓN CONTROLADA EN DEMO (CANDIDATO #1)** | Solicitar autorización humana para integrar primero en modo **advisory/observación** y luego protección activa en Demo. |
| **`DashboardQueries.monitoring_summary()` + `/api/monitoring` + `mt5_notion_sync.py`** | `read_only=True`, whitelist + `sanitize_text`, `2 passed` + `5 passed`, Codex **APROBADO PARA SHADOW LAB** (`96`) | **APROBADO PARA INTEGRACIÓN EN DEMO (CANDIDATO #2 — SOLO LECTURA)** | Sin riesgo operativo (`0` órdenes); ideal para monitoreo en vivo tras autorización. |
| **`AdaptiveStrategyRouter (TF + ZBR sobre P_Core3)`** | OOS nov `PF=1.59, +0.273R, MDD 7.4%` (`92`), pero sobre `n=1,946` 40% OOS (`97`) `P_Core3/V2 Core` aún tiene `PF=0.83` (`USTECm 1.05`, `XAUUSDm 1.01`, `EURJPYm 0.65`) | **PENDIENTE (MANTENER EN SHADOW LAB)** | Acumular `>= 100` señales Shadow en vivo en `USTECm` y `XAUUSDm` antes de promover. |
| **`AdaptiveCapitalManager` (`ZBR >= 75` en `RECOVERY` + `enforce_recovery_risk_cap`)** | `10/10` unit tests (`91`), Codex **APROBADO PARA SHADOW LAB**; mejora Holdout de `PF 1.45` (`n=37`) a `V21_ACM_P7_NoRAG PF 1.43` (`n=48, MDD 17.6%`), pero `IS70 PF=0.67` | **PENDIENTE (SHADOW LAB)** | Validar en Shadow en vivo junto con `P_Core3` antes de reemplazar el sizing de Demo. |
| **`RAG Experience 24D` (`min_effective_n=30`, `UCB95 < 0`)** | En `91` degradó Holdout (`PF 1.03` vs `1.43` sin RAG); en `95` `AUC ~0.518` y drift `dim_21` (`0.488`) | **RECHAZADO PARA VETO EN VIVO (SOLO LOGGING SHADOW)** | Mantener únicamente en registro pasivo (`logging-only`) hasta acumular experiencia causal homogénea. |
| **`ML v4` (`HGB` / `LR`)** | `4/6` modelos desaprobados, Concept Drift `0.582 -> 0.521`, Holdout ablation `PF=0.85` (`95`) | **RECHAZADO PARA FILTRO EN VIVO** | Mantener offline; no promover. |
| **`SMC/ICT` (`PDH/PDL`, `Sweep+CHoCH`, `OB+FVG`)** | Global OOS `PF=0.69–0.77` (`-215.2R`); solo `XAUUSDm` positivo (`PF=1.26`, `PDH_PDL 1.54`) (`97`) | **RECHAZADO GLOBAL / PENDIENTE SOLO `XAUUSDm` EN SHADOW** | Seguir observando `PDH_PDL` en `XAUUSDm` dentro de Shadow. |
| **Índices Standard (`USTECm/US30m/US500m`) bajo tope `0.04`** | `vmin 0.05–0.14 > 0.04` (`94`) | **RECHAZADO EN STANDARD `<=$0.04`** | En Standard operar FX `0.01`; usar Standard Cent (`*c`) para `$50–$200`. |
| **Meta `S/1,130–S/1,230` en 1–2 sem. con `$50–$100`** | `P = 0.00%` en frecuencias realistas `2–10/d` (`98`) | **RECHAZADO (Inviable)** | Usar hitos progresivos (`$15/$25/$35/$45`) sin cuotas ni martingala. |

---

## 3. Propuesta de Integración Controlada (Requiere Autorización Separada)

1. **Respaldo previo obligatorio:** snapshot completo de `xrp-trading-bot/backend/`, `config/settings.json` y PostgreSQL.
2. **Paso 1 (Solo lectura, riesgo cero):** integrar `DashboardQueries.monitoring_summary()` + `/api/monitoring` + `mt5_notion_sync.py` (modo `NullNotionPublisher` o `NOTION_API_KEY` env, sin órdenes).
3. **Paso 2 (Protección de ganancias en Demo):** integrar `PortfolioProfitSupervisor P7` primero en modo **log-only** durante 48–72h en Demo para validar sus acciones propuestas (`TIGHTEN_PROTECTION`, `TAKE_PARTIAL`, `CONDITIONAL_CLOSE_ALL`) sin cerrar posiciones automáticamente, y luego activar protección tras revisión.
4. **Rollback inmediato:** mantener `backups/pre_v21_<fecha>/` para revertir en `< 2 minutos` sin cerrar posiciones abiertas en MT5.
