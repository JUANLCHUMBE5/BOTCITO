# 28. Motor de Trend Following (Tendencias de 1h a 6h+)

> **Alcance:** Diseño del motor dedicado a capturar tendencias sostenidas de 1h a 6h+ en los 6 mercados de BOTXRP, comparación entre enfoque estructural (`BOS/CHoCH/MSS/HH-HL`) vs clásico cuantitativo (`EMA/Donchian/ADX`), contraste contra el modelo actual [`zone_bos_retest.py`](../../backend/signals/zone_bos_retest.py) y evaluación mercado por mercado.
> **Evidencia base:** [`DATA_SNAPSHOT.txt`](DATA_SNAPSHOT.txt), [`BIG_MOVES_SNAPSHOT.txt`](BIG_MOVES_SNAPSHOT.txt) y [`zone_bos_retest.py`](../../backend/signals/zone_bos_retest.py).

---

## 1. Problema Actual: Por Qué BOTXRP No Captura Tendencias de 1h–6h+

Los datos verificados exponen dos fallos estructurales que impiden capturar recorridos largos:

1. **Ausencia de telemetría de duración y cortes prematuros:**
   - En [`BIG_MOVES_SNAPSHOT.txt`](BIG_MOVES_SNAPSHOT.txt) (sección 3), la distribución de duración de posiciones de 02–03 Dic arroja `n=0` en todos los buckets (`<15m` a `>6h`), confirmando un **hueco de telemetría** en el emparejamiento de duración real.
   - En [`BIG_MOVES_SNAPSHOT.txt`](BIG_MOVES_SNAPSHOT.txt) (sección 6), `config/settings.json` fija `trail_act=0.015` en los 6 mercados y `be` ultra-ajustados (`0.0007` en `EURJPYm`, `0.001` en `US30m`, `0.0015` en `US500m`, `0.0024` en `EURUSDm`). Esto estrangula cualquier tendencia de 1h–6h+ durante su primer retroceso normal.
2. **Descalce entre el objetivo nominal y el R:R realizado en `zone_bos_retest.py`:**
   - [`zone_bos_retest.py`](../../backend/signals/zone_bos_retest.py) proyecta `rr_target = 3.0`, pero en 02–03 Dic (ZBR, n=68) el resultado real fue:
     - `USTECm`: `AvgW=$+8.31` vs `AvgL=$-15.13` (ratio `0.55:1`).
     - `US500m`: `AvgW=$+7.34` vs `AvgL=$-20.79` (ratio `0.35:1`).
     - `US30m`: `AvgW=$+3.14` vs `AvgL=$-11.09` (ratio `0.28:1`).
     - `XAUUSDm`: `AvgW=$+13.53` vs `AvgL=$-22.20` (ratio `0.61:1`).
     - `EURUSDm`: `AvgW=$+14.43` vs `AvgL=$-16.32` (ratio `0.88:1`).
     - `EURJPYm`: `AvgW=$+10.39` vs `AvgL=$-8.73` (ratio `1.19:1`).
   - Resultado consolidado: `avgR = +0.023R/trade` pese a un Win Rate alto (`62%–78%`). Un motor de Trend Following necesita exactamente lo opuesto: aceptar `WR 38%–50%` con **`AvgW / |AvgL| >= 2.2:1`** y salidas estructurales que sobrevivan retrocesos intradía.

---

## 2. Comparación de Enfoques: Estructural (SMC) vs Cuantitativo Clásico

| Dimensión | Enfoque 1: Estructural (`BOS / CHoCH / MSS / HH-HL`) | Enfoque 2: Clásico (`EMA 20/50 + Donchian(20) + ADX(14)`) | Enfoque Híbrido Propuesto (Recomendado) |
| :--- | :--- | :--- | :--- |
| **Detección de inicio de tendencia** | Temprana (tras 1er `MSS/BOS` + pullback) | Tardía (espera cruce EMA o ruptura Donchian 20) | **Régimen clásico (`H1`) + Entrada estructural (`M15/M5`)** |
| **Resistencia a mercados laterales** | Baja-Media (genera falsos BOS en rangos amplios) | Alta (`ADX(14) >= 22` y pendiente EMA filtran chop) | **Alta** (veto automático si `ADX_H1 < 20`) |
| **Calidad del Stop Loss** | **Excelente** (detrás de último HL/LH estructural) | Mediocre (basado solo en ATR fijo o canal ancho) | **Excelente** (`max(swing_HL/LH + 0.35*ATR_M15, 1.2*ATR_M15)`) |
| **Facilidad de parametrización y OOS** | Media (pivotes sensibles a `left/right` lookback) | **Muy alta** (pocos parámetros, robusto OOS) | **Alta** (parámetros acotados y verificables) |
| **Gestión de tendencias 1h–6h+** | Trailing bajo `HL/LH` de `M15/M30` | Chandelier Exit (`3.0 * ATR_M15`) o `Donchian(10)` | **Salida dual:** TP parcial `1.5R` (30%) + Trailing estructural `M15/H1` (`Chandelier 2.5*ATR_M15` o último `HL/LH M15`, lo más amplio) |

