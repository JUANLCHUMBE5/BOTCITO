# Handoff Report — Explorer Survey 1
**Scope**: R1 (Corrección Matemática de PnL en Pares JPY) & R4 (Techo Global Inviolable de 8 Posiciones en Cuenta)
**Files Evaluated**: `backend/risk/risk.py`, `backend/services/position_evaluator.py`, `backend/controllers/web_server.py`, `backend/execution/execution.py`

---

## 1. Observation

### 1.1 `backend/risk/risk.py`
1. **`calculate_position_metrics` (líneas 91-116)**:
   ```python
   def calculate_position_metrics(
       current_price: float,
       position: Position | None,
       contract_size: float = 1.0,
   ) -> tuple[float, float, float, float, float]:
       """Calcula margen usado, costo, nocional, PnL flotante y % de PnL de una posición abierta."""
       if position is None:
           return 0.0, 0.0, 0.0, 0.0, 0.0

       current_notional = position.quantity * contract_size * current_price
       unrealized_pnl = (
           current_notional - position.cost_usdt
           if position.side == "LONG"
           else position.cost_usdt - current_notional
       )
       # Corrección de divisa: para pares donde la divisa de cotización es JPY (ej. USDJPYm),
       # unrealized_pnl y current_notional están denominados en JPY.
       # Se convierten a USD dividiendo entre el tipo de cambio actual (1 USD = current_price JPY).
       if "JPY" in position.symbol.upper() and current_price > 0:
           unrealized_pnl = unrealized_pnl / current_price
           current_notional = current_notional / current_price

       margin_used = position.margin_used_usdt if position.margin_used_usdt > 0 else position.cost_usdt
       unrealized_pct = (unrealized_pnl / margin_used * 100) if margin_used > 0 else 0.0
       return margin_used, position.cost_usdt, current_notional, unrealized_pnl, unrealized_pct
   ```
   - **Hallazgo 1.1.1**: En pares JPY (como `USDJPYm`), `position.cost_usdt` almacena el producto `quantity * contract_size * entry_price` (línea 284 de `backend/execution/execution.py`), el cual está en Yenes (ej. 0.02 * 100,000 * 155.00 = 310,000 JPY).
   - **Hallazgo 1.1.2**: Si `position.margin_used_usdt <= 0`, la línea 113 hace fallback a `position.cost_usdt` (310,000 JPY). Al calcular `unrealized_pct = unrealized_pnl / margin_used * 100`, divide dólares reales (+2.16 USD) entre 310,000 JPY, arrojando un porcentaje erróneo de `0.0007%` en lugar de `~21.6%`.
   - **Hallazgo 1.1.3**: El segundo valor retornado en la tupla es `position.cost_usdt`, el cual no está normalizado a USD cuando el símbolo cotiza en JPY.

2. **`calculate_potential_loss` (líneas 166-173)**:
   ```python
   def calculate_potential_loss(
       entry_price: float,
       stop_loss_price: float,
       contract_size: float,
       quantity: float,
   ) -> float:
       """Pérdida bruta estimada si el SL se ejecuta exactamente al precio solicitado."""
       return abs(entry_price - stop_loss_price) * max(0.0, contract_size) * max(0.0, quantity)
   ```
   - **Hallazgo 1.1.4**: Devuelve la pérdida en la divisa de cotización. En USDJPY, retorna Yenes (ej. 600 JPY) en vez de USD (ej. 600 / 155.00 = 3.87 USD).

