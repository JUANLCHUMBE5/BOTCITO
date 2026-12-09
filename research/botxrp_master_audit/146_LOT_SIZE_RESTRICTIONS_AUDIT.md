# 146 — Auditoría Profunda de Restricciones de Lotaje (MT5 Real)

**Fuente:** Consulta directa a MetaTrader 5 (`Exness-MT5Trial11`, `480694529`) mediante `symbol_info`, `order_calc_margin` y `order_calc_profit`.

---

## 1. Especificaciones Reales de MT5 por Instrumento

| Símbolo | `volume_min` | `volume_max` | `volume_step` | `contract_size` | `tick_value` | `tick_size` | Divisa Benef. | Margen a `vmin` | Benef. 100 ticks a `vmin` | Tope Actual `0.04` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **USTECm** | **`0.05`** | `500.0` | `0.01` | `1.0` | `0.01` | `0.01` | `USD` | `$0.67` | `$0.05` | **BLOQUEADO** (`0.05 > 0.04`) |
| **US30m** | **`0.05`** | `500.0` | `0.01` | `1.0` | `0.1` | `0.1` | `USD` | `$1.27` | `$0.50` | **BLOQUEADO** (`0.05 > 0.04`) |
| **US500m** | **`0.14`** | `1000.0` | `0.01` | `1.0` | `0.01` | `0.01` | `USD` | `$0.51` | `$0.14` | **BLOQUEADO** (`0.14 > 0.04`) |
| **XAUUSDm** | `0.01` | `200.0` | `0.01` | `100.0` | `0.1` | `0.001` | `USD` | `$1.90` | `$0.10` | Operable (`0.01..0.04`) |
| **EURUSDm** | `0.01` | `200.0` | `0.01` | `100,000.0` | `1.0` | `1e-05` | `USD` | `$0.54` | `$1.00` | Operable (`0.01..0.04`) |
| **EURJPYm** | `0.01` | `200.0` | `0.01` | `100,000.0` | `0.6222` | `0.001` | `JPY` | `$0.54` | `$0.62` | Operable (`0.01..0.04`) |

---

## 2. Demostración de la Asimetría Monetaria del Lote

- **`0.01` lote NO representa el mismo riesgo en todos los mercados:**
  - En **`USTECm`**, `0.05` lotes (`contract_size = 1`) equivalen a **$0.05 por punto** (`40` pts SL = **$2.00** de riesgo).
  - En **`US500m`**, `0.14` lotes (`contract_size = 1`) equivalen a **$0.14 por punto** (`12` pts SL = **$1.68** de riesgo).
  - En **`XAUUSDm`**, `0.04` lotes (`contract_size = 100`) con `$10` de SL equivalen a **$40.00 de riesgo** (20 veces más riesgo que `0.05` lotes de USTECm).
- **Conclusión:** El tope global uniforme `max_trade_volume_lots: 0.04` bloquea el 100% de las entradas en los tres índices estadounidenses sin aportar control real de riesgo monetario en USD.