---

## 3. Especificación del Motor `TrendFollowingEngine`

### 3.1 Condiciones de Activación (Régimen H4 + H1)
1. **Alineación direccional H1 obligatoria (para los 6 mercados, sin excepción):**
   - **LONG:** `Close_H1 > EMA20_H1 > EMA50_H1`, pendiente `EMA20_H1(t) > EMA20_H1(t-3)`, y estructura H4 no en resistencia mayor inmediata (`room_to_run_H4 >= 2.5R`).
   - **SHORT:** Simétrico (`Close_H1 < EMA20_H1 < EMA50_H1`, pendiente negativa, `room_to_run_H4 >= 2.5R`).
2. **Fuerza de tendencia (Filtro anti-rango):**
   - `ADX(14)_H1 >= 22` (o `>= 20` si `ADX` es creciente en las últimas 3 barras H1).
   - `ATR(14)_H1 / ATR(50)_H1` entre `0.85` y `2.20` (descarta mercado muerto y clímax parabólico extremo).

### 3.2 Disparador de Entrada (Pullback a Continuación en M15/M5)
En lugar de perseguir velas extendidas (`distance_to_EMA20_M15 > 1.8 * ATR_M15` = veto), el motor opera **continuaciones tras retroceso ordenado**:
1. **Estructura M15:** Secuencia vigente de `HH/HL` (LONG) o `LH/LL` (SHORT) confirmada por un `BOS_M15` en dirección de `H1`.
2. **Zona de valor:** Retroceso del precio hacia `EMA20_M15`, zona flip del `BOS_M15` previo o retroceso `0.382–0.618` del último impulso M15.
3. **Gatillo M5:** Vela cerrada M5 a favor de tendencia con `body/range >= 0.45`, cierre superando el máximo/mínimo de la vela anterior (micro-continuación) y `not is_m5_accumulating(m5)`.

### 3.3 Gestión de Salida para Retener Movimientos de 1h–6h+
- **SL Inicial:** Detrás del último `HL/LH` de `M15` + `0.35 * ATR_M15` (piso `1.0 * ATR_M15`, techo `2.5 * ATR_M15`).
- **Prohibición de BE prematuro:** El Stop Loss **NO** se mueve a Break-Even hasta alcanzar `+1.2R` (o cierre de un nuevo `BOS_M15` a favor). Esto elimina el principal asesino de rentabilidad actual (`be=0.0007..0.0024`).
- **Escalamiento y Runner:**
  - `TP1` en `+1.5R`: cerrar `30%` (solo si el lote permite división `>= 0.02`; en cuentas pequeñas con `0.01` fijo, omitir parcial y usar trailing puro).
  - `Runner (70% o 100%)`: trailing por **Chandelier Exit (`2.5 * ATR_M15`)** o **último swing `HL/LH` confirmado en `M15/M30`**, sin TP fijo o con techo técnico en `4.0R–5.0R` / zona H4 opuesta.
- **Invalidación temporal:** Si tras `90 minutos` (6 velas M15) el trade no supera `+0.4R` y pierde `EMA20_M15` al cierre, cerrar o reducir riesgo (evita capital atrapado en lateralización).

---

## 4. Comparación Directa: `TrendFollowingEngine` vs `zone_bos_retest.py`

| Aspecto | `zone_bos_retest.py` (Actual) | `TrendFollowingEngine` (Propuesto) |
| :--- | :--- | :--- |
| **Sesgo HTF** | Solo `EURUSDm` (`_h1_ema20_bias`); otros 5 mercados sin filtro | Obligatorio `H4 + H1` (`EMA20/50 + ADX`) en los 6 mercados |
| **Detección de estructura** | Ventana fija `tail.iloc[-5:-1]` vs `tail.iloc[:-5]` (no distingue tendencia de rango) | Secuencia `HH/HL` + `ADX_H1 >= 22` + distancia a `EMA20_M15` |
| **Tipo de oportunidad** | Reversión o continuación en zona estática (PDH/PDL/redondos) | Exclusivamente **continuación de tendencia** en pullbacks dinámicos |
| **Protección contra entradas tardías** | `max_late_distance = 1.5 * ATR` respecto al nivel roto | Veto de extensión `> 1.8 * ATR_M15` desde `EMA20_M15` + `room_to_run_H4 >= 2.5R` |
| **Gestión de salida** | TP fijo `1:3` saboteado por `be` y `trail_act=0.015` | BE solo tras `+1.2R` + trailing estructural `M15/M30` (permite `3R–5R+`) |
| **Riesgo principal** | Operar contratendencia en días direccionales (`USTECm` SHORT `PF=0.13`) | Drawdown por falsos inicios en sesiones laterales (mitigado por `ADX` + sesión) |