3. **`reserve_portfolio_entry` (líneas 52-70)**:
   ```python
   def reserve_portfolio_entry(
       self,
       open_positions: int,
       maximum: int,
       score: float,
       second_min_score: float,
       second_requires_protected: bool,
       third_min_score: float,
       third_requires_protected: bool,
       existing_positions_protected: bool,
   ) -> tuple[bool, str]:
       """Reserva atómica por nivel; incluye entradas simultáneas aún pendientes con techo estricto."""
       with self.lock:
           occupied = open_positions + self.pending_entries
           if occupied >= maximum:
               return False, f"límite de posiciones simultáneas ({occupied}/{maximum})"
           self.pending_entries += 1
           return True, ""
   ```
   - **Hallazgo 1.1.5**: No impone explícitamente el techo estricto e inviolable de 8 operaciones de la cuenta (`occupied >= 8` o `min(maximum, 8)`). Si la configuración pasara un valor mayor o no se controlara, no hay salvaguarda a nivel de motor de riesgo.
   - **Hallazgo 1.1.6**: Los parámetros `second_requires_protected`, `second_min_score`, `third_requires_protected`, `third_min_score` y `existing_positions_protected` no están evaluando la flexibilización de entradas de alta convicción (`score >= second_min_score`), lo que en versiones previas o llamadas desde `trader.py` arriesga rechazar señales de alta convicción bajo el límite de 8.

---

### 1.2 `backend/services/position_evaluator.py`
1. **`_contract_units` (líneas 42-45)**:
   ```python
   def _contract_units(position: Position) -> float:
       denominator = position.entry_price * max(position.quantity, 1e-12)
       contract_size = position.cost_usdt / denominator if denominator > 0 else 0.0
       return max(0.0, position.quantity * contract_size)
   ```
   - Retorna correctamente el total de unidades nominales base (ej. 0.02 * 100,000 = 2,000 USD).

