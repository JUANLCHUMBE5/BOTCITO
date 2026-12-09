# 39. Training Dataset v4 — Diseño Causal Multi-Motor y Multi-Mercado

> **Alcance:** Especificación del pipeline de construcción de **Dataset v4** para los **5 motores** de BOTXRP (`Scalping`, `Intraday ZBR`, `Trend Following`, `Momentum Breakout`, `Trend Reversal`) sobre las `99,999` velas M1 por símbolo documentadas en [`data/training/raw/manifest.json`](../../data/training/raw/manifest.json).
> **Restricción:** Documento de diseño. No modifica código operativo, scripts, configuración ni archivos de datos.

---

## 1. Hallazgos Verificados

### 1.1 Inventario Real de Datos Crudos (`data/training/raw/manifest.json`)
- **Fuente:** `MetaTrader5 broker history` (`Exness-MT5Trial11`), timeframe base **M1**, generado `2026-12-01T01:30:32Z`.
- **Volumen:** **`99,999` velas M1 por símbolo** (`8` símbolos disponibles, `799,992` velas totales):
  - **Índices US:** `USTECm` (`2026-08-19 02:46` – `2026-12-01 01:29` UTC), `US30m` (`2026-08-19 01:42` – `2026-12-01`), `US500m` (`2026-08-19 01:55` – `2026-12-01`).
  - **Oro:** `XAUUSDm` (`2026-08-19 05:07` – `2026-12-01`).
  - **Forex:** `EURUSDm` (`2026-08-21 08:33` – `2026-12-01`), `EURJPYm` (`2026-08-23 23:25` – `2026-12-01`), `GBPUSDm` (`2026-08-21 15:59` – `2026-12-01`, fuera del Top 6 actual).
  - **Crypto (Solo Experimental):** `BTCUSDTm` (`2026-09-21 03:52` – `2026-12-01`, ventana más corta por operativa 24/7).

### 1.2 Fallo del Dataset Anterior (`v1–v3`) Verificado en `12_AUDITORIA_MACHINE_LEARNING.md`
- Los modelos actuales fueron entrenados sobre **barras M1 crudas** con 9 `SETUP_NAMES` sintéticos y barreras fijas 1:2 sin costes ni gestión dinámica de salidas (`BE`, `trailing`, `profit_lock`), generando una ruptura total de distribución frente a la operativa real (`zone_bos_retest` M5/M15).

---

## 2. Hipótesis

- **H1 (Resampleo Causal desde M1):** Resamplear las `99,999` velas M1 a `M5`, `M15`, `H1` y `H4` usando exclusivamente barras completamente cerradas (`t_bar_close <= t_entry`) elimina el *lookahead bias* multi-timeframe y permite simular la ejecución exacta intra-vela en M1 para etiquetas realistas.
- **H2 (Etiquetado por Simulador de Motor):** Etiquetar cada señal candidata ejecutando la trayectoria M1 real con las reglas de salida propias de cada uno de los 5 motores (`33_STRATEGY_ROUTER.md`) produce un target `pnl_r_neto` alineado 1:1 con la economía real del bot.

---

## 3. Diseño Propuesto: Dataset v4

### 3.1 Resampleo Causal M1 -> M5 / M15 / H1 / H4
Regla inviolable de alineación temporal para cualquier instante de decisión `t_entry` (cierre de la vela de señal en el timeframe del motor):
1. **Cierre de barra (`label='right', closed='right'`):** Una vela `H1` de `13:00–14:00` solo es visible en `t >= 14:00:00`. Nunca usar la vela `H1` o `H4` parcial en formación como si estuviera cerrada, salvo que se calculen explícitamente indicadores *intra-bar* hasta `t_entry` en M1.
2. **Alineación `asof` backward estricta:** Cada fila de señal en `t_entry` toma el último registro cerrado de `M5`, `M15`, `H1` y `H4` con `close_time <= t_entry`.
3. **Preservación de M1 para simulación:** Aunque las señales y features de contexto se construyen en `M5/M15/H1/H4`, la serie `M1` cruda se conserva íntegra para simular *intra-bar* la secuencia exacta de `SL -> BE -> Trailing -> TP -> Time-Stop`.

### 3.2 Separación Estricta: Pre-Trade vs Post-Trade vs Splits

