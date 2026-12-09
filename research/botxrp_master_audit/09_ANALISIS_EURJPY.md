# 09 — Análisis Especializado de Mercado: `EURJPYm` (Euro / Yen Japonés)

- **Especialista:** `eurjpy-specialist` (Senior Cross-FX & JPY Volatility Quant)
- **Alcance:** Auditoría cuantitativa y operativa basada exclusivamente en evidencia verificada de `research/botxrp_master_audit/DATA_SNAPSHOT.txt` y `config/settings.json` (solo lectura).
- **Estrategia evaluada:** `zone_bos_retest` (02–03 Dic) vs. ventana agregada de 8 días (`26 Nov – 03 Dic 2026`).
- **Veredicto Ejecutivo:** **MANTENER Y OPTIMIZAR (CON RESTRICCIÓN HORARIA ESTRICTA)** — excelente desempeño bidireccional bajo `zone_bos_retest`, pero requiere bloquear Tarde y Noche Lima y controlar riesgo/correlación con `EURUSDm`.

---

## 1. Métricas de Desempeño Verificadas

| Métrica | Ventana 8 días (`NOV26_DEC03`) | Estrategia Actual (`DEC02_DEC03_ZBR`) | Lectura Cuantitativa |
| :--- | :---: | :---: | :--- |
| **Operaciones cerradas (`n`)** | `43` | `16` | **Mayor muestra del Top 6 en `DEC02_DEC03_ZBR`** (`n=16`), aunque aún insuficiente para significancia estadística definitiva. |
| **Rentabilidad neta (`Net PnL`)** | `+$19.19` | `+$51.52` | **MEJOR Net PnL de todo el Top 6 en `DEC02_DEC03_ZBR`** (antes de ZBR acumulaba `-$32.33`). |
| **Profit Factor (`PF`)** | `1.20` | `1.98` | Delgado en 8d; salto muy sólido a casi `2.0` con `zone_bos_retest`. |
| **Expectancy (`Exp`)** | `+$0.45 / trade` | `+$3.22 / trade` | Mejora sustancial bajo ZBR (+7.1x por trade). |
| **Win Rate (`WR`)** | `51.2%` | `62.5%` | Equilibrado y sostenible (no depende de WR extremos >80% como EURUSD). |
| **Average Win (`AvgW`)** | `+$5.22` | `+$10.39` | Captura bien las expansiones direccionales típicas de los cruces JPY. |
| **Average Loss (`AvgL`)** | `-$4.55` | `-$8.73` | Pérdidas controladas en relación a la ganancia media. |
| **Payoff Ratio (`AvgW / |AvgL|`)** | `1.15x` | `1.19x` | **ÚNICO mercado de todo el Top 6 con `AvgW > |AvgL|` en AMBAS ventanas.** Estructura matemática más sana. |
| **Max Drawdown (`MaxDD`)** | `$36.83` | `$33.68` | En 8d `Net/MaxDD = 0.52x` (débil); en ZBR mejora a `1.53x`. |
| **Máx pérdidas consecutivas (`MaxL`)** | `5` | `2` | Racha de 5 pérdidas en 8d exige límite estricto de riesgo por trade (≤ 1.5%–2%). |

---

## 2. Análisis Direccional: LONG vs SHORT

| Dirección | `NOV26_DEC03` (`n` / `WR` / `Net` / `PF`) | `DEC02_DEC03_ZBR` (`n` / `WR` / `Net` / `PF`) | Diagnóstico |
| :--- | :--- | :--- | :--- |
| **LONG** | `n=12` \| `WR=33.3%` \| `Net=+$18.41` \| `PF=1.44` | `n=5` \| `WR=60.0%` \| `Net=+$38.20` \| `PF=2.81` | **Muy fuerte.** Incluso con `WR=33.3%` en 8d fue rentable gracias a recorridos amplios. En ZBR brilla (`PF 2.81`). |
| **SHORT** | `n=31` \| `WR=58.1%` \| `Net=+$0.78` \| `PF=1.01` | `n=11` \| `WR=63.6%` \| `Net=+$13.32` \| `PF=1.43` | En 8d fue breakeven (`PF 1.01`), pero bajo ZBR pasó a ser claramente rentable (`PF 1.43`, `WR 63.6%`). |