2. **`_apply_small_profit_protection` (líneas 60-213)**:
   - **Líneas 76-89**:
     ```python
     peak_pnl = (
         (favorable_price - position.entry_price) * units
         if position.side == "LONG"
         else (position.entry_price - favorable_price) * units
     )
     current_pnl = (
         (current_executable - position.entry_price) * units
         if position.side == "LONG"
         else (position.entry_price - current_executable) * units
     )
     if "JPY" in position.symbol.upper() and current_executable > 0:
         peak_pnl /= current_executable
         current_pnl /= current_executable
     ```
     Aquí `peak_pnl` y `current_pnl` sí se dividen por `current_executable`.
   - **Líneas 98-101**:
     ```python
     if (
         position.favorable_peak_at is None
         or peak_pnl >= position.favorable_peak_pnl_usd + max(improvement, 0.01)
     ):
         position.favorable_peak_pnl_usd = max(position.favorable_peak_pnl_usd, peak_pnl)
         position.favorable_peak_at = now.isoformat()
     ```
     `position.favorable_peak_pnl_usd` guarda el valor en USD.
   - **CRÍTICO 1.2.1 — Bloqueo de Activación de Profit Lock (líneas 108-125)**:
     ```python
     if activation <= 0:
         r_multiple = config.value_for_symbol(
             position.symbol,
             "profit_lock_r_multiple",
             config.profit_lock_r_multiple,
         )
         initial_sl_dist = (
             abs(position.entry_price - position.stop_loss_price)
             if not position.breakeven_armed
             else 0.0
         )
         r_initial_usd = initial_sl_dist * units
         atr_pct = max(float(row.get("atr_pct", 0.0)), 1e-6)
         atr_usd = position.entry_price * atr_pct * units
         activation = max(r_initial_usd * r_multiple, atr_usd * 1.0)

     if activation <= 0 or position.favorable_peak_pnl_usd < activation:
         return current_pnl, False
     ```
     Para pares JPY: `initial_sl_dist` está en Yenes (ej. 0.150 JPY = 15 pips).
     `r_initial_usd = 0.150 * 2000 = 300 JPY`.
     `atr_usd = 155.00 * 0.002 * 2000 = 620 JPY`.
     `activation` queda calculado en **620 JPY**.
     Luego, la condición `position.favorable_peak_pnl_usd < activation` compara dólares reales (ej. **$2.16 USD**) contra **620**!
     Como $2.16 es infinitamente menor que 620, **el profit lock NUNCA se activa para USDJPYm** cuando `activation <= 0` (o si `profit_lock_activation_usd` viene en modo auto).
   - **CRÍTICO 1.2.2 — Distorsión de Banda de Respiración ATR (líneas 158-163)**:
     ```python
     atr_val = float(row.get("atr_14", 0.0)) if hasattr(row, "get") else 0.0
     if atr_val > 0 and units > 0:
         breath_mult = 2.5 if "XAU" in getattr(position, "symbol", "") else 1.0
         min_breath_usd = atr_val * breath_mult * units
         dynamic_floor_usd = min(dynamic_floor_usd, max(floor_base_usd, peak - min_breath_usd))
     ```
     `atr_val` para USDJPY es en Yenes (ej. 0.15).
     `min_breath_usd = 0.15 * 1.0 * 2000 = 300 JPY`.
     Al restar `peak - min_breath_usd`, resta 300 a $2.16 USD, dando **-297.84 USD**, arruinando el piso dinámico (`dynamic_floor_usd`).
   - **CRÍTICO 1.2.3 — Piso de Precio Ineficaz (líneas 166-171)**:
     ```python
     if position.side == "LONG":
         floor_price = position.entry_price + floor_usd / units
         position.stop_loss_price = max(position.stop_loss_price, floor_price)
     else:
         floor_price = position.entry_price - floor_usd / units
         position.stop_loss_price = min(position.stop_loss_price, floor_price)
     ```
     `floor_usd` está en USD (ej. $1.00 USD). `units = 2000`.
     `floor_usd / units = 1.00 / 2000 = 0.0005`.
     Para USDJPY, `position.entry_price` es 155.00 JPY.
     Al sumarle `0.0005`, mueve el Stop Loss a **155.0005** (apenas 0.05 pips), lo que representa una ganancia asegurada de **$0.0066 USD (menos de 1 centavo)** en vez de $1.00 USD.
     Para fijar $1.00 USD en USDJPY, el delta de precio requerido en Yenes es:
     $$\Delta P_{JPY} = \frac{\text{floor\_usd} \times \text{current\_price}}{\text{units}} = \frac{1.00 \times 155.00}{2000} = 0.0775\text{ JPY (7.75 pips)}$$
     El Stop Loss real debería situarse en `155.0775`, no en `155.0005`.
   - **Líneas 453-456 y 587-590**:
     En `evaluate_long_position` y `evaluate_short_position`, `current_pnl` para el chequeo de agotamiento de momentum sí divide entre `price`:
     ```python
     units = _contract_units(position)
     current_pnl = (price - position.entry_price) * units if units > 0 else 0.0
     if "JPY" in position.symbol.upper() and price > 0:
         current_pnl /= price
     ```
     Esto confirma que las salidas por agotamiento (a $0.75 y $3.00 USD) ya usan dólares reales.

---

### 1.3 `backend/controllers/web_server.py`
1. **`_handle_api_status` (líneas 206-367)**:
   - **Línea 231**:
     ```python
     pos = self.storage.get_open_position(trader.account.name, trader.symbol)
     ```
     Solo consulta una única posición abierta por trader. Cuando existan multi-posiciones en el mismo símbolo (R2/R3), solo mostrará la primera o una de ellas.
   - **Líneas 237-242**:
     ```python
     contract_size = trader.client.get_contract_size(pos.symbol)
     _, _, _, pnl, pnl_pct = calculate_position_metrics(
         current_price,
         pos,
         contract_size,
     )
     ```
     Recibe `pnl` de `calculate_position_metrics`. Gracias al ajuste en `calculate_position_metrics`, este PnL ya sale en USD, pero `pos.margin_used_usdt` debe estar en USD para que `pnl_pct` sea coherente.
   - **CRÍTICO 1.3.1 — Cálculo Erróneo de Riesgo Monetario en JPY (líneas 264-267)**:
     ```python
     # Riesgo monetario
     sl_distance = abs(current_price - pos.stop_loss_price) if pos.stop_loss_price > 0 else 0.0
     sl_distance_pct = (sl_distance / current_price * 100) if current_price > 0 else 0.0
     max_loss_usd = sl_distance * pos.quantity * contract_size
     account_risk_pct = (max_loss_usd / max(total_balance, 0.01) * 100) if total_balance > 0 else 0.0
     ```
     Para USDJPYm: `sl_distance` está en Yenes (ej. 0.300 JPY = 30 pips).
     `max_loss_usd = 0.300 * 0.02 * 100,000 = 600 JPY`.
     En el dashboard web se serializa como `"max_loss_usd": 600.0` y en una cuenta de $1,000 USD arroja `"account_risk_pct": 60.0%` en lugar del **0.39%** real (600 / 155.00 = $3.87 USD / $1000 = 0.39%).
   - **Líneas 292-301**:
     ```python
     positions_list.append({
         ...
         "pnl": round(pnl, 4),
         "pnl_pct": round(pnl_pct, 2),
         ...
         "max_loss_usd": round(max_loss_usd, 2),
         ...
         "account_risk_pct": round(account_risk_pct, 1),
     })
     ```
     La visualización en la UI depende directamente de `pnl` y `max_loss_usd`.