| Bloque | Columnas / Contenido | Regla Temporal Estricta |
| :--- | :--- | :--- |
| **A. Identificadores y Metadatos** | `trade_uid`, `symbol`, `asset_family`, `engine_id`, `tf_signal`, `direction`, `t_entry`, `regime_id`, `session_id` | Conocido en `t_entry`; `trade_uid` y `t_entry` jamás entran como features del modelo. |
| **B. Features Pre-Trade (`X`)** | Estructura MTF (`M5/M15/H1/H4`), tendencia/pendientes EMA, volatilidad (`ATR_ratio`, `BB_width`, `ADR_used_pct`), microestructura (`body_to_range`, `wick_rejection`, `stop_hunt`), costo (`spread_atr`, `spread_sl_ratio`), ciclicidad horaria (`hour_sin/cos`, `weekday_sin/cos`). | **100% causal (`<= t_entry`)**. Escaladores (mediana/IQR) ajustados **solo en Train**. |
| **C. Etiquetas y Métricas Post-Trade (`Y`)** | `pnl_r_neto` (tras spread + slippage), `y_win = 1[pnl_r_neto > 0]`, `y_triple_barrier` (`+1 / 0 / -1`), `mfe_r`, `mae_r`, `bars_to_exit`, `exit_reason` (`tp`, `sl`, `be`, `trailing`, `time_stop`). | **Exclusivamente post-`t_entry`** (simulación M1). Prohibido incluir cualquiera de estas columnas (o derivadas como `mae_r`) en `X`. |

### 3.3 Partición Temporal Sellada (`Train / Val / Holdout 20%`)
Con ~3.4 meses de historia (`2026-08-19` a `2026-12-01`):
- **Train (`60%`, ~20 Ago – 20 Oct):** Entrenamiento base y ajuste de transformadores/escaladores.
- **Validation (`20%`, ~21 Oct – 10 Nov):** Selección de hiperparámetros, calibración probabilística (Platt/Isotonic) y selección de umbral.
- **Holdout Sellado (`20%`, ~11 Nov – 01 Dic):** **Intocable durante el desarrollo.** Evalúa rendimiento OOS final de los candidatos ganadores.
- **Purge & Embargo en fronteras:** Se purgan todas las señales de `Train` cuyo `t_exit` invada el inicio de `Val`, y se aplica un **embargo** equivalente al horizonte máximo del motor (`max_horizon_bars`) entre `Train -> Val` y `Val -> Holdout`.

### 3.4 Cobertura para los 5 Motores (`33_STRATEGY_ROUTER.md`)

| Motor (`engine_id`) | TF Señal | Condición de Disparo Candidata | Horizonte Máx. (Embargo) | Perfil de Salida Simulado en M1 |
| :--- | :---: | :--- | :---: | :--- |
| **`scalping`** | `M1 / M5` | Extremos de rango (`RANGE_MEAN_REVERT`), spread bajo | `20 min` (`4` velas M5) | BE `+0.8R`, TP fijo `1.5R` |
| **`intraday_zbr`** | `M5 / M15` | `zone_bos_retest` alineado con `H1` | `90 min` (`18` velas M5) | BE `+1.0R`, TP1 `1.5R` (50%) + TP2 `2.5R–3.0R` |
| **`trend_following`** | `M15 / H1` | Pullback a EMA/estructura en `TREND_STRONG` (`ADX_H1 >= 25`) | `360 min` (`24` velas M15) | BE **`+1.2R`**, TP1 `1.5R` (30%) + Chandelier `2.5*ATR_M15` |
| **`momentum_breakout`** | `M5 / M15` | Ruptura desde `COMPRESSION_SQUEEZE` (`ATR_ratio <= 0.72`) | `60 min` (`12` velas M5) | BE `+1.0R`, time-stop 2 velas M5 si re-entra en caja, trailing `1.5*ATR_M5` |
| **`trend_reversal`** | `M15 / H1` | `Sweep + CHoCH` en extremo `PDH/PDL/H4` (`EXHAUSTION_EXTREME`) | `120 min` (`8` velas M15) | BE `+1.0R`, TP1 `1.5R`/`EMA20_H1`, TP2 `2.5R` |

### 3.5 Features Aplicables por Cada Uno de los 6 Mercados (Especialistas)