**Hallazgo diferencial:** `EURJPYm` es el **único mercado de todo el Top 6 que fue rentable tanto en LONG como en SHORT bajo `zone_bos_retest`** (`PF 2.81` LONG y `PF 1.43` SHORT). Esto le otorga un valor de diversificación estructural muy superior al de `EURUSDm` (95% SHORT) y `XAUUSDm` (negativo en SHORT).

---

## 3. Análisis Horario y de Sesiones (`America/Lima`, UTC-5)

Desglose verificado de `EURJPYm` (`NOV26_DEC03`, `n=43`):

| Sesión (Lima) | Equivalente UTC | `n` | `Net PnL` | `PnL / trade` | Diagnóstico |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Madrugada (`00:00–04:59`)** | `05:00–09:59 UTC` | `2` | `+$1.50` | `+$0.75` | Muestra mínima (apertura temprana Londres / cierre Tokio). |
| **Mañana (`05:00–11:59`)** | `10:00–16:59 UTC` | `26` | `+$41.05` | `+$1.58` | **ÚNICA sesión claramente rentable.** Genera el **214%** del beneficio neto total (Londres + solapamiento NY). |
| **Tarde (`12:00–17:59`)** | `17:00–22:59 UTC` | `7` | `-$13.79` | `-$1.97` | **PEOR sesión.** Baja liquidez EUR tras cierre de Londres + chop de cierre NY. |
| **Noche (`18:00–23:59`)** | `23:00–04:59 UTC` | `8` | `-$9.57` | `-$1.20` | **Negativa** a pesar de ser cruce JPY (rollover + rangos sucios de Tokio para `zone_bos_retest` M1). |

- **Impacto directo del filtro horario:** Tarde + Noche Lima (`12:00–23:59`) destruyeron **`-$23.36`** en 15 trades (`-$1.56/trade`). Actualmente `blocked_utc_hours: [17..22]` bloquea la Tarde, pero **deja abierta la Noche (`23:00–04:59` UTC), donde siguió perdiendo `-$9.57`**.

---

## 4. Temporalidades y Parámetros Actuales (`config/settings.json`)

- **Temporalidad base:** `timeframe: "1m"`, `poll_interval_seconds: 2`, `strategy_mode: "zone_bos_retest"`.
- **Diagnóstico de temporalidad en EURJPY:** `EURJPYm` es un cruce de alta beta (combina volatilidad de EUR/USD y USD/JPY). En `M1` durante Londres/NY ofrece recorridos limpios tras BOS+Retest, pero en Tokio/post-Londres sufre barridos falsos.
- **Hallazgos en los overrides actuales de `EURJPYm`:**
  1. **`fixed_stop_loss_pct: 0.0018` (~31.3 pips a `174.082`) y `take_profit_pct: 0.0028` (~48.7 pips):** Relación R:R teórica sana de `1.56:1`, coherente con el `Payoff Ratio` real observado (`1.15x–1.19x`).
  2. **`breakeven_trigger_pct: 0.0007` (~12.2 pips):** Mucho más funcional que el `0.05` de `XAUUSDm` o `0.0024` de `EURUSDm`. Sin embargo, 12.2 pips en un cruce con volatilidad de 30+ pips puede ser ligeramente prematuro y provocar cierres anticipados en breakeven (posible explicación del `PF 1.01` en SHORT de 8 días).
  3. **`trailing_activation_pct: 0.015` (1.50% ≈ 261 pips!):** **5.4 veces mayor** que `take_profit_pct: 0.0028`. El trailing stop está muerto por diseño.
  4. **`profit_lock_activation_usd: 45.0` / `profit_lock_floor_usd: 30.0`:** Inalcanzables en cuentas de $50–$200.
  5. **`max_initial_loss_usd: 0.0`:** Sin tope monetario.
  6. **Parámetros omitidos (heredan defaults globales):** `reentry_cooldown_minutes: 0.0`, `loss_reentry_cooldown_minutes: 0.0` (sin enfriamiento tras racha de pérdidas `MaxL=5`), y no especifica `exceptional_m1_*`.

---

## 5. Costos, Microestructura y Riesgo Técnico (`exchange_desync_closed`)

