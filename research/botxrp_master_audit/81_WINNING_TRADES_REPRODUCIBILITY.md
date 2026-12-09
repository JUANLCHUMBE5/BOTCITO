# 81 — Reproducibilidad de las Operaciones Ganadoras en Históricos Independientes

**Fecha:** 2026-12-04  
**Base de evaluación:** `backups/pre_p0_20261204/postgres_backup.json` (`n=35` posiciones cerradas previas de `zone_bos_retest`) + serie OHLCV histórica (`~9` días).

---

## 1. Desempeño Histórico Incondicional de `zone_bos_retest`

Antes de la racha `8/8` del `2026-12-04`, el histórico independiente de `zone_bos_retest` en PostgreSQL (`n=35` posiciones `CLOSED` emparejadas) muestra un perfil **estadísticamente plano**:

| Métrica | Histórico `zone_bos_retest` (`n=35`) | Racha Actual (`n=8`) |
| :--- | :---: | :---: |
| **Win Rate (WR)** | **`40.0%`** (`14W / 21L`) | `100.0%` (`8W / 0L`) |
| **Profit Factor (PF)** | **`1.02`** | `∞` |
| **PnL Neto** | **`+$6.49`** | `+$129.10` |
| **Mean `R`** | **`-0.03R`** | `+0.67R` |
| **Median `R`** | **`-0.19R`** | `+0.70R` |

### Desglose por Dirección y Símbolo en el Histórico (`n=35`)
- **Por dirección:**
  - `LONG` (`n=16`): `WR = 43.8%`, Net `+$138.41`, Mean `+0.37R`.
  - **`SHORT` (`n=19`)**: **`WR = 36.8%`**, Net **`-$131.92`**, Mean **`-0.36R`**.
- **Por símbolo:**
  - `EURJPYm` (`n=8`): `WR = 50.0%`, Net `+$42.18`, Mean `+0.21R`.
  - `USTECm` (`n=6`): `WR = 66.7%`, Net `+$23.24`, Mean `+0.17R`.
  - `EURUSDm` (`n=5`): `WR = 40.0%`, Net `+$11.72`, Mean `+0.09R`.
  - `US500m` (`n=6`): `WR = 33.3%`, Net `-$59.52`, Mean **`-0.40R`**.
  - `US30m` (`n=2`): `WR = 0.0%`, Net `-$16.28`, Mean **`-0.36R`**.

---

## 2. Veredicto de Reproducibilidad

1. **No es reproducible de forma incondicional:** La racha `8/8` (`+$129.10`) **no representa** la esperanza matemática base de `zone_bos_retest` (`PF = 1.02`, `Mean R = -0.03R`, y `SHORT` históricamente negativo en `-0.36R`).
2. **Es reproducible solo bajo condiciones de régimen específicas:**
   - Impulso macro `RISK_OFF` claro en sesión asiática/after-hours con correlación `USTECm ↔ US500m > 0.90` y `EURJPYm ↔ Índices > 0.55`.
   - Entradas limpias en `M5`/`M15` con `MAE < 0.42R` (como en `7/8` trades) y cierre disciplinado antes de la apertura de Londres (`06:00–07:00 UTC`).
3. **Impacto esperado bajo P0 (`max_trade_volume_lots = 0.04`):**
   - Bajo el tope P0 de `0.04` lotes y bucket `EUR_EXPOSURE`, una secuencia idéntica de `+0.67R` promedio en esos mismos movimientos habría generado aproximadamente **`+$25 a +$38` USD** (en lugar de `+$129.10` con lotes `0.10–0.85`), pero reduciendo el riesgo simultáneo agregado desde **`92.7%` del balance** a un rango controlado acorde a una cuenta pequeña.

---

## 3. Recomendaciones Accionables (Sin modificar código operativo sin autorización)

1. **No relajar `max_trade_volume_lots = 0.04` por esta racha:** El PnL de `+$129.10` fue producto de `92.7%` de exposición simultánea en un evento favorable, no de un edge `>3R`.
2. **Mantener el bloqueo de correlación (`US_EQUITY` y `EUR_EXPOSURE`)**: Evitar abrir 5 cortos simultáneos en índices US + 3 en pares EUR durante el mismo impulso.
3. **Evaluar en Shadow Lab (`xrp-trading-bot-exp`) un filtro de régimen/sesión para `SHORT`:** Dado que `SHORT` histórico en `zone_bos_retest` rinde `-0.36R`, exigir alineación `EMA20 < EMA50` en `H1` + límite de `2` posiciones `RISK_OFF` totales para capturar este patrón sin sobreexposición.
