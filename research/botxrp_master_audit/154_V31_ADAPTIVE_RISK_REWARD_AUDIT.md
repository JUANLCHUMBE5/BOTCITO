# 154 — BOTXRP V3.1: Auditoría de Adaptive Risk/Reward Engine (`1:2`, `1:3`, `1:4`)

**Fecha:** 2026-12-04  
**Módulo experimental:** `backend/risk/adaptive_risk_reward.py` (`AdaptiveRiskRewardEngine`)  
**Estado:** Implementado y probado en entorno experimental (`xrp-trading-bot-exp`); **NO desplegado en Demo activo**.

---

## 1. Reglas Implementadas en `AdaptiveRiskRewardEngine`

- **RR mínimo de entrada:** `1:2` (`min_rr = 2.0`). Entradas sin recorrido estructural suficiente (`available_room_r < 2.0`) son rechazadas con `insufficient_structural_rr_below_min`.
- **Prohibición estricta:** Nunca se reduce artificialmente el Stop Loss para fabricar un RR favorable.
- **RR habitual:** `1:3` (`habitual_rr = 3.0`).
- **RR extendido:** `1:4` (`extended_rr = 4.0`, `runner_eligible = True` para estudiar runners > `4R`) únicamente cuando `regime` es tendencia fuerte, `mtf_alignment_score >= 0.75`, `trend_strength_adx >= 25.0` y existe recorrido estructural >= `4R`.

---

## 2. Backtest Causal Comparativo (`1:2`, `1:2.5`, `1:3`, `1:3.5`, `1:4`)

Ejecutado sobre **583 señales causales** (`3,000` barras M5 reales por símbolo, `60%` IS / `40%` OOS Holdout, costo neto `-0.06R`, sin filtros de sesión):

| RR Objetivo | Trades | Win Rate | Profit Factor | Expectancy Total | Expectancy OOS | Max Drawdown |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`1:2.0`** | `583` | `34.8%` | `0.95` | `-0.031R` | `-0.177R` | `47.67R` |
| **`1:2.5`** | `583` | **`31.9%`** | **`1.02`** | **`+0.013R`** | `-0.209R` | **`36.77R`** |
| **`1:3.0`** | `583` | `28.0%` | `0.95` | `-0.038R` | `-0.288R` | `53.75R` |
| **`1:3.5`** | `583` | `26.2%` | `0.94` | `-0.044R` | `-0.304R` | `59.00R` |
| **`1:4.0`** | `583` | `25.2%` | `0.96` | `-0.028R` | `-0.268R` | `61.22R` |

### Lectura por Símbolo en `RR 1:3.0`:
- `EURUSDm` (`n=96`, `WR 30.2%`, `PF 1.09`, `+0.066R`), `EURJPYm` (`n=93`, `WR 31.2%`, `PF 1.06`, `+0.040R`), `XAUUSDm` (`n=95`, `WR 27.4%`, `PF 1.03`, `+0.026R`), `USTECm` (`n=96`, `WR 28.1%`, `PF 1.00`, `+0.003R`), `US500m` (`n=96`, `WR 25.0%`, `PF 0.83`, `-0.134R`), `US30m` (`n=107`, `WR 26.2%`, `PF 0.73`, `-0.209R`).

---

## 3. Conclusión Empírica (RR Planificado vs RR Efectivo)

- Elevar el TP de `1:2.5` a `1:3` o `1:4` **sin** filtros de sesión y estructura reduce el Win Rate (`34.8% -> 25.2%`) y aumenta el Drawdown (`36.77R -> 61.22R`), ya que el mercado revierte antes de alcanzar `3R–4R` en rangos/sesiones de baja liquidez.
- `1:2.5` obtuvo el mejor PF (`1.02`) y menor Drawdown (`36.77R`) sin filtros; por eso **`AdaptiveRiskRewardEngine`** exige `>= 2R` base y reserva `4R` / runners exclusivamente para `TREND_STRONG` alineado con protección de beneficios (`P7`/trailing).
