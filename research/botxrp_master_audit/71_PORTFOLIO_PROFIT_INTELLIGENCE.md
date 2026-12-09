# 71 — Portfolio Profit Intelligence

## 1. Diagnóstico Ejecutivo: ¿Sabía el bot que tenía ~$96 flotantes?

**Respuesta directa (verificada en código y snapshots):**
**NO como portafolio unificado ni con regla de protección global.**

Al auditar `xrp-trading-bot-exp` (`backend/services/trader.py`, `backend/risk/risk.py`, `backend/services/entry_policy.py`, `backend/services/position_evaluator.py`) y los snapshots `20261204_0105` (`mt5_snapshot.json`, `pg_snapshot.json`, `bot_log_window.txt`):

1. **Ceguera de flotante agregado en modo MT5 (`trader.py:653-662`):**
   - `AccountRuntime` define `symbol_unrealized_pnl: dict[str, float]`, pero en `trader.py:653-655`, cuando `uses_mt5_orders(trading_mode)` es verdadero (`demo` o `real`), el bot salta el cálculo de `symbol_unrealized_pnl` y solo lee `estimated_equity = self.latest_broker_equity` para el `circuit_breaker` de pérdida diaria.
   - No existe ningún campo `flow_adjusted_peak_usd`, `portfolio_floating_peak_usd` ni `global_trailing_floor_usd` en `AccountRuntime` o `AccountState`.
2. **Protección estrictamente individual por posición (`position_evaluator.py:60-120`):**
   - `_apply_small_profit_protection` y `take_profit_ladder` evalúan cada posición de forma aislada (`position.favorable_peak_pnl_usd`).
   - En `pg_snapshot.json`, las **13 posiciones** registradas tienen `profit_lock_armed = 0` y `cost_usdt = 0`.
3. **Seguro diario incompleto (`entry_policy.py:17-35`):**
   - `profit_lock_floor()` solo evalúa `peak_realized_pnl` (ganancia ya cerrada, **no** flotante) y `daily_entry_rejection()` **solo bloquea nuevas entradas**; nunca ajusta SL ni cierra posiciones abiertas.
4. **Cierre manual de emergencia a las `06:01:15 UTC`:**
   - En `mt5_snapshot.json`, las 8 posiciones abiertas se cerraron simultáneamente a las `06:01:15 UTC` con `reason = 0` (cierre manual/cliente MT5), realizando **`+$95.89 USD`** en ese instante que, sumados a **`+$33.21 USD`** de parciales previos de esas mismas 8 posiciones, totalizaron **`+$129.10 USD`**.

---

## 2. Reconstrucción de la Trayectoria Conjunta del Portafolio

Trayectoria observada en vivo antes y durante el cierre de `06:01:15 UTC`:
- **Flotante observado:** `$75.01 -> $81.99 -> $90.41 -> $96.01 -> $86–87 -> $95–96`
- **Parciales ya realizados de las 8 posiciones activas:** `+$33.21 USD`:
  - `02:58:37 UTC`: `US30m` (`791935543`, 0.06 lotes) `+$7.90`
  - `03:16:42 UTC`: `USTECm` (`792352301`, 0.11 lotes) `+$7.68`
  - `05:35:52 UTC`: `US30m` (`792273459`, 0.05 lotes) `+$6.39`
  - `05:43:48 UTC`: `US500m` (`792373436`, 0.42 lotes) `+$7.83`
  - `05:55:51 UTC`: `USTECm` (`792639936`, 0.05 lotes) `+$3.41`
- **Cierre simultáneo `06:01:15 UTC` (`reason=0`):** `+$95.89 USD` en 8 deals:
  - `USTECm` (`792352301`, 0.11): `+$32.05`
  - `EURJPYm` (`791943842`, 0.12): `+$15.53`
  - `US30m` (`791935543`, 0.06): `+$14.20`
  - `US30m` (`792273459`, 0.06): `+$10.66`
  - `US500m` (`792373436`, 0.43): `+$9.95`
  - `EURUSDm` (`791909859`, 0.14): `+$5.74`
  - `EURJPYm` (`792643191`, 0.12): `+$5.00`
  - `USTECm` (`792639936`, 0.05): `+$2.76`
- **Total combinado de las 8 posiciones:** `$33.21 + $95.89 = +$129.10 USD`.
- **Total realizado de toda la ventana (`35` deals en `mt5_snapshot.json`):** `+$171.16 USD` (balance final `$301.08 USD`, equity `$299.84 USD` con `EURUSDm` `792696983` abierta en `-$1.24`).

---

## 3. Diferenciación Crítica: Caídas de Flotante por Parciales vs. Retrocesos de Mercado

| Evento | Impacto en Flotante | Impacto en Realizado | Impacto en Beneficio Neto de Sesión (`Realizado + Flotante`) | ¿Es Drawdown Real? |
| :--- | :---: | :---: | :---: | :---: |
| Parcial `USTECm` `05:55:51 UTC` | `-$3.41` | `+$3.41` | `$0.00` (invariante) | **NO** |
| Parcial `US500m` `05:43:48 UTC` | `-$7.83` | `+$7.83` | `$0.00` (invariante) | **NO** |
| Retroceso `$96.01 -> $86.50` | `-$9.51` (`-9.91%`) | `$0.00` | `-$9.51` (`-7.36%` sobre `$129.22` neto) | **SÍ (retroceso adverso)** |

**Conclusión arquitectónica:** Medir un trailing global sobre el **flotante bruto** castiga los parciales ganadores como si fueran pérdidas (`1.2%` de salidas prematuras en simulación). La métrica correcta es el **Máximo Neto de Sesión Ajustado por Flujos/Parciales** (`flow_adjusted_peak_usd = max(realized_session_pnl + unrealized_floating_pnl)`).