- **Bloqueo de evidencia MT5:** La sección 6 de `DATA_SNAPSHOT.txt` (`ESPECIFICACIONES REALES MT5`) está vacía en el snapshot actual; **no hay lectura en vivo verificada de spread medio, swap ni tick value exacto** para `EURJPYm`. Debe verificarse directamente en MT5 antes de pasar a real.
- **Modelado en config:** `open_fee_rate: 0.0`, `spread_limit_pct: 0.0008` (0.08% ≈ **13.9 pips** a `174.08` — demasiado permisivo; permite entrar en plena ampliación de spread de rollover o noticias BOJ/BCE).
- **Evento `exchange_desync_closed`:** `EURJPYm` registra **1 evento en el Top 10 de outliers**:
  - `2026-12-01 09:48:15 | mode=demo | EURJPYm | CLOSE_LONG | qty=0.07 | price=174.082 | pnl=-$14.18`.
  - Aunque mucho menos frecuente que en `XAUUSDm`, confirma que el riesgo de desincronización con MT5 existe también en cruces JPY y debe resolverse a nivel de motor de ejecución.

---

## 6. Riesgo Efectivo en $50 / $100 / $200: Standard vs Standard Cent

**Base de cálculo verificada:**
- Precio observado en `DATA_SNAPSHOT.txt`: `EURJPYm = 174.082` (Dic 01) y `USDJPYm = 160.296` (Sep 01).
- `fixed_stop_loss_pct = 0.0018` -> SL = `0.3133 JPY` = **31.33 pips**.
- Valor por pip en Exness Standard (`1 lote = 100,000 EUR`): `1,000 JPY / USDJPY`. A `USDJPY = 160.30`, `1 pip = $6.24/lote` (`$0.0624/pip` en `0.01 lot`; a `USDJPY = 150`, `$0.0667/pip`).
- Costo de 1 SL completo:
  - A **`0.01 lot` Standard:** `31.33 × $0.0624 ≈ $1.95` (hasta `$2.09` si USDJPY baja a 150).
  - A **`0.02 lot` Standard** (`min_trade_volume_lots` actual): **`$3.91 – $4.18`** (en ZBR el `AvgL` fue `-$8.73` por lotaje dinámico ~0.04–0.05 lots en cuenta demo).
- Contrato Exness Standard Cent: `1/100` de Standard (`0.01 lot cent ≈ $0.02` por SL de 31.3 pips).

| Capital | Standard `0.02 lot` (Actual) SL ≈ `$3.91` (`AvgL ZBR -$8.73`) | Standard `0.01 lot` (Mín. broker) SL ≈ `$1.95` | Standard Cent (Riesgo objetivo `1.5%`–`2.0%`) | Veredicto de Viabilidad |
| :--- | :---: | :---: | :---: | :--- |
| **$50** | `7.8%` / trade (`17.5%` con AvgL ZBR) | `3.9%` / trade | `$0.75–$1.00` (`0.38–0.51 lots cent`) | **Standard: INVIABLE** (>3.9%). **Standard Cent: ÓPTIMO.** |
| **$100** | `3.9%` / trade (`8.7%` con AvgL ZBR) | `1.95%` / trade | `$1.50–$2.00` (`0.77–1.02 lots cent`) | **Standard a `0.01` fijo: LÍMITE SANO (`~2%`).** **Standard Cent: ÓPTIMO.** |
| **$200** | `1.95%` / trade (`4.4%` con AvgL ZBR) | `0.98%` / trade | `$3.00–$4.00` (`1.54–2.05 lots cent`) | **Standard a `0.01`–`0.02`: VIABLE.** **Standard Cent: ÓPTIMO.** |

*Nota de cartera:* Si se operan simultáneamente `EURUSDm` y `EURJPYm` en $100 Standard (`0.01` cada uno), una pérdida correlacionada por shock del EUR equivale a `$1.73 + $1.95 = $3.68` (**3.68% en un solo evento**). Por ello, en cuentas ≤ $200 se requiere `Standard Cent` o límite estricto de 1 posición desprotegida en el bucket `EUR`.

---

## 7. Condiciones de Abstención (No-Trade Rules)

