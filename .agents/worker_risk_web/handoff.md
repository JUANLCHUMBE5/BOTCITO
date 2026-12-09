# Handoff Report — WP_Risk_Web (R1 & R4)

**Worker**: worker_risk_web  
**Scope**: R1 (JPY PnL Mathematical Conversion & Profit Lock Fixes) & R4 (Strict 8-Position Global Ceiling & Relaxed second_requires_protected)  
**Owned Files**: `backend/risk/risk.py`, `backend/services/position_evaluator.py`, `backend/controllers/web_server.py`  

---

## 1. Observation

### 1.1 `backend/risk/risk.py`
- **`calculate_position_metrics` (líneas 103-129)**:
  - Anteriormente retornaba `margin_used, position.cost_usdt, current_notional, unrealized_pnl, unrealized_pct`. En pares cotizados en JPY (`USDJPYm`), `position.cost_usdt` contenía el valor en yenes (`quantity * contract_size * entry_price`), por lo que si `margin_used_usdt <= 0`, `margin_used` tomaba cientos de miles de yenes, distorsionando `unrealized_pct` (`0.0007%` en lugar de `~21.6%`).
  - Se implementó:
    ```python
    cost_usd = position.cost_usdt
    if "JPY" in position.symbol.upper() and current_price > 0:
        unrealized_pnl = unrealized_pnl / current_price
        current_notional = current_notional / current_price
        cost_usd = position.cost_usdt / (position.entry_price if position.entry_price > 0 else current_price)

    margin_used = position.margin_used_usdt if position.margin_used_usdt > 0 else cost_usd
    unrealized_pct = (unrealized_pnl / margin_used * 100) if margin_used > 0 else 0.0
    return margin_used, cost_usd, current_notional, unrealized_pnl, unrealized_pct
    ```
- **`calculate_potential_loss` (líneas 180-192)**:
  - Añadido parámetro opcional `symbol: str = ""` para compatibilidad hacia atrás total.
  - Cuando `"JPY" in symbol.upper() and entry_price > 0`, la pérdida bruta calculada en yenes se divide por `entry_price` retornando el valor real en USD.
- **`reserve_entry` & `reserve_portfolio_entry` (líneas 45-81)**:
  - Se estableció el techo inviolable `effective_ceiling = min(maximum, 8) if maximum > 0 else 8`.
  - En `reserve_portfolio_entry`, si `occupied >= effective_ceiling`, se rechaza con mensaje explícito `f"techo global de posiciones alcanzado ({occupied}/{effective_ceiling})"`.
  - Se flexibilizó `second_requires_protected` y `third_requires_protected`: si la señal cuenta con alta convicción (`score >= second_min_score` o `score >= third_min_score`), no se bloquea la orden por falta de protección previa.

### 1.2 `backend/services/position_evaluator.py`
- **`_apply_small_profit_protection` (líneas 60-185)**:
  - Detección de `is_jpy = "JPY" in position.symbol.upper()`.
  - Auto-reparación preventiva para registros heredados con `position.favorable_peak_pnl_usd > 50.0`: se divide por `current_executable` para llevarlo a USD real.
  - Al evaluar la activación dinámica (`activation <= 0`), `r_initial_usd` y `atr_usd` se normalizan dividiendo entre `current_executable` en pares JPY, permitiendo que `favorable_peak_pnl_usd < activation` compare magnitudes en USD.
  - En el cálculo de respiración por ATR (`min_breath_usd`), se divide entre `current_executable` para pares JPY, impidiendo que destruya `dynamic_floor_usd`.
  - En el ajuste del Stop Loss protector (`floor_price`):
    ```python
    price_delta = (
        (floor_usd * current_executable / units)
        if (is_jpy and current_executable > 0)
        else (floor_usd / units if units > 0 else 0.0)
    )
    if position.side == "LONG":
        floor_price = position.entry_price + price_delta
        position.stop_loss_price = max(position.stop_loss_price, floor_price)
    else:
        floor_price = position.entry_price - price_delta
        position.stop_loss_price = min(position.stop_loss_price, floor_price)
    ```
    Esto asegura que el nuevo SL en el par de divisas bloquee matemáticamente la cantidad exacta de dólares fijada por `floor_usd`.

### 1.3 `backend/controllers/web_server.py`
- **`_handle_api_status` (líneas 231-311)**:
  - Se sustituyó la consulta única `get_open_position` por una iteración que utiliza `self.storage.get_open_positions_for_symbol(trader.account.name, trader.symbol)` (con fallback seguro a `get_open_position`), soportando múltiples posiciones activas simultáneas en el mismo activo.
  - Para pares JPY: `max_loss_usd /= current_price` cuando `"JPY" in pos.symbol.upper() and current_price > 0`.
  - `margin_used` se toma directamente normalizado de `calculate_position_metrics`.
  - Como consecuencia, el riesgo monetario (`max_loss_usd`), el porcentaje de riesgo de la cuenta (`account_risk_pct`), el PnL y el equity total reflejan dólares reales en el dashboard.

---

## 2. Logic Chain

