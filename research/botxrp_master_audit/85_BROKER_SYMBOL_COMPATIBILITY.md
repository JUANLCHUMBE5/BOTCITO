# 85. Compatibilidad de Mercados, Especificaciones MT5 y Conflicto de Lotaje (`max_trade_volume_lots = 0.04`)

> **Fase 2 — Auditoría Técnica de Broker y Símbolos (Solo Lectura / Sin cambios operativos)**  
> **Restricción vigente respetada:** No se modifica código operativo ni se aumenta el techo `max_trade_volume_lots = 0.04` ni el riesgo.

---

## 1. Fuente de Evidencia y Estado de Conexión

- **Consulta directa MT5 (`MetaTrader5` Python API):** Al momento de la auditoría, el terminal MT5 no tenía sesión IPC activa (`mt5.initialize()` retornó `[-10004, "No IPC connection"]`).
- **Fuente primaria verificada:** Snapshot oficial de MT5 capturado el `2026-12-04T06:05:41Z` en [`mt5_snapshot.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/snapshots/20261204_0105/mt5_snapshot.json).
- **Cuenta auditada:**
  - **Login:** `#480694529` (`Exness-MT5Trial11`, `Exness Technologies Ltd`)
  - **Tipo:** `Standard` (Demo, `trade_mode = 0`, `margin_mode = 2`)
  - **Moneda / Apalancamiento:** `USD` / `1:2000`
  - **Estado en snapshot:** Balance `$301.08`, Equity `$299.84`, Margen usado `$2.16`, Margen libre `$297.68`.
- **Configuración auditada:** [`config/settings.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json), [`backend/execution/execution.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py), [`backend/execution/exchange_client.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/exchange_client.py) y [`backend/services/trader.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/trader.py).

---

## 2. Especificaciones Reales en MT5 (Exness Demo Standard `#480694529`)

### 2.1 Tabla de Especificaciones del Contrato y Costos (`symbol_specs`)

| Símbolo | `contract_size` | `volume_min` | `volume_max` | `volume_step` | `tick_value` | `tick_size` | `point` / `digits` | `spread` (pts / precio / %) | `stops_level` / `freeze_level` | `swap_long` / `swap_short` | `margin_initial` | `bid` / `ask` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`USTECm`** | `1.0` | **`0.05`** | `500.0` | `0.01` | `0.01` | `0.01` | `0.01` / `2` | `90` / `0.90` / `0.0033%` | `0` / `0` | `-620.4` / `0.0` | `0.0` | `27006.85` / `27007.75` |
| **`US30m`** | `1.0` | **`0.05`** | `500.0` | `0.01` | `0.10` | `0.10` | `0.10` / `1` | `13` / `1.30` / `0.0026%` | `0` / `0` | `-105.2` / `0.0` | `0.0` | `50949.3` / `50950.6` |
| **`US500m`** | `1.0` | **`0.14`** | `1000.0` | `0.01` | `0.01` | `0.01` | `0.01` / `2` | `40` / `0.40` / `0.0055%` | `0` / `0` | `-157.8` / `0.0` | `0.0` | `7327.65` / `7328.05` |
| **`XAUUSDm`** | `100.0` | `0.01` | `200.0` | `0.01` | `0.10` | `0.001` | `0.001` / `3` | `200` / `0.20` / `0.0055%` | `0` / `0` | `-461.1` / `0.0` | `0.0` | `3647.883` / `3648.083` |
| **`EURUSDm`** | `100000.0` | `0.01` | `200.0` | `0.01` | `1.00` | `0.00001` | `0.00001` / `5` | `6` / `0.00006` / `0.0055%` | `0` / `0` | `-5.8` / `0.0` | `0.0` | `1.08119` / `1.08125` |
| **`EURJPYm`** | `100000.0` | `0.01` | `200.0` | `0.01` | `0.6221` | `0.001` | `0.001` / `3` | `16` / `0.016` / `0.0092%` | `0` / `0` | `0.0` / `-9.0` | `0.0` | `173.789` / `173.805` |

### 2.2 Equivalencia Monetaria, Margen (`1:2000`) y Riesgo con el SL Configurado (`settings.json`)

| Símbolo | `$/unidad` a `1.00` lot | `$/unidad` a `0.01` lot | Margen est. `0.01` lot (`1:2000`) | Margen est. `volume_min` (`1:2000`) | `fixed_stop_loss_pct` | Riesgo SL teórico a `0.01` lot | Riesgo SL teórico a `0.04` lot | Riesgo SL teórico a `volume_min` | Compatible con `max_trade_volume_lots=0.04` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`USTECm`** | `$1.00` | `$0.01` | `$0.135` | `$0.675` (`0.05`) | `0.40%` | `$1.08` *(no operable)* | `$4.32` *(no operable)* | **`$5.40`** (`0.05`) | **NO (`0.05 > 0.04`)** |
| **`US30m`** | `$1.00` | `$0.01` | `$0.255` | `$1.274` (`0.05`) | `0.40%` | `$2.04` *(no operable)* | `$8.15` *(no operable)* | **`$10.19`** (`0.05`) | **NO (`0.05 > 0.04`)** |
| **`US500m`** | `$1.00` | `$0.01` | `$0.037` | `$0.513` (`0.14`) | `0.40%` | `$0.29` *(no operable)* | `$1.17` *(no operable)* | **`$4.10`** (`0.14`) | **NO (`0.14 > 0.04`)** |
| **`XAUUSDm`** | `$100.00` | `$1.00` | `$1.824` | `$1.824` (`0.01`) | `0.20%` | `$7.30` | `$29.18` | `$7.30` (`0.01`) | **SÍ** (`0.01 <= 0.04`) |
| **`EURUSDm`** | `$100,000` | `$1,000` (`$0.10/pip`) | `$0.541` | `$0.541` (`0.01`) | `0.16%` | `$1.73` | `$6.92` | `$1.73` (`0.01`) | **SÍ** (`0.01 <= 0.04`) |
| **`EURJPYm`** | `$622.10` | `$6.221` (`~$0.062/pip`) | `~$0.541`* | `~$0.541`* (`0.01`) | `0.18%` | `$1.95` | `$7.78` | `$1.95` (`0.01`) | **SÍ** (`0.01 <= 0.04`) |

> **Nota técnica sobre margen en `EURJPYm`:** En `EURJPYm`, la moneda base del contrato es `EUR` (`100,000 EUR` por `1.00` lote). A `1:2000`, el margen de `0.01` lote (`1,000 EUR`) equivale a `0.50 EUR ≈ $0.541 USD` (consistente con el margen observado de `$2.16` en la posición abierta de `0.04` lote en `EURUSDm`). En `exchange_client.py:L387`, `mt5.order_calc_margin()` convierte correctamente a `USD`.

---

## 3. Comparativa: Exness `Standard` (`*m`) vs `Standard Cent` (`*c`)

### 3.1 Verificación en Snapshot Local
- En `mt5_snapshot.json` (`#480694529`, cuenta `Standard`), **solo existen símbolos con sufijo `m`**: `USTECm`, `US30m`, `US500m`, `EURUSDm`, `EURJPYm`, `XAUUSDm`.
- **No hay símbolos `*c` en este snapshot** porque la cuenta `#480694529` es de tipo `Standard`, no `Standard Cent`.

### 3.2 Comparativa Estructural y Equivalencia Monetaria (`0.01` lot)

| Dimensión | Exness `Standard` (`*m`) | Exness `Standard Cent` (`*c`) *(Documentación Exness)* |
| :--- | :--- | :--- |
| **Unidad de cuenta / balance** | `USD` | `USC` (centavos de USD: `$100 USD = 10,000 USC`) |
| **Tamaño de `1.00` lote Forex** | `100,000` unidades base | `1,000` unidades base (`1/100` del lote Standard) |
| **Equivalencia de `0.01` lot en `EURUSD`** | `1,000 EUR` (`$0.10/pip`, `~$1.73` SL `0.16%`) | `10 EUR` (`$0.001/pip`, `~$0.0173` SL `0.16%`) |
| **Equivalencia de `0.01` lot en `XAUUSD`** | `1 oz` (`$1.00` por `$1` mov, `~$7.30` SL `0.20%`) | `0.01 oz` (`$0.01` por `$1` mov, `~$0.073` SL `0.20%`) |
| **Equivalencia de `0.01` lot en `EURJPY`** | `1,000 EUR` (`~$0.062/pip`, `~$1.95` SL `0.18%`) | `10 EUR` (`~$0.00062/pip`, `~$0.0195` SL `0.18%`) |
| **`volume_min` típico Forex / Oro** | `0.01` (`XAUUSDm`, `EURUSDm`, `EURJPYm`) | `0.01` cent lot (`EURUSDc`, `XAUUSDc`, etc.) |
| **Disponibilidad de índices (`USTEC`, `US30`, `US500`)** | Disponibles (`USTECm`, `US30m`, `US500m`) con `volume_min` alto (`0.05` / `0.14`) | **Restringida / condicionada:** la documentación de Exness indica disponibilidad limitada de índices en cuentas Standard Cent (p. ej., `US30` solo en MT5 / Exness Terminal según entidad/región, y otros índices frecuentemente no listados). **Requiere verificación directa en Market Watch de una cuenta Standard Cent real antes de operar.** |

---

## 4. Análisis Exacto del Conflicto: `max_trade_volume_lots = 0.04` vs `volume_min` en Índices

### 4.1 Configuración Actual en `config/settings.json`
Los 6 símbolos tienen `"execution_enabled": true`, `"demo_fixed_lot_enabled": false`, `"min_trade_volume_lots": 0.01` y `"max_trade_volume_lots": 0.04` (`L265, 302, 432, 465, 556, 656`), mientras `mt5.demo_risk_sized_lots = true` (`L104`) y `trade_amount_usdt = 25.0`.

### 4.2 Flujo Exacto en `backend/execution/execution.py`
Cuando el bot intenta abrir una posición en `USTECm`, `US30m` o `US500m` dentro de `OrderExecutor.build_entry_plan` (`backend/execution/execution.py:L228-291`):

1. **Cálculo del mínimo efectivo (`L244`):**
   ```python
   minimum = max(float(spec.get("volume_min", 0.0)), configured_min_lot)
   ```
   - `USTECm`: `max(0.05, 0.01) = 0.05`
   - `US30m`: `max(0.05, 0.01) = 0.05`
   - `US500m`: `max(0.14, 0.01) = 0.14`

2. **Lectura del techo duro (`L245-247`):**
   `hard_max_lot = 0.04` (`max_trade_volume_lots`).

3. **Cálculo por riesgo y recorte por techo (`L272-285`):**
   - Con `demo_risk_sized_lots = True`, `trade_volume_lots` (`0.18` / `0.50`) se ignora y `risk_sized_quantity = risk_budget / loss_per_lot` da un lote `> 0.04`.
   - En `L284-285`:
     ```python
     if hard_max_lot > 0:
         quantity = min(quantity, self.client.normalize_amount(self.symbol, hard_max_lot))
     ```
     `quantity` queda fijado en **`0.04`**.

4. **Bloqueo inmediato por conflicto `minimum > hard_max_lot` (`L287-290`):**
   ```python
   if quantity < minimum:
       if hard_max_lot > 0 and minimum > hard_max_lot + 1e-9:
           self.last_execution_error = f"lote mínimo del broker {minimum:.4f} supera tope {hard_max_lot:.4f}"
           return None
   ```
   - Como `0.04 < 0.05` (`USTECm`, `US30m`) y `0.04 < 0.14` (`US500m`), `build_entry_plan` **aborta y retorna `None` en el 100% de los intentos**.
   - [`trader.py:L1444`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/trader.py#L1444) registra el rechazo como:
     `Plan no viable: lote mínimo del broker 0.0500 supera tope 0.0400` (o `0.1400` en `US500m`).

5. **Por qué sí hay deals históricos de índices en `mt5_snapshot.json`:**
   En `history_deals` del snapshot (`20261204_0105`), se observan operaciones pasadas de `USTECm` (`0.05–0.22`), `US30m` (`0.05–0.12`) y `US500m` (`0.38–0.85`). Esos trades se ejecutaron **antes** de que se aplicara el tope `max_trade_volume_lots = 0.04`. Con `0.04` activo, los 3 índices son **matemáticamente inoperables** en Demo Standard.

---

## 5. Recomendaciones Sin Modificar `0.04` ni Aumentar el Riesgo

1. **Mantener intacto `max_trade_volume_lots = 0.04`:** Respetar el techo duro de `0.04` lotes en la cuenta Standard actual.
2. **Deshabilitar explícitamente los 3 índices en cuenta Standard (`USTECm`, `US30m`, `US500m`):** Mientras `max_trade_volume_lots <= 0.04`, tener `"execution_enabled": true` en estos 3 símbolos genera evaluación innecesaria de velas/ML/RAG y rechazos garantizados en `execution.py:L288-290`. Conviene marcarlos como inactivos para Standard (o añadir en el futuro un pre-check de compatibilidad `volume_min <= max_trade_volume_lots` al arranque).
3. **Operar en Standard solo símbolos con `volume_min = 0.01` compatibles con `0.04`:**
   - **`EURUSDm` y `EURJPYm`** (`volume_min = 0.01`, riesgo SL `~$1.73` y `~$1.95` a `0.01` lot) son los únicos pares del Top 6 plenamente compatibles con `<= 0.04` y riesgo controlado en cuentas de `$100–$300`.
   - **`XAUUSDm`** (`volume_min = 0.01`) es técnicamente compatible con `0.04`, pero a `0.01` lot ya arriesga `~$7.30` (con SL `0.20%`) y `~$11.45` en promedio histórico (`2.4%–3.8%` de `$300`, y `7.3%–22.9%` de `$50–$100`), por lo que en capital pequeño requiere restricción estricta a `0.01` o migración a Cent.
4. **Evaluación de `Standard Cent` (`*c`) si se busca escalar capital pequeño (`$50–$200`) o probar índices:**
   - Para `EURUSDc`, `EURJPYc` y `XAUUSDc`, el factor `1/100` permite dimensionar riesgo `<= 1%–2%` sin violar `volume_min = 0.01`.
   - Para índices (`USTEC`, `US30`, `US500`), **no asumir disponibilidad ni `volume_min` en Standard Cent**: verificar primero en el Market Watch de una cuenta Standard Cent real en MT5 qué símbolos `*c` existen y cuáles son sus `volume_min` y `contract_size` reales.
