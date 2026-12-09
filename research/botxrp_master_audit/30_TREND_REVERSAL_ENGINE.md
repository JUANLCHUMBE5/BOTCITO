# 30. Motor de Trend Reversal (Liquidity Sweep + CHoCH + Agotamiento)

> **Alcance:** Diseño del motor de reversión estructural (`TrendReversalEngine`), análisis cuantitativo del riesgo de "atrapar cuchillos cayendo" (*catching falling knives*) verificado en el histórico de BOTXRP, y condiciones estrictas de abstención.
> **Evidencia base:** [`DATA_SNAPSHOT.txt`](DATA_SNAPSHOT.txt), [`BIG_MOVES_SNAPSHOT.txt`](BIG_MOVES_SNAPSHOT.txt), [`zone_bos_retest.py`](../../backend/signals/zone_bos_retest.py), [`timeframes.py`](../../backend/signals/timeframes.py) y [`confluence.py`](../../backend/signals/confluence.py).

---

## 1. Evidencia Empírica del Riesgo de Contratendencia en BOTXRP

En el trading algorítmico intradía, los motores de reversión son el **principal generador de rachas perdedoras y colas izquierdas** cuando intentan anticipar techos o suelos durante tendencias fuertes. Los datos verificados de BOTXRP confirman exactamente esta patología:

| Mercado | Dirección Contratendencia (Nov 26 – Dic 03) | n | Win Rate | Net PnL | Profit Factor | Evidencia ZBR (02–03 Dic) |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **USTECm** | `SHORT` contra tendencia alcista | 19 | 31.6% | **`$-75.75`** | **`0.20`** | `SHORT n=4, WR=25.0%, Net=$-50.70, PF=0.13` |
| **US500m** | `SHORT` contra tendencia alcista | 19 | 63.2% | **`$-21.61`** | **`0.46`** | `SHORT n=3, WR=33.3%, Net=$-28.30, PF=0.02` |
| **XAUUSDm** | `SHORT` contra tendencia alcista | 12 | 58.3% | **`$-8.93`** | **`0.82`** | `SHORT n=1, WR=0.0%, Net=$-21.71, PF=0.00` |
| **EURUSDm** | `LONG` contra tendencia bajista | 2 | 50.0% | **`$-2.98`** | **`0.07`** | `LONG n=0` (protegido por `_h1_ema20_bias`) |

**Conclusión cuantitativa:** En 02–03 Dic, **solo 8 operaciones contratendencia** en `USTECm`, `US500m` y `XAUUSDm` destruyeron **`$-100.71`**, borrando más del 100% de la ganancia neta consolidada del Top 6 (`$+89.76`).
Por ello, `TrendReversalEngine` **NO debe ser un motor de alta frecuencia ni operar por defecto**; debe funcionar como un **motor francotirador de baja frecuencia (`<= 10–15%` del volumen total)** con los filtros de abstención más severos del sistema.

---

## 2. Arquitectura del Motor: Triple Confirmación (Sweep + Agotamiento + CHoCH)

