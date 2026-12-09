# 29. Motor de Momentum Breakout (Expansión de Volatilidad y Session Breakouts)

> **Alcance:** Diseño del motor especializado en rupturas de alta velocidad tras compresión de volatilidad y aperturas de sesión (`Londres` y `Nueva York`), con arquitectura estricta de vetos contra falsas rupturas (fakeouts / stop hunts).
> **Evidencia base:** [`DATA_SNAPSHOT.txt`](DATA_SNAPSHOT.txt) (análisis horario 00–23 America/Lima), [`BIG_MOVES_SNAPSHOT.txt`](BIG_MOVES_SNAPSHOT.txt), [`zone_bos_retest.py`](../../backend/signals/zone_bos_retest.py) y [`confluence.py`](../../backend/signals/confluence.py).

---

## 1. Justificación Cuantitativa: Ventanas de Expansión en los Datos de BOTXRP

El desglose horario de 26 Nov – 03 Dic (America/Lima, Top 6, n=328) muestra una concentración extrema de rentabilidad positiva en ventanas específicas de apertura/expansión de sesión, y destrucción sistemática de capital en horas de compresión sin catalizador:

| Ventana Horaria (America/Lima, UTC-5) | Evento de Liquidez Global | n | Win Rate | Net PnL | Profit Factor | Lectura para Breakout |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **`05:00 – 06:59`** | Expansión Londres / Pre-NY | 30 | 60.0% | **`$+105.50`** | **`3.57 – 4.03`** | **Ventana #1 de Momentum Breakout** (especialmente `XAUUSDm`, `EURJPYm`, `EURUSDm`). |
| **`08:00 – 08:59`** | Apertura Cash NY / Macro US (08:30 EST) | 29 | 75.9% | **`$+34.87`** | **`1.58`** | **Ventana #2 de Session Breakout** (`USTECm`, `XAUUSDm`). |
| **`09:00 – 10:59`** | Post-apertura NY (rebalanceo / fakeouts) | 61 | 65.6% | **`$-49.76`** | **`0.48 – 0.91`** | **Zona tóxica para breakouts puros** (alta tasa de barridos y falsas rupturas). |
| **`11:00 – 11:59`** | Cierre Londres (London Fix) | 33 | 72.7% | **`$+64.59`** | **`2.41`** | Expansión secundaria de continuidad. |
| **`12:00 – 14:59`** | Almuerzo NY / baja liquidez | 22 | 18.2% | **`$-59.63`** | **`0.00 – 0.32`** | **Veto absoluto** (0% WR entre 13:00 y 14:59). |
| **`16:00 – 16:59`** | Cierre NY / Moc imbalance | 8 | 87.5% | **`$+64.59`** | **`16.75`** | Muestra pequeña (`n=8`); validar OOS antes de habilitar. |
| **`20:00 – 23:59`** | Sesión Asiática temprana | 88 | 66.0% | **`$-39.35`** | **`0.47 – 0.93`** | **Zona de acumulación** (construye el rango asiático, **no** se opera breakout aquí). |

