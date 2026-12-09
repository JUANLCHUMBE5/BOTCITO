# 80 — Análisis de Movimiento Correlacionado Simultáneo de los 5 Mercados

**Fecha:** 2026-12-04  
**Ventana del evento:** `2026-12-03 23:00 UTC` a `2026-12-04 06:05 UTC` (`86` barras M5 / `29` barras M15)  
**Gráfico consolidado:** [00_CORRELATED_5MARKETS_TIMELINE.png](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/charts/winning_20261204/00_CORRELATED_5MARKETS_TIMELINE.png)

---

## 1. Dinámica Direccional Simultánea (`23:55 UTC -> 06:00 UTC`)

Los 5 mercados operados cayeron de forma sincronizada durante la sesión asiática (`TOKYO_SYDNEY_SESSION` / `AFTER_HOURS_FUTURES`), configurando un clásico episodio **Risk-Off + fortalecimiento del JPY + debilidad del EUR**:

| Mercado | Apertura `23:55 UTC` | Cierre `06:00 UTC` | Variación % | Rango `[Min, Max]` | Posiciones Cortas Abiertas |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`USTECm`** | `27,590` | `27,011` | **`-2.100%`** | `[26,912 ; 27,718]` | `792352301`, `792639936` (`+$45.90`) |
| **`US500m`** | `7,399.2` | `7,327.4` | **`-0.970%`** | `[7,313.6 ; 7,411.7]` | `792373436` (`+$17.78`) |
| **`US30m`** | `51,131` | `50,942` | **`-0.370%`** | `[50,879 ; 51,194]` | `791935543`, `792273459` (`+$39.15`) |
| **`EURJPYm`** | `174.000` | `173.770` | **`-0.131%`** | `[173.660 ; 174.170]` | `791943842`, `792643191` (`+$20.53`) |
| **`EURUSDm`** | `1.0813` | `1.0811` | **`-0.018%`** | `[1.0804 ; 1.0817]` | `791909859` (`+$5.74`) |

---

## 2. Matrices de Correlación de Retornos Logarítmicos

### 2.1 Ventana del Evento (`M15`, `n=29` barras)
| | `EURUSDm` | `EURJPYm` | `US30m` | `USTECm` | `US500m` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`EURUSDm`** | `1.000` | `0.460` | `0.254` | `-0.033` | `0.101` |
| **`EURJPYm`** | `0.460` | `1.000` | **`0.574`** | **`0.582`** | **`0.623`** |
| **`US30m`** | `0.254` | `0.574` | `1.000` | **`0.763`** | **`0.882`** |
| **`USTECm`** | `-0.033` | `0.582` | `0.763` | `1.000` | **`0.960`** |
| **`US500m`** | `0.101` | `0.623` | `0.882` | `0.960` | `1.000` |

### 2.2 Comparación vs Historia Completa (`M5`, `n=2,506` barras)
- En `M5` histórico completo: `USTECm ↔ US500m = 0.949`, `US30m ↔ US500m = 0.915`, `EURJPYm ↔ US500m = 0.374`, `EURUSDm ↔ EURJPYm = 0.577`.
- **Durante el evento**, el acoplamiento **`EURJPYm ↔ Índices US`** saltó de **`0.374` a `0.623`** (`M15`), confirmando que **`EURJPYm` actuó como proxy de aversión al riesgo (*carry unwind*)**, no como una operación independiente de los índices US.

---

## 3. Concentración de Riesgo de Portafolio (Por qué P0 era indispensable)

Si las 8 posiciones hubieran revertido simultáneamente antes de armar BE:
- **Riesgo inicial agregado:** **`$190.23`** sobre un balance de **`$205.19`** (**`92.7%` del capital en riesgo simultáneo**).
- **Por bucket de correlación:**
  - `US_EQUITY` (`US30m x2`, `USTECm x2`, `US500m x1` = **5 cortos simultáneos**): **`$121.08`** (`59.0%` del balance).
  - `EUR_EXPOSURE` (`EURJPYm x2`, `EURUSDm x1` = **3 cortos simultáneos**): **`$69.15`** (`33.7%` del balance).
- **Conclusión de riesgo:** La ganancia de `+$129.10` provino de una **apuesta macro única altamente concentrada (`SHORT` Risk-Off)**. En un escenario opuesto (rebote tipo *short-squeeze* en `USTECm` tras la caída asiática), el portafolio pre-P0 habría sufrido un drawdown severo; de ahí la criticidad del bucket `EUR_EXPOSURE` y del tope `max_trade_volume_lots = 0.04` activados en P0.
