# 60. Gestión Adaptativa de Capital (Adaptive Capital Management)

> **Módulo experimental:** `xrp-trading-bot-exp/backend/risk/adaptive_capital.py` (`AdaptiveCapitalManager`)
> **Suite de pruebas:** `xrp-trading-bot-exp/tests/test_adaptive_capital.py` (**`7 passed in 2.05s`**)

---

## 1. Arquitectura Integrada (`AdaptiveCapitalManager`)

El módulo unifica cuatro motores deterministas sin martingala ni promediación perdedora:

1. **Capital Protection (`check_capital_protection`):**
   - Límite de pérdida diaria: `3.5%` (`daily_loss_limit_pct = 0.035`).
   - Límite de pérdida semanal: `7.0%` (`weekly_loss_limit_pct = 0.07`).
   - Halt total por drawdown desde pico: `20.0%` (`halt_dd_pct = 0.20`).
   - **Profit Lock** intraday cuando `PnL_dia <= profit_lock_floor_usd`.
2. **Dynamic Position Sizing (`compute_position_size`):**
   - Usa `calculate_potential_loss` (`backend/risk/risk.py`) con `tick_value`, `tick_size` y `jpy_usd_rate`.
   - Escala riesgo base (`1.0%`) por calidad de setup (`[0.60x .. 1.20x]`), volatilidad inversa (`>= 0.50x`), multiplicador anti-martingala de drawdown y *throttle* de ganancia diaria (`0.50x` tras `+8%` diario).
   - Valida margen libre (`margin_safety_fraction = 0.40`).
3. **Drawdown Recovery (`get_recovery_mode`):**
   - Reduce el riesgo progresivamente al profundizarse el drawdown y exige `setup_score >= 85` en `RECOVERY` y `PRESERVATION`.
4. **Capital Scaling (`evaluate_scaling_stage` / `compute_weekly_withdrawal`):**
   - Ajusta cuenta recomendada (`STANDARD_CENT` vs `STANDARD`), habilitación de índices y split de retiro/reinversión.

---

## 2. Tabla de Recuperación Anti-Martingala

| Modo | Condición de Drawdown / Racha | Multiplicador Riesgo | Riesgo Efectivo (base `1.0%`) | Filtro de Calidad |
| :--- | :--- | :---: | :---: | :--- |
| **`NORMAL`** | `DD < 5%` y `< 2` pérdidas seguidas | `1.00x` | `1.00%` | Estándar (`>= 75`) |
| **`NORMAL` (racha)** | `DD < 5%` y `2–3` pérdidas seguidas | `0.75x` | `0.75%` | Estándar |
| **`CAUTION`** | `5% <= DD < 10%` o `>= 4` pérdidas | `0.70x` / `0.50x` | `0.50% – 0.70%` | Selectivo |
| **`RECOVERY`** | `10% <= DD < 15%` | `0.45x` | `0.45%` | **`setup_score >= 85`** |
| **`PRESERVATION`** | `15% <= DD < 20%` | `0.25x` | `0.25%` | **`setup_score >= 85`** |
| **`HALT`** | `DD >= 20%` | `0.00x` | `0.00%` | **Operativa detenida** |

## 3. Validación Experimental (`test_experimental_monte_carlo_adaptive_vs_fixed_3pct`)

Sobre `100` trayectorias bootstrap de `120` cierres cada una extraídas de `pg_snapshot.json`, `AdaptiveCapitalManager` (`base_risk = 1.5%`) obtuvo un **Drawdown Máximo promedio estrictamente menor** que el esquema fijo al `3.0%` sin martingala, preservando la equidad ante rachas adversas.