**Hallazgo clave:** En [`zone_bos_retest.py#L95-L119`](../../backend/signals/zone_bos_retest.py#L95-L119), `is_m5_accumulating()` bloquea toda operación cuando M5 está comprimido. Eso es correcto para evitar entradas *dentro* del rango, pero el bot carece de un detector que **arme una trampa de ruptura** cuando esa compresión se rompe con expansión de volatilidad y volumen en la apertura de Londres o NY.

---

## 2. Arquitectura del Motor `MomentumBreakoutEngine`

El motor combina **3 pilares obligatorios** (Compresión previa -> Expansión confirmada -> Ventana de liquidez):

### 2.1 Pilar 1: Detección de Compresión (Pre-Breakout Squeeze)
Se activa el estado `ARMED` en `M15` o `M30` cuando se cumple al menos una de las siguientes condiciones durante `>= 6` velas consecutivas:
1. **Compresión ATR (Volatility Contraction):**
   - `ATR(7)_M15 / ATR(50)_M15 <= 0.72` (la volatilidad reciente se comprimió al menos 28% respecto a la línea base).
2. **Squeeze Bollinger / Keltner (BB inside KC):**
   - `BB_Width(20, 2.0)_M15` en el **percentil `<= 20`** de las últimas 100 velas M15, o bandas de Bollinger dentro del canal Keltner (`1.5 * ATR`).
3. **Rango de Sesión (Session Box):**
   - **Caja Asiática** (`19:00–02:00` Lima) con rango total `<= 1.2 * ATR_H4` (si Asia ya expandió demasiado, el potencial de breakout en Londres está agotado).
   - **Caja Pre-NY** (`05:00–08:00` Lima) para ruptura de apertura de índices US (`08:30` Lima).

### 2.2 Pilar 2: Disparador de Expansión (Breakout Trigger)
Una ruptura solo es válida al **cierre** de la vela `M5` o `M15` fuera del límite de la caja (`box_high` / `box_low`) si cumple **todas** las métricas de desplazamiento:
1. **Penetración neta:** `|close - box_level| >= 0.35 * ATR_M15` (similar a la idea de `breakout_penetration_atr_ratio` en [`confluence.py#L187`](../../backend/signals/confluence.py#L187), pero estandarizada sobre el rango comprimido).
2. **Cuerpo de convicción:** `candle_body / candle_range >= 0.60` y `candle_body >= 1.15 * ATR_M5` (descarta rupturas lentas o con mechas largas de rechazo).
3. **Expansión de volumen/tick:** `tick_volume_M5 >= 1.50 * SMA(tick_volume, 20)_M5`.
4. **Alineación macro:** Prohibido romper en contra de un sesgo `H4 + H1` fuertemente opuesto (`ADX_H1 >= 25` en dirección contraria). Solo se permiten breakouts **a favor de H1** o desde **régimen H1 neutral/comprimido**.

### 2.3 Pilar 3: Modalidad de Entrada (Breakout Directo vs Break-and-Retest)
- **Entrada Directa (Momentum puro):** Solo si el desplazamiento de la vela de ruptura está entre `0.35` y `1.20 * ATR_M15` (no sobre-extendida).
- **Entrada Break-and-Retest (M3/M5):** Si la vela de ruptura fue demasiado grande (`> 1.20 * ATR_M15`), se prohíbe perseguir el precio; se coloca orden/espera de retest al `box_level` durante las siguientes 3 velas M5.

---

## 3. Sistema de Vetos Contra Falsas Rupturas (Anti-Fakeout)

Los breakouts son la estrategia más vulnerable a **stop hunts** (especialmente en `XAUUSDm`, `US30m` y `US500m`). Se imponen **6 vetos duros**:

| # | Veto Anti-Fakeout | Regla Cuantitativa | Problema que Evita |
| :---: | :--- | :--- | :--- |
| **V1** | **Veto de Mecha de Rechazo** | Rechazar si `wick_in_breakout_dir / candle_range > 0.25` | Ruptura que ya encontró liquidez contraria y comenzó a revertir. |
| **V2** | **Veto de Extensión Previa (ADR agotado)** | Rechazar si el movimiento del día ya consumió `>= 75%` del `ADR(14)` en esa dirección | Comprar techos / vender pisos al final del rango diario. |
| **V3** | **Veto de Muro HTF Inmediato** | Rechazar si hay `PDH/PDL` o swing `H4` a `< 1.5R` en la dirección de la ruptura | Ruptura que choca inmediatamente con liquidez institucional mayor. |
| **V4** | **Veto de Spread Inflado** | Rechazar si `spread_actual > 1.8 * spread_mediano_sesion` o `spread / SL > 0.12` | Rupturas artificiales en noticias de alto impacto (CPI, NFP, FOMC) o rollover. |
| **V5** | **Veto de Ventana Muerta / Tóxica** | Bloqueo duro en `12:00–14:59` y `20:00–03:59` Lima; bloqueo en `09:30–10:59` Lima para breakouts sin retest | Falsas rupturas de baja liquidez (`PF=0.00–0.48` verificado en `DATA_SNAPSHOT.txt`). |
| **V6** | **Veto de Re-entrada Inmediata (Time-Stop)** | Si las 2 velas M5 siguientes cierran de vuelta **dentro** de la caja, abortar inmediatamente (`failed_breakout_exit`) | Evita esperar a que una falsa ruptura barra el SL completo de `-1.0R` (recorta pérdida media a `-0.5R`). |

---

## 4. Gestión de Riesgo y Salida del Motor Breakout

- **Stop Loss:** Al otro lado de la micro-estructura de ruptura (máximo `min(box_midpoint, breakout_candle_low/high - 0.25 * ATR_M15)`), acotado entre `0.8 * ATR_M15` y `1.8 * ATR_M15`.
- **Take Profit / Trailing:**
  - Los breakouts limpios entregan su mayor aceleración en los primeros **15–45 minutos**.
  - `TP1 = 1.5R` (50% si lote `>= 0.02`), movimiento a BE en `+1.0R`, y trailing rápido (`1.5 * ATR_M5` o último pivote M5) hasta `2.5R–3.0R` o transición al motor de Trend Following si `H1` confirma expansión.

---

## 5. Adecuación por Mercado (Top 6)

| Mercado | Viabilidad Breakout | Ventana Principal (Lima) | Riesgo de Fakeout | Configuración Recomendada |
| :--- | :---: | :--- | :---: | :--- |
| **XAUUSDm** | **MUY ALTA** | `05:00–08:59` (Londres/NY) | Alto (mechas largas) | Exigir `body/range >= 0.65` y `V1` estricto. |
| **USTECm** | **MUY ALTA** | `08:30–09:20` y `11:00–11:59` | Moderado | Ideal para Session Breakout de apertura NY en dirección de H1. |
| **EURJPYm** | **ALTA** | `05:00–08:30` | Moderado | Breakouts limpios de caja asiática en apertura Londres. |
| **EURUSDm** | **MEDIA** | `05:00–08:30` | Moderado-Alto | Preferir Break-and-Retest en lugar de ruptura directa. |
| **US500m** | **BAJA** | Solo `08:30–09:15` | Muy Alto | Subordinado a `USTECm`; no duplicar señal. |
| **US30m** | **BAJA** | Deshabilitado inicialmente | Muy Alto | Demasiados stop hunts en apertura (`PF=0.76` actual). |

---

## 6. Criterios de Validación Out-of-Sample (OOS)

1. **Muestra mínima OOS:** `n >= 100` breakouts en Walk-Forward (6 folds de 20 días OOS) con spread variable real por hora.
2. **Tasa de falsas rupturas controlada:** `Failed Breakout Rate <= 45%` y pérdida promedio en fakeouts `<= -0.75R` gracias al veto `V6`.
3. **Rentabilidad neta OOS:** `Expectancy >= +0.18R/trade`, `Profit Factor >= 1.40`, `WR >= 45%` con `AvgW / |AvgL| >= 1.75`.
4. **Sensibilidad al slippage:** Con `+0.5 ticks` adicionales de slippage (típico en velas de expansión), el `PF OOS` debe mantenerse `>= 1.25`. Si cae por debajo, el motor solo podrá operar en modalidad **Break-and-Retest (órdenes limit)** y no breakout directo a mercado.