---

## 2. Logic Chain

1. *De la Observación 1.1.1 y 1.1.2*: Cuando la divisa de cotización es JPY, la fórmula estándar de futuros/forex $(P_{actual} - P_{entrada}) \times \text{cantidad} \times \text{tamaño\_contrato}$ genera el resultado en la divisa secundaria (JPY). En la paridad USD/JPY, el tipo de cambio indica cuántos Yenes vale 1 Dólar ($1\text{ USD} = P\text{ JPY}$). Por ende, para convertir cualquier monto expresado en JPY a USD se debe dividir entre el precio de mercado actual $P$.
2. *De la Observación 1.2.1*: Al calcular la activación del Profit Lock en `_apply_small_profit_protection`, la distancia del Stop Loss (`initial_sl_dist`) y el ATR (`atr_usd`) se computan en Yenes porque los precios de las velas de USDJPY están en Yenes. Como `position.favorable_peak_pnl_usd` ya está normalizado en USD, la comparación `peak_pnl_usd < activation_jpy` compara magnitudes incompatibles (dólares vs yenes), imposibilitando que el bot asegure ganancias en pares JPY.
3. *De la Observación 1.2.2 y 1.2.3*: De igual forma, al proyectar el nuevo Stop Loss para proteger ganancias (`floor_price`), sumar directamente `floor_usd / units` comete un error dimensional (suma centavos de dólar a un precio en yenes). Para que el precio en el gráfico de MT5 refleje el seguro de ganancia deseado en USD, el desplazamiento de precio en yenes debe multiplicarse por la tasa de cambio actual.
4. *De la Observación 1.3.1*: En el servidor web, `max_loss_usd` y `account_risk_pct` calculan la distancia al Stop Loss multiplicada por el nocional sin dividir por el precio en JPY, provocando que el dashboard web muestre un riesgo aparente descomunal (60% en lugar de 0.4%), alarmando al usuario y distorsionando las métricas de la cuenta.
5. *De la Observación 1.1.5 y 1.1.6*: El requisito R4 exige un techo global inviolable de 8 operaciones totales en la cuenta (`occupied = open_positions + pending_entries < 8`). La función `reserve_portfolio_entry` en `risk.py` es el guardián concurrente (protegido por `RLock`) de esta condición. Debe forzar `effective_limit = min(maximum, 8) if maximum > 0 else 8` y además flexibilizar la regla de `second_requires_protected` para no rechazar operaciones de alta convicción (`score >= second_min_score` o setups institucionales) dentro del cupo de 8.

---

## 3. Caveats