Para eliminar el riesgo de atrapar cuchillos cayendo, el motor **prohíbe entrar en la primera mecha de rechazo** (`sfp` aislado en [`timeframes.py#L77-L86`](../../backend/signals/timeframes.py#L77-L86)). Exige una secuencia verificable de **4 fases** en orden estricto:

### Fase 1: Zona de Liquidez Institucional Mayor (`H4 / H2 / D1`)
Solo se habilita la búsqueda de reversión si el precio alcanza un pool de liquidez de orden superior (no pivotes menores de M5):
- `PDH / PDL` (ya calculado en `build_daily_liquidity_context` en [`timeframes.py#L186`](../../backend/signals/timeframes.py#L186)).
- Máximo/Mínimo semanal (`PWH/PWL`) o swing mayor `H4/H2` no mitigado.
- Nivel psicológico mayor (`XAUUSDm` múltiplos de `50`, `USTECm` múltiplos de `100/250`, Forex `00/50`) **solo si confluye** con `PDH/PDL` o swing `H4`.

### Fase 2: Barrido de Liquidez (`Liquidity Sweep / SFP`)
- El precio rompe el nivel mayor (`high > level` en techo o `low < level` en suelo) por al menos `0.15 * ATR_M15` y **cierra de vuelta dentro del rango** en la misma vela `M15` (o máximo en la siguiente vela `M15`), dejando mecha de rechazo `>= 40%` del rango de vela.

### Fase 3: Evidencia Cuantitativa de Agotamiento
Debe verificarse al menos **2 de las 3** señales de agotamiento antes de habilitar el gatillo:
1. **Agotamiento de rango diario:** El impulso previo ya recorrió `>= 85%` del `ADR(14)` o está sobre-extendido `>= 2.5 * ATR_H1` respecto a `EMA20_H1`.
2. **Divergencia de momentum en `M15 / H1`:** Nuevo extremo de precio con menor `RSI(14)` o menor histograma `MACD` respecto al pico anterior (ventana 5–20 velas).
3. **Clímax de volumen/rango:** Vela de barrido con `tick_volume >= 1.8 * SMA(20)` y cuerpo decreciente en la vela posterior (absorción institucional).

### Fase 4: Quiebre de Carácter (`CHoCH / MSS`) + Retest (Nunca Entrada Ciega)
- **Prohibido entrar en el pico/valle.** Se espera obligatoriamente un **CHoCH confirmado al cierre en `M5` o `M15`** (ruptura del último `HL` en reversión bajista o último `LH` en reversión alcista con cuerpo `>= 0.45 * range`).
- **Entrada:** En el retroceso (retest) al origen del `CHoCH` / FVG generado por el desplazamiento, con vela de confirmación M5.
- **Stop Loss:** Detrás del extremo del `Liquidity Sweep` + `0.25 * ATR_M15`.
- **Take Profit:** `TP1 = 1.5R` (o `EMA20_H1` / `VWAP_M15`, lo que ocurra primero — **reversión a la media**, no asumir cambio de tendencia macro instantáneo) y `TP2 = 2.5R–3.0R` en la zona estructural opuesta de M30/H1.

---

## 3. Condiciones Estrictas de Abstención (Cuándo NO Operar Reversiones)

El motor se **bloquea automáticamente (`HARD ABSTAIN`)** ante cualquiera de estas 6 condiciones:

| # | Condición de Abstención | Regla Cuantitativa | Justificación |
| :---: | :--- | :--- | :--- |
| **A1** | **Tendencia H1/H4 Acelerando** | `ADX(14)_H1 >= 28` **Y** `ADX_H1(t) > ADX_H1(t-2)` (pendiente positiva) | Nunca ponerse frente a un tren en aceleración (causa directa de `USTECm` SHORT `PF=0.13`). |
| **A2** | **Expansión Post-Noticia / Apertura Cash** | Primeros `45 min` de apertura NY (`08:30–09:15` Lima) o ventana `±30 min` de noticias de alto impacto (`news_events`) | Los barridos en noticias suelen ser continuaciones impulsivas, no reversiones. |
| **A3** | **Sin Pool de Liquidez Mayor** | Ningún `PDH/PDL/PWH/PWL/Swing_H4` a `< 0.5 * ATR_H1` | Sin liquidez institucional, un retroceso es solo pausa de tendencia. |
| **A4** | **Ausencia de CHoCH Confirmado** | Solo hay pinbar/SFP sin ruptura del último `HL/LH` en `M5/M15` | Evita el 70%+ de entradas tipo "cuchillo cayendo". |
| **A5** | **Riesgo de Correlación / Re-intento** | Máximo **1 intento de reversión por nivel** (prohibido re-entrar si el 1er sweep fue stoppeado) | Evita promediar o escalar pérdidas contra un breakout verdadero. |
| **A6** | **Sesión Muerta o Spread Alto** | `12:00–14:59` o `20:00–03:59` Lima, o `spread / SL > 0.10` | Falsa apariencia de agotamiento por falta de liquidez. |

---

## 4. Comparación: Reversión Anticipada vs Sweep + CHoCH Confirmado

| Métrica Esperada | Reversión Anticipada (RSI / Pinbar en zona) | `TrendReversalEngine` (Sweep + Agotamiento + CHoCH) |
| :--- | :--- | :--- |
| **Frecuencia** | Alta (muchos falsos techos/suelos) | Muy baja (`1–3` setups/semana en Top 6) |
| **Exposición a "cuchillos cayendo"** | Extrema (`PF 0.02–0.20` observado en BOTXRP) | Mínima (requiere desplazamiento contrario confirmado) |
| **Precio de entrada** | Mejor sobre el papel (cerca del extremo) | Ligeramente peor (tras CHoCH), pero con SL estructural claro |
| **Tamaño de riesgo asignado** | No viable | **Reducido a `0.5x – 0.75x` del riesgo base** (hasta probar edge OOS) |

---

## 5. Adecuación por Mercado (Top 6)

| Mercado | Prioridad Reversal | Comportamiento Típico en Extremos | Política Inicial |
| :--- | :---: | :--- | :--- |
| **XAUUSDm** | **ALTA** | Famoso por barridos agresivos de `PDH/PDL` antes de revertir en Londres/NY. | Habilitado solo en `06:00–11:30` Lima con `0.5x` riesgo. |
| **EURUSDm** | **MEDIA-ALTA** | Respeta niveles diarios y revierte a la media (`VWAP/EMA20_H1`) tras barridos falsos. | Habilitado en Londres/NY con `0.5x` riesgo. |
| **EURJPYm** | **MEDIA** | Buenos sweeps en extremos de sesión Londres; peligroso si hay tendencia BoJ/ECB. | Habilitado solo con `ADX_H1 < 25` o decreciente. |
| **US30m** | **MEDIA** | Fuerte tendencia a revertir falsas rupturas de apertura tras `09:30` Lima. | Solo tras `09:30` Lima con CHoCH M15 confirmado. |
| **USTECm** | **BAJA (Restringido)** | Tendencias parabólicas prolongadas; los shorts anticipados destruyeron `$-75.75` (`PF=0.20`). | **Deshabilitado para SHORT** en fase 1; solo LONG tras sweep de PDL en tendencia alcista H4. |
| **US500m** | **MUY BAJA** | Peor rendimiento ZBR (`PF=0.42`, `$-59.90`). | **Deshabilitado** hasta validación OOS independiente. |

---

## 6. Criterios de Validación Out-of-Sample (OOS)

Debido al alto riesgo histórico de contratendencia, `TrendReversalEngine` tiene la **vara de aprobación más estricta** del sistema:
1. **Muestra mínima OOS:** `n >= 60` trades en Walk-Forward (mínimo 9–12 meses por baja frecuencia).
2. **Expectancy OOS:** `>= +0.25R/trade` con `Profit Factor >= 1.50` y `WR >= 45%` (dado `TP` promedio `>= 2.0R`).
3. **Control de cola izquierda:** Ninguna racha de pérdidas `> 4` consecutivas (`MaxL <= 4`) y `MaxDD <= 8R`.
4. **Prueba de no-interferencia:** Al combinarlo con `TrendFollowingEngine` y `MomentumBreakoutEngine` en el portafolio OOS, debe **mejorar el Sharpe Ratio y reducir el MaxDD** (correlación de retornos diarios `< 0.25` respecto a Trend Following). Si no agrega diversificación neta positiva, **permanece apagado en producción**.