1. **Tarde y Noche Lima (`12:00–23:59` Lima / `17:00–04:59` UTC):** Abstención obligatoria; ambas sesiones acumularon `-$23.36` en 8 días.
2. **Eventos macro BCE y Banco de Japón (BOJ):** ±30 min alrededor de decisiones de tasas BOJ/BCE, conferencias de prensa, CPI Eurozona/Japón y alertas de intervención cambiaria del Ministerio de Finanzas de Japón (MoF).
3. **Spread anormal:** Abstenerse si el spread supera **3.0 pips** (`~0.00018`, frente al `0.0008` actual que permite ~14 pips).
4. **Correlación activa con `EURUSDm`:** Si `EURUSDm` ya tiene una posición abierta no protegida (en riesgo completo) en la misma dirección de EUR, no abrir `EURJPYm` hasta que `EURUSDm` esté en breakeven o cerrada.
5. **Racha de pérdidas:** Tras 2 SL consecutivos en `EURJPYm` en la misma sesión, pausar operaciones por el resto de la jornada (evita escalar hacia `MaxL=5`).

---

## 8. Hipótesis de Mejora (Para Validación Experimental)

1. **H1 — Restricción estricta a sesión Mañana Lima (`05:00–11:59`):** Bloquear `17:00–09:59 UTC` (o permitir únicamente `10:00–16:59 UTC`). En la muestra de 8 días esto habría elevado el Net PnL de `+$19.19` a `+$41.05` (+114%) recortando los 15 trades perdedores de Tarde/Noche.
2. **H2 — Optimización de `breakeven_trigger_pct` y reparación del Trailing:** Evaluar subir `breakeven_trigger_pct` de `0.0007` (~12 pips) a `0.0011–0.0013` (~19–22 pips, ~0.65R) para reducir sacadas prematuras en SHORT, y corregir `trailing_activation_pct` de `0.015` a `0.0020–0.0024` (coherente con `take_profit_pct: 0.0028` o permitir correr la segunda mitad del ladder).
3. **H3 — Cooldown y tope monetario explícito:** Añadir `loss_reentry_cooldown_minutes: 15`, `min_trade_volume_lots: 0.01` y `max_initial_loss_usd` al 1.5%–2.0% del capital.
4. **H4 — Filtro de spread específico para cruce JPY:** Reducir `spread_limit_pct` a `0.0002` (~3.5 pips) para evitar ejecuciones caras en transiciones de sesión.

---

## 9. Backtesting Requerido Antes de Capital Real

1. **Muestra mínima robusta:** ≥ 250 trades out-of-sample (12–18 meses de datos M1/M5/M15/H1 de Exness para `EURJPYm`), incluyendo episodios de alta volatilidad del Yen (intervenciones BOJ / carry-trade unwind).
2. **Test de sensibilidad de `breakeven_trigger_pct`:** Barrido entre `0.0007`, `0.0010`, `0.0013` y `0.0016` midiendo impacto en `WR`, `Payoff`, `PF` y `MaxDD` por separado para `LONG` y `SHORT`.
3. **Evaluación de correlación de portafolio (`EURUSDm` + `EURJPYm`):** Medir Drawdown conjunto y correlación de retornos diarios con y sin bloqueo de bucket `EUR` (`max_unprotected_per_bucket: 1`).
4. **Costos reales:** Incorporar spread variable por hora de Exness Standard + slippage de 0.5–1.0 pip y swap overnight.
5. **Criterios de aprobación (Go/No-Go):** `PF >= 1.35`, `Payoff >= 1.10x`, `Expectancy >= +0.15R`, `MaxDD <= 15%`, y rentabilidad positiva en ambos lados (`LONG` y `SHORT`) en walk-forward.

---

## 10. Recomendación Explícita

> **DECISIÓN: MANTENER Y OPTIMIZAR (CON RESTRICCIÓN HORARIA)** — operar **solo en Mañana Lima (`05:00–11:59`)**, en Demo / Standard Cent (o Standard ≥ $100 con `0.01` lot estricto y control de bucket EUR).

- **Justificación:** Es el mejor mercado de `zone_bos_retest` (`+$51.52`, `PF 1.98`, `n=16`), el **único rentable en LONG y SHORT simultáneamente** y el **único con `AvgW > |AvgL|` en ambas ventanas (`1.15x` y `1.19x`)**.
- **Condición obligatoria antes de real:** Bloquear Tarde y Noche Lima (donde perdió `-$23.36`), corregir `trailing_activation_pct: 0.015`, bajar `min_trade_volume_lots` a `0.01`, imponer `max_initial_loss_usd` y validar en backtest multi-régimen la estabilidad frente a shocks del Yen.