| Mercado | Familia | Particularidades Físicas y Features Específicas Obligatorias | Features Descartadas / Restringidas |
| :--- | :--- | :--- | :--- |
| **`USTECm`** | `indices` | Alta sensibilidad a apertura NY (`08:30–11:59` Lima) y sesión Asia/NY tarde; incluir `ny_open_elapsed_min`, `adr_14_used_pct`, `vwap_ny_distance_atr`, `nasdaq_momentum_impulse` y `spread_sl_ratio`. | Señales fuera de horario líquido (`00:00–04:59` y `12:00–14:59` Lima). |
| **`US500m`** | `indices` | Misma física NY que `USTECm` pero menor beta y menor riesgo mínimo (`$0.32`/0.01 lot); incluir `ustec_lead_lag_corr_20` (correlación/divergencia relativa), `vwap_ny_distance_atr`, `bb_width_atr`. | Deshabilitar features de volumen tick si hay duplicidad con `USTECm` en el mismo clúster. |
| **`US30m`** | `indices` | Mayor ruido en mechas de apertura NY (`PF=0.76–0.80` histórico); exigir `wick_rejection_ratio`, `sweep_pdh_pdl_flag`, `adx_h1` (`>= 28` para Trend) y `spread_sl_ratio`. | Bloquear señales de Scalping y entradas previas a `09:30` Lima. |
| **`XAUUSDm`** | `gold` | Tendencias limpias en Londres-NY (`05:00–11:59` Lima) y reversión violenta en noche; incluir `london_ny_overlap_flag`, `adr_14_used_pct`, `round_number_prox_atr` (niveles `$10/$50`), `atr_ratio_20` y `dxy_proxy_eurusd_trend`. | Operativa nocturna (`12:00–04:59` Lima) excluida del set entrenable operativo. |
| **`EURUSDm`** | `forex` | Comportamiento más mean-reverting y sensible a spread (`< 1.2 pips`); incluir `spread_atr`, `spread_pips`, `london_fix_window`, `choppiness_index_14`, `mean_reversion_zscore_20`. | Lags de alto orden M1 (puro ruido en FX líquido). |
| **`EURJPYm`** | `forex` | Cruce híbrido EUR + JPY (mayor volatilidad direccional en Londres-NY); incluir `eurusd_alignment_h1`, `atr_ratio_20`, `kaufman_efficiency_ratio_10`, `sweep_asian_range_flag`. | Ventana tarde/noche (`12:00–04:59` Lima) vetada por baja liquidez y spread amplio. |

> **Nota sobre `BTCUSDTm`:** Aunque existen `99,999` velas M1 (`2026-09-21` a `2026-12-01`), se mantiene **estrictamente aislado en dataset experimental** (ver `35_BTC_EXPERIMENTAL.md` y `40_ML_RETRAINING_PLAN.md`), sin mezclarse con el Top 6.

---

## 4. Implementación Experimental y Resultados Reproducibles

- **Implementación experimental:** Pipeline offline determinístico: `(1) Carga M1 -> (2) Resampleo causal M5/M15/H1/H4 -> (3) Generadores de señales de los 5 motores -> (4) Simulador M1 de salidas con costes reales -> (5) Exportación Parquet particionada por engine_id y symbol`.
- **Resultados reproducibles actuales:** Inventario verificado de `99,999` velas M1 por cada uno de los `8` símbolos en [`manifest.json`](../../data/training/raw/manifest.json). La generación efectiva del Parquet v4 queda pendiente de ejecución.

---

## 5. Limitaciones y Trabajo Pendiente

- **Limitaciones:**
  - La ventana M1 disponible (`~3.4` meses: Ago–Dic 2026) cubre un único trimestre estacional; motores de menor frecuencia como `Trend Following` (`H1`) pueden generar pocas muestras (`N < 300` por símbolo) en esa ventana.
  - Los datos crudos OHLCV de MT5 no incluyen histórico tick-by-tick de *bid/ask spread*; debe modelarse con el spread medio/P75 verificado por sesión en MT5 o penalización conservadora.
- **Trabajo pendiente:**
  1. Capturar la tabla de spreads reales por sesión desde MT5 (cerrando el hueco de la sección 6 de `DATA_SNAPSHOT.txt`).
  2. Implementar el script constructor de `Dataset v4` y verificar cero fuga temporal mediante tests unitarios de invariancia ante truncamiento futuro (`truncation invariance test`).
  3. Ampliar la extracción histórica MT5 a `>= 6–12` meses de M1 para robustecer `Holdout 20%` en `Trend Following` y `Trend Reversal`.
