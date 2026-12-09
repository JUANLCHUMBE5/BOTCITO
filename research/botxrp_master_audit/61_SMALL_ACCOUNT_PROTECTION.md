# 61. Protección de Cuentas Pequeñas (Small Account Protection)

> **Problema raíz detectado en `mt5_snapshot.json`:** El bot operó con `risk_budget = $25.00` sobre `$301.08` (`8.3%`/trade), mientras que en Exness Standard los índices US imponen `volume_min` incompatibles con cuentas de `$50` y `$100`.

---

## 1. Diagnóstico Cuantitativo de `volume_min` (Exness Standard vs. Standard Cent)

Con los stops reales observados en las 8 operaciones de `pg_snapshot.json`:

| Instrumento | `volume_min` (Standard) | Riesgo SL @ `volume_min` | `% en $50` | `% en $100` | `% en $200` | `% en $300` | Decisión del Guard (`cap = 3.0%`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`US30m`** | `0.05` | `$10.57` | **`21.1%`** | **`10.6%`** | **`5.3%`** | `3.5%` | **Bloqueado en `$50–$200`** |
| **`USTECm`** | `0.05` | `$8.61` | **`17.2%`** | **`8.6%`** | **`4.3%`** | `2.9%` | **Bloqueado en `$50–$200`** |
| **`US500m`** | `0.14` | `$4.11` | **`8.2%`** | **`4.1%`** | `2.1%` | `1.4%` | **Bloqueado en `$50–$100`** |
| **`EURUSDm`** | `0.01` | `$1.72` | **`3.4%`** | `1.7%` | `0.9%` | `0.6%` | Bloqueado en `$50` Standard; viable `>= $100` |
| **`EURJPYm`** | `0.01` | `$1.88` | **`3.8%`** | `1.9%` | `0.9%` | `0.6%` | Bloqueado en `$50` Standard; viable `>= $100` |

---

## 2. Solución Implementada en `AdaptiveCapitalManager`

1. **Bloqueo duro por `volume_min` (`hard_vmin_risk_cap_pct = 0.03`):**
   - Si el lotaje calculado para `1%` es menor a `volume_min` y forzar `volume_min` implica arriesgar `> 3.0%` de la equidad, `compute_position_size()` **rechaza la orden** (`allowed=False`, motivo explícito).
   - Validado en `test_small_account_blocks_indices_when_volume_min_exceeds_risk_cap`: `$50` y `$100` en `USTECm` son rechazados automáticamente (`23.5%` y `11.8%` de riesgo real).
2. **Soporte nativo para Exness Standard Cent (`account_type = "STANDARD_CENT"`):**
   - En Standard Cent, `1.0` cent-lot equivale a `0.01` standard lot (`cent_scale = 0.01`).
   - Sobre `$50`, un SL de `17.2` pips en `EURUSD` (`$1.72` por `1.0` cent-lot) se dimensiona a **`0.23–0.29` cent-lots**, logrando un riesgo exacto de **`0.79%–1.00%` (`$0.40–$0.50`)** en lugar de `3.4%`.
3. **Regla Operativa por Capital:**
   - **`$50 – $125`:** Usar **Exness Standard Cent** (`EURUSD`, `EURJPY`, `XAUUSD`). No operar índices US en Standard.
   - **`$125 – $220`:** Exness Standard **solo Forex/Oro** (`0.01` lote).
   - **`$300+`:** Exness Standard habilita `US500m` (`0.14`, `~1.4%`) y `USTECm` (`0.05`, `~2.9%` solo con SL ajustado).