1. **Símbolos Afectados**: La corrección aplica a todos los pares que contengan `"JPY"` (ej. `USDJPY`, `USDJPYm`, `EURJPY`, etc.). Para pares directos con USD (`EURUSD`, `GBPUSD`, `XAUUSD`, `USOIL`, `BTCUSD`), la divisa de cotización ya es USD y la división no debe ejecutarse. La regla `if "JPY" in symbol.upper()` aísla con exactitud este comportamiento.
2. **Preservación Total del Oro**: Las reglas y estrategias de `backend/modules/gold/` permanecen 100% intactas. Ningún archivo en `backend/modules/gold/` será modificado ni alterado.
3. **Cero Archivos en `tests/`**: Siguiendo la directiva crítica del usuario y del proyecto, no se crearán archivos en `tests/`. Las verificaciones se realizarán mediante análisis estático y ejecución directa de sintaxis e importación en código de producción.

---

## 4. Conclusion & Recommendations

### 4.1 Recomendaciones Concretas para `backend/risk/risk.py`

#### A. En `calculate_position_metrics` (líneas 91-116):
Asegurar que tanto el PnL no realizado como el margen de respaldo y el porcentaje de PnL estén correctamente convertidos a USD:
```python
def calculate_position_metrics(
    current_price: float,
    position: Position | None,
    contract_size: float = 1.0,
) -> tuple[float, float, float, float, float]:
    """Calcula margen usado, costo, nocional, PnL flotante y % de PnL de una posición abierta en USD."""
    if position is None:
        return 0.0, 0.0, 0.0, 0.0, 0.0

    current_notional = position.quantity * contract_size * current_price
    unrealized_pnl = (
        current_notional - position.cost_usdt
        if position.side == "LONG"
        else position.cost_usdt - current_notional
    )
    cost_usd = position.cost_usdt
    if "JPY" in position.symbol.upper() and current_price > 0:
        unrealized_pnl = unrealized_pnl / current_price
        current_notional = current_notional / current_price
        cost_usd = position.cost_usdt / (position.entry_price if position.entry_price > 0 else current_price)

    margin_used = position.margin_used_usdt if position.margin_used_usdt > 0 else cost_usd
    unrealized_pct = (unrealized_pnl / margin_used * 100) if margin_used > 0 else 0.0
    return margin_used, cost_usd, current_notional, unrealized_pnl, unrealized_pct
```

#### B. En `calculate_potential_loss` (líneas 166-174):
Convertir la pérdida estimada a USD si el símbolo es un par JPY:
```python
def calculate_potential_loss(
    entry_price: float,
    stop_loss_price: float,
    contract_size: float,
    quantity: float,
    symbol: str = "",
) -> float:
    """Pérdida bruta estimada en USD si el SL se ejecuta exactamente al precio solicitado."""
    raw_loss = abs(entry_price - stop_loss_price) * max(0.0, contract_size) * max(0.0, quantity)
    if "JPY" in symbol.upper() and entry_price > 0:
        return raw_loss / entry_price
    return raw_loss
```

#### C. En `reserve_portfolio_entry` (líneas 52-70):
Aplicar el techo inviolable de 8 operaciones globales y flexibilizar `second_requires_protected`:
```python
    def reserve_portfolio_entry(
        self,
        open_positions: int,
        maximum: int,
        score: float,
        second_min_score: float,
        second_requires_protected: bool,
        third_min_score: float,
        third_requires_protected: bool,
        existing_positions_protected: bool,
    ) -> tuple[bool, str]:
        """Reserva atómica por nivel con techo global inviolable de 8 operaciones totales en la cuenta."""
        with self.lock:
            occupied = open_positions + self.pending_entries
            # R4: Techo global inviolable de 8 operaciones totales
            effective_ceiling = min(maximum, 8) if maximum > 0 else 8
            if occupied >= effective_ceiling:
                return False, f"techo global de posiciones alcanzado ({occupied}/{effective_ceiling})"

            # Flexibilización: Si es la 2da o 3ra posición pero tiene alta convicción, no bloquear por BE
            if occupied == 1 and second_requires_protected and not existing_positions_protected:
                if score < second_min_score:
                    return False, f"segunda posición requiere que la previa esté protegida o score >= {second_min_score}"
            if occupied == 2 and third_requires_protected and not existing_positions_protected:
                if score < third_min_score:
                    return False, f"tercera posición requiere protección previa o score >= {third_min_score}"

            self.pending_entries += 1
            return True, ""
```