1. En pares donde la divisa cotizada es JPY (ej. USDJPYm), un contrato de 0.02 lotes equivale a 2,000 unidades de divisa base (USD). El cálculo directo $(P_{actual} - P_{entrada}) \times \text{unidades}$ arroja unidades de divisa cotizada (Yenes).
2. Como el tipo de cambio cotizado expresa la equivalencia $1\text{ USD} = P\text{ JPY}$, la conversión a dólares estadounidenses requiere dividir entre el precio de mercado ($P$).
3. Al normalizar `cost_usd`, `margin_used`, `r_initial_usd`, `atr_usd` y `min_breath_usd` mediante la división entre la cotización actual en yenes, todas las comparaciones de rentabilidad monetaria dentro del evaluador de posiciones quedan calibradas en USD reales.
4. Para reposicionar el Stop Loss asegurando una ganancia mínima de $X$ dólares, el desplazamiento de precio en yenes debe satisfacer $\Delta P_{JPY} = \frac{X \times P_{actual}}{\text{unidades}}$, garantizando que al ejecutarse el SL la ganancia obtenida sea idéntica a $X$ USD.
5. El techo global de 8 posiciones totales en la cuenta previene sobreexposición del balance. Implementarlo de forma atómica en `reserve_entry` y `reserve_portfolio_entry` mediante `effective_ceiling = min(maximum, 8) if maximum > 0 else 8` asegura que ningún trader supere el cupo máximo de 8 operaciones simultáneas, mientras que la flexibilización de `second_requires_protected` permite aprovechar señales de alta convicción (`score >= second_min_score`).
6. La compatibilidad para multi-posiciones en `web_server.py` garantiza que el dashboard exponga todas las órdenes abiertas por mercado sin sobreescrituras ni omisiones.

---

## 3. Caveats

- **Preservación del Módulo de Oro**: Los archivos en `backend/modules/gold/` (`strategy.py`, `risk_profile.py`, etc.) se mantuvieron 100% intactos sin modificación alguna.
- **Sin archivos en tests/**: En cumplimiento estricto de la directiva del usuario y del proyecto, no se creó ningún archivo en `tests/`.
- **Compatibilidad con otros módulos**: No se realizaron modificaciones en `backend/storage/` ni en `backend/services/trader.py`, respetando la partición de responsabilidades entre workers.

---

## 4. Conclusion

Los requerimientos R1 y R4 han sido implementados en su totalidad en el código de producción:
- El PnL no realizado, margen usado, porcentaje de rentabilidad, riesgo máximo y distancia de stop loss para pares JPY se calculan y visualizan en dólares reales.
- El mecanismo de profit lock para pares JPY ya no se bloquea por incompatibilidad de escalas y proyecta el Stop Loss con el desplazamiento exacto en yenes.
- El techo global estricto de 8 posiciones simultáneas está asegurado atómicamente por `AccountRuntime`.
- El servidor web itera sobre todas las posiciones de cada símbolo reportando el estado completo de la cuenta.

---

## 5. Verification Method

Para verificar independientemente las modificaciones y su validez:

1. **Inspección de Archivos Modificados**:
   - `backend/risk/risk.py`:
     - Líneas 45-51 (`reserve_entry` con techo 8).
     - Líneas 53-81 (`reserve_portfolio_entry` con techo 8 y flexibilización de score).
     - Líneas 103-129 (`calculate_position_metrics` con conversión JPY de PnL, notional, cost_usd y margin_used).
     - Líneas 180-192 (`calculate_potential_loss` con conversión JPY de pérdida a USD).
   - `backend/services/position_evaluator.py`:
     - Líneas 86-93 (`is_jpy`, auto-heal de peak PnL heredado).
     - Líneas 126-129 (`r_initial_usd` y `atr_usd` normalizados en JPY).
     - Líneas 169-171 (`min_breath_usd` normalizado en JPY).
     - Líneas 175-185 (`price_delta` calculado con `current_executable` y asignado a `floor_price`).
   - `backend/controllers/web_server.py`:
     - Líneas 231-236 (iteración sobre `get_open_positions_for_symbol`).
     - Líneas 273-276 (`max_loss_usd /= current_price` para pares JPY).
     - Línea 280 (`margin_used` en USD).

2. **Comprobación Matemática**:
   - 0.02 lotes USDJPYm, entrada 155.00, precio 155.20:
     - $\text{Unidades} = 0.02 \times 100,000 = 2,000$.
     - $\text{PnL}_{JPY} = (155.20 - 155.00) \times 2,000 = 400\text{ JPY}$.
     - $\text{PnL}_{USD} = 400 / 155.20 = 2.577\text{ USD}$.
     - $\text{Cost}_{USD} = 310,000 / 155.00 = 2,000\text{ USD}$.
     - $\text{PnL}\% = 2.577 / 2,000 \times 100 = 0.128\%$.
   - Floor de ganancia $1.00 USD:
     - $\Delta P_{JPY} = (1.00 \times 155.20) / 2,000 = 0.0776\text{ JPY}$.
     - Stop Loss LONG: $155.00 + 0.0776 = 155.0776$.
     - Ganancia en salida: $(155.0776 - 155.00) \times 2,000 / 155.0776 = 155.2 / 155.0776 \approx 1.00\text{ USD}$.
