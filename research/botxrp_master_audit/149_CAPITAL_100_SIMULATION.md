# 149 — Simulación de Capital `$50–$500` (Prioridad `$100`)

**Fuente:** Simulación directa con `SymbolAdaptiveSizingEngine` usando especificaciones reales de Exness Standard (`MT5Trial11`) y riesgos `0.5%`, `1.0%`, `2.0%` (`orders_sent = 0`).

---

## 1. Matriz de Operabilidad (`$100` Escenario Principal y Comparativa)

| Capital | USTECm (`SL 40pt`, `vmin 0.05`) | US30m (`SL 40pt`, `vmin 0.05`) | US500m (`SL 12pt`, `vmin 0.14`) | XAUUSDm (`SL $10`, `vmin 0.01`) | EURUSDm (`SL 18p`, `vmin 0.01`) | EURJPYm (`SL 25p`, `vmin 0.01`) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`$50`** | NO (`vmin` > riesgo) | NO (`vmin` > riesgo) | NO (`vmin` > riesgo) | NO (`vmin` > riesgo) | NO (`vmin` > riesgo) | NO (`vmin` > riesgo) |
| **`$60`** | NO (`vmin` > riesgo) | NO (`vmin` > riesgo) | NO (`vmin` > riesgo) | NO (`vmin` > riesgo) | NO (`vmin` > riesgo) | NO (`vmin` > riesgo) |
| **`$90` (`2%`)** | NO (`$2.00 > $1.80`) | NO (`$2.00 > $1.80`) | **OK `0.14` (`$1.68`)** | NO (`$10 > $1.80`) | **OK `0.01` (`$1.80`)** | **OK `0.01` (`$1.56`)** |
| **`$100` (`2%`)** | **OK `0.05` (`$2.00`)** | **OK `0.05` (`$2.00`)** | **OK `0.14` (`$1.68`)** | **NO (`$10 > $2.00`)** | **OK `0.01` (`$1.80`)** | **OK `0.01` (`$1.56`)** |
| **`$100` (`1%`)** | NO (`$2.00 > $1.00`) | NO (`$2.00 > $1.00`) | NO (`$1.68 > $1.00`) | NO (`$10 > $1.00`) | NO (`$1.80 > $1.00`) | NO (`$1.56 > $1.00`) |
| **`$150` (`2%`)** | **OK `0.05` (`$2.00`)** | **OK `0.05` (`$2.00`)** | **OK `0.14` (`$1.68`)** | NO (`$10 > $3.00`) | **OK `0.01` (`$1.80`)** | **OK `0.01` (`$1.56`)** |
| **`$200` (`1%`/`2%`)** | **OK `0.05` (`$2.00`)** | **OK `0.05` (`$2.00`)** | **OK `0.14` (`$1.68`)** | NO (`$10 > $4.00`) | **OK `0.01` (`$1.80`)** | **OK `0.01` (`$1.56`)** |
| **`$300` (`1%`/`2%`)** | **OK `0.05` (`$2.00`)** | **OK `0.05` (`$2.00`)** | **OK `0.14` (`$1.68`)** | NO (`$10 > $6.00`) | **OK `0.01` (`$1.80`)** | **OK `0.01` (`$1.56`)** |
| **`$500` (`2%`)** | **OK `0.05` (`$2.00`)** | **OK `0.05` (`$2.00`)** | **OK `0.14` (`$1.68`)** | **OK `0.01` (`$10.00`)** | **OK `0.01` (`$1.80`)** | **OK `0.01` (`$1.56`)** |

---

## 2. Conclusión Clave para `$100`

- En **`$100` Exness Standard al `2%` (`$2.00`/trade)**, **5/6 mercados son operables** (`USTECm`, `US30m`, `US500m`, `EURUSDm`, `EURJPYm`) con margen requerido `< $1.30` por operación y riesgo efectivo `<= $2.00`.
- **`XAUUSDm` es incompatible en `$100` Standard** (`0.01` lote arriesga `~$10 = 10%`), requiriendo `$500+` Standard o cuenta Cent (`XAUUSDc`).
- Al `0.5%` (`$0.50`) o `1.0%` (`$1.00`), **`$100` Standard no permite ningún instrumento** con SL técnicos estándar -> requiere `2.0%` en Standard o cuenta Cent.
