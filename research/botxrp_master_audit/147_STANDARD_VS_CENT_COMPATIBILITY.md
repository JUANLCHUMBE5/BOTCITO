# 147 — Compatibilidad Exness Standard vs Standard Cent (`$100`)

**Fuente:** Consulta directa a `mt5.symbols_get()` en `Exness-MT5Trial11` (`CENT_SYMS_VISIBLE: []`) + especificaciones reales de contratos.

---

## 1. Comparación Técnica Standard (`*m`) vs Standard Cent (`*c`)

| Aspecto | Exness Standard (`*m`) | Exness Standard Cent (`*c`) |
| :--- | :--- | :--- |
| **Disponibilidad en cuenta actual** | **6/6** visibles y habilitados (`trade_mode=4`) | **No disponibles** en `MT5Trial11` Standard (`0` símbolos `*c`) |
| **Cobertura de índices US (`USTEC`, `US30`, `US500`)** | **Sí** (`volume_min` `0.05`, `0.05`, `0.14`) | Limitada / ausente en cuentas Cent estándar (requiere verificar servidor Cent específico) |
| **Forex (`EURUSD`, `EURJPY`) y Oro (`XAUUSD`)** | `0.01` lote (`$100,000` / `100 oz`) | `0.01` lote cent = `1/100` del tamaño monetario Standard |
| **Operabilidad con `$100` al `2%` (`$2.00`/trade)** | **5/6 mercados operables** (`USTECm`, `US30m`, `US500m`, `EURUSDm`, `EURJPYm`); **XAUUSDm bloqueado** (`$10` SL = `10%` en `0.01` lote) | Permite `XAUUSDc` y Forex con riesgo `<= $1.00–$2.00`, pero sacrifica índices si no están listados |

---

## 2. Dictamen para Cuenta de `$100`

- **Si el objetivo incluye índices US (`USTECm`, `US30m`, `US500m`) + Forex (`EURUSDm`, `EURJPYm`):** **Exness Standard** permite operar **5/6 mercados** con `$100` al `2%` (`$2.00` riesgo) usando dimensionamiento adaptativo (excluyendo `XAUUSDm` hasta `>= $500`).
- **Si el objetivo exige incluir Oro (`XAUUSD`) con `$50–$100`:** **Exness Standard Cent** es obligatorio para no superar el `2%` de riesgo.