---

### 4.2 Recomendaciones Concretas para `backend/services/position_evaluator.py`

En `_apply_small_profit_protection` (líneas 60-174):
1. **Normalizar `r_initial_usd` y `atr_usd` para JPY (líneas 114-123)**:
   ```python
   is_jpy = "JPY" in position.symbol.upper()
   if is_jpy and current_executable > 0:
       r_initial_usd /= current_executable
       atr_usd /= current_executable
   ```
2. **Normalizar `min_breath_usd` para JPY (líneas 161-163)**:
   ```python
   if is_jpy and current_executable > 0:
       min_breath_usd /= current_executable
   ```
3. **Ajustar el cálculo de `floor_price` para JPY (líneas 166-171)**:
   ```python
   price_delta = (floor_usd * current_executable / units) if (is_jpy and current_executable > 0) else (floor_usd / units)
   if position.side == "LONG":
       floor_price = position.entry_price + price_delta
       position.stop_loss_price = max(position.stop_loss_price, floor_price)
   else:
       floor_price = position.entry_price - price_delta
       position.stop_loss_price = min(position.stop_loss_price, floor_price)
   ```
4. **Auto-reparación de `favorable_peak_pnl_usd` heredado**:
   Si en la base de datos existía un valor heredado en Yenes (ej. `favorable_peak_pnl_usd > 50` para un par Forex con 0.02 lotes), dividirlo preventivamente por `current_executable` para evitar que bloquee el seguimiento en USD.

---

### 4.3 Recomendaciones Concretas para `backend/controllers/web_server.py`

1. **En `_handle_api_status` (líneas 231-274)**:
   - Soportar multi-posiciones recuperando todas las posiciones abiertas del símbolo (`self.storage.get_open_positions_for_symbol(trader.account.name, trader.symbol)` o iterando sobre todas las abiertas de la cuenta).
   - **Corrección de `max_loss_usd` (línea 266)**:
     ```python
     max_loss_usd = sl_distance * pos.quantity * contract_size
     if "JPY" in pos.symbol.upper() and current_price > 0:
         max_loss_usd = max_loss_usd / current_price
     account_risk_pct = (max_loss_usd / max(total_balance, 0.01) * 100) if total_balance > 0 else 0.0
     ```

---

## 5. Verification Method

Para verificar independientemente estas conclusiones y cálculos matemáticos:
1. **Inspección de Archivos**:
   - `backend/risk/risk.py`: líneas 91-116, 52-70, 166-173
   - `backend/services/position_evaluator.py`: líneas 60-174, 453-456, 587-590
   - `backend/controllers/web_server.py`: líneas 231-302
2. **Validación de Sintaxis e Importación en Python**:
   ```powershell
   python -c "import backend.risk.risk; import backend.services.position_evaluator; import backend.controllers.web_server; print('Sintaxis y modulos OK')"
   ```
3. **Comprobación Matemática de Conversión JPY**:
   ```python
   # Parámetros: 0.02 lotes USDJPY, entrada 155.00, precio 155.20, contract_size 100,000
   units = 0.02 * 100000 # 2000 USD
   pnl_jpy = (155.20 - 155.00) * 2000 # 400 JPY
   pnl_usd = pnl_jpy / 155.20 # 2.577 USD
   assert 2.57 < pnl_usd < 2.58
   ```
4. **Condición de Invalidación**:
   Si una posición de USDJPYm con 0.02 lotes y balance de $1000 USD reporta `max_loss_usd > 20.00` o `account_risk_pct > 5.0%` con un SL estándar de 15 a 30 pips, la corrección de conversión JPY se considerará fallida o ausente.