---

## 5. Adecuación por Mercado (Los 6 Mercados de BOTXRP)

| Mercado | Adecuación Trend Following | Evidencia Empírica (Nov 26 – Dic 03) | Sesiones Óptimas (Lima) | Reglas Específicas del Mercado |
| :--- | :--- | :--- | :--- | :--- |
| **USTECm** | **EXCELENTE (Prioridad 1)** | LONG `PF=3.60` (`$+135.28`); ZBR LONG `PF=38.96` (`$+81.62`). Noche `$+52.17`. | Mañana (`08:00–11:59`) y Noche (`18:00–21:59`) | Mejor candidato para runners de 2h–6h. Veto estricto de SHORT si `H1` alcista. |
| **XAUUSDm** | **MUY ALTA (Prioridad 1)** | Mañana `$+99.94`, ZBR LONG `PF=4.17` (`$+72.02`). Noche `$-52.66`. | Mañana (`05:00–11:59`, pico `06:00–08:59`) | Tendencias largas y limpias en Londres/NY. **Prohibido operar en Noche y Madrugada** (`$-70.31` combinados). En cuentas `< $200`, `0.01` lot equivale a `$11.45` riesgo: solo apto desde `$500+` o cuenta Cent. |
| **EURJPYm** | **ALTA (Prioridad 2)** | ZBR `PF=1.98` (`$+51.52`), único mercado con `AvgW > |AvgL|` (`$+10.39` vs `$-8.73`). | Mañana (`05:00–11:59`, `$+41.05`) | Excelente persistencia tendencial en Londres/NY; evitar Tarde (`$-13.79`) y Noche (`$-9.57`). |
| **EURUSDm** | **MEDIA-ALTA (Prioridad 2)** | `PF=2.11` (`$+51.85`), WR `80.5%`, DD más bajo (`$23.94`). | Mañana (`05:00–11:59`, `$+30.56`) y Tarde (`16:00`) | Tendencias más lentas y ordenadas; trailing `2.0 * ATR_M15` funciona mejor que stops muy anchos. |
| **US500m** | **MEDIA-BAJA (Condicional)** | `PF=0.91` (ZBR `PF=0.42`, `$-59.90`, `MaxDD=$78.99`). | Solo Mañana NY (`08:30–11:30`) y `16:00` | Alta correlación con `USTECm` pero peor relación señal/ruido. **Subordinado a `USTECm`** (no abrir ambos en paralelo en tendencia). |
| **US30m** | **BAJA (Restringido)** | `PF=0.80` (ZBR `PF=0.76`, `AvgW=$+3.14` vs `AvgL=$-11.09`). | Solo tendencias H1 excepcionales (`ADX >= 28`) | Propenso a latigazos en apertura NY. Preferir `USTECm` para exposición a renta variable US. |

---

## 6. Criterios de Validación Out-of-Sample (OOS)

Para pasar de investigación a producción en demo (y luego real), `TrendFollowingEngine` debe demostrar en Walk-Forward OOS (mínimo 6 meses, `n >= 120` trades en el portafolio):
1. **Payoff asimétrico positivo:** `AvgW / |AvgL| >= 1.80` (objetivo `2.20+`), rompiendo la asimetría negativa actual (`0.28–0.88`).
2. **Expectancy OOS:** `>= +0.20R/trade` consolidado y `>= +0.10R/trade` en al menos 4 de los 6 mercados (`USTECm, XAUUSDm, EURJPYm, EURUSDm`).
3. **Profit Factor OOS:** `>= 1.45` consolidado; `MaxDD <= 12R`.
4. **Duración de ganadores:** Mediana de duración de trades ganadores `>= 60 min` y al menos `25%` de los ganadores superando `2.5R` (evidencia directa de captura de tendencias de 1h–6h+).
5. **Prueba de estrés de costos:** Mantiene `PF >= 1.25` al duplicar slippage y spread promedio de Exness Standard.
