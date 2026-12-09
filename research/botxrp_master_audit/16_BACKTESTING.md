# 16. Diseño de Backtesting Profesional y Reproducible (BOTXRP)

**Equipo:** `quant-trading` + `backtesting-optimization` + `market-regime-analysis`  
**Objetivo:** Especificar un motor de backtesting institucional, auditable y libre de sesgos para validar `zone_bos_retest` y sus challengers antes de tocar cuentas Demo o Real.

---

## 1. Diagnóstico del Estado Actual

Actualmente el repositorio **no cuenta con un pipeline reproducible de backtesting histórico con modelado de microestructura**:
- Las decisiones recientes se basaron en muestras cortas de ejecución en vivo (`n = 68` en 2 días para ZBR; `n = 328` en 8 días Nov 26–Dic 03).
- Existen anomalías de registro (`exchange_desync_closed`, `n = 835`, suma `-$4,488.03`, incluyendo un outlier de `-$4,433.54` en `XAUUSDm` real) que contaminan cualquier análisis si no se depuran ni se separan modos (`demo` / `paper` / `real`).
- La configuración actual (`settings.json`) tiene `open_fee_rate = 0.0` y evalúa triggers sobre `close` de M1, lo que sobreestima rentabilidad si no se simula Bid/Ask real.

---

## 2. Arquitectura de Datos y Reproducibilidad

### 2.1 Fuentes y Granularidad
- **Nivel 1 (Obligatorio para señales y salidas intrabar):** Históricos **OHLCV M1 + Bid/Ask (o Spread real por vela)** descargados directamente del broker objetivo (**Exness MT5**) para los últimos **12–24 meses** por símbolo (`USTECm`, `XAUUSDm`, `EURUSDm`, `EURJPYm`, `US500m`, `US30m`).
- **Nivel 2 (Validación de alta precisión / estrés de ejecución):** **Ticks reales (Bid, Ask, Last, Flags)** de los últimos **3–6 meses** para validar la secuencia exacta intravela (si se toca SL antes que TP o BE dentro de la misma vela M1).
- **Reconstrucción Multi-Timeframe sin Look-Ahead:** Resamplear `M5`, `M15`, `H1` y `D1` (para `PDH`/`PDL`) estrictamente con `closed="left"`, `label="right"` y desplazamiento de 1 vela (`shift(1)`) para que en el timestamp `t` solo sean visibles velas **ya cerradas** (`<= t`).

### 2.2 Inmutabilidad y Versionado de Datasets
Cada corrida de backtest debe guardar un manifiesto JSON inmutable:
- `git_commit_sha`, `config_hash_sha256`, `dataset_sha256`, `symbol_specs_snapshot` (contract size, tick size, min_lot, lot_step, stop_level, swap), `random_seed` y `engine_version`.

---

## 3. Modelado Realista de Costos y Fricción de Ejecución

Un backtest que use solo `close` medio sin fricción es inválido en intradía M5/M15. El simulador debe modelar:

1. **Spread Variable (Bid/Ask real):**
   - `LONG`: abre a `Ask = mid + spread/2`, cierra (SL/TP/BE) a `Bid = mid - spread/2`.
   - `SHORT`: abre a `Bid = mid - spread/2`, cierra a `Ask = mid + spread/2`.
   - Usar el spread real histórico por vela/tick de Exness; si solo existe OHLCV, modelar spread dinámico por sesión (multiplicador `1.0x` en Londres/NY, `1.8x–2.5x` en rollover 17:00–18:00 Lima y noticias macro).
2. **Comisiones y Swaps:**
   - Exness Standard: comisión `$0` (integrada en spread), pero incluir parámetro explícito `commission_per_lot_roundtrip` para cuentas Raw/Zero (`$7/lote`) y **swap overnight** si una posición cruza el rollover diario (22:00 UTC), incluyendo triple swap los miércoles.
3. **Slippage Estocástico y Asimétrico:**
   - Órdenes de mercado y Stop Loss sufren slippage adverso modelado como:
     $$\text{Slippage} = \text{base\_ticks} + k \cdot \frac{\text{TR}_t}{\text{ATR}_{14}} \cdot \text{spread}_t$$
   - En eventos de alta volatilidad (`TR_t > 2.0 * ATR_14` o ventanas de noticias), aplicar penalización de `1.5x–3.0x` el spread.
   - **Regla pesimista intravela (sin ticks):** Si en una misma vela M1 el rango `[low, high]` toca tanto SL como TP/BE, **asumir siempre que se tocó SL primero**.
4. **Restricciones del Broker (MT5 Exness):**
   - Redondeo estricto a `min_lot = 0.01`, `lot_step = 0.01`.
   - Validación de `trade_stops_level` (distancia mínima de SL/TP al precio actual) y margen libre requerido (evitar sobre-apalancamiento silencioso en cuentas de `$50–$500`).

---

## 4. Protocolo de Validación Estadística (Anti-Overfitting)

### 4.1 División In-Sample (IS) / Out-of-Sample (OOS) y Walk-Forward (WFA)
- **Holdout Final Intocable (20%):** Los últimos 3–4 meses quedan sellados y solo se ejecutan **una vez** antes de aprobar un candidato a Shadow Mode.
- **Anchored / Rolling Walk-Forward Analysis (WFA):**
  - Ventana IS: **4 meses** (optimización de hiperparámetros restringida).
  - Ventana OOS: **1 mes** (evaluación ciega).
  - Paso: **1 mes** (mínimo 8–12 ventanas OOS concatenadas).
  - **Criterio de eficiencia WFA:** $\text{WFE} = \frac{\text{Expectancy}_{\text{OOS}}}{\text{Expectancy}_{\text{IS}}} \ge 0.50$. Si $\text{WFE} < 0.50$, el modelo está sobreajustado.
- **Purging & Embargo:** Eliminar o purgar trades abiertos en la frontera entre IS y OOS + embargo de 24h para evitar fuga de autocorrelación de volatilidad.

### 4.2 Análisis de Sensibilidad (Mesetas vs. Picos)
Evaluar perturbaciones de `±10%`, `±20%` y `±30%` en cada parámetro clave (`EMA20_H1`, `zone_tol`, `retest_tol`, `BE_R`, `partial_R`, `trailing_ATR_M5`):
- Un parámetro es **robusto** solo si pertenece a una **meseta estable** (Expectancy positiva y PF `>= 1.20` en todo el vecindario `±20%`).
- Si el rendimiento colapsa al mover un parámetro 10%, descartar la configuración por sobreajuste.

### 4.3 Simulación de Monte Carlo y Estrés de Secuencia
Sobre la serie de retornos en `R` del OOS concatenado (mínimo `n >= 200` trades por símbolo o `>= 400` en portafolio):
1. **Bootstrap con reemplazo (5,000 iteraciones)** y **Block Bootstrap** (bloques de 5–10 trades para preservar clustering de volatilidad y rachas de pérdidas).
2. **Inyección de estrés:**
   - Eliminar el **top 5% de mejores trades** (verifica que el edge no dependa de 2–3 outliers).
   - Incrementar spread/slippage en **+25% y +50%**.
   - Saltar aleatoriamente **10% de las entradas** (simula desconexiones, requotes o bloqueos de margen).
3. **Métricas de salida obligatorias:** Mediana de Equity, `P95 MaxDD`, `P99 MaxDD`, `Prob(DD >= 20%)`, `Prob(DD >= 30%)`, `Prob(Ruin)` y máxima racha de pérdidas `P95`.
   - *Referencia actual (`DATA_SNAPSHOT.txt`):* Con `+0.023R/trade` y riesgo `3%`, `P95_DD = 35.6%–36.5%` y `Prob(DD >= 30%) = 13.5%–14.4%` (inaceptable). Con `+0.214R/trade` y riesgo `1%–2%`, `P95_DD = 5.8%–11.9%` y `Prob(DD >= 30%) = 0.0%`.

---

## 5. Prevención de Sesgos Críticos

| Sesgo | Manifestación Típica en BOTXRP | Mitigación Obligatoria |
| :--- | :--- | :--- |
| **Look-Ahead Bias** | Usar `h1.iloc[-1]` o `m15.iloc[-1]` con la vela aún en formación (`close` parcial) o `PDH/PDL` del día actual. | Indexar todas las series HTF al timestamp de cierre confirmado (`shift(1)`). Pruebas unitarias de causalidad (truncar el DataFrame en `t` debe producir exactamente la misma señal que el DataFrame completo en `t`). |
| **Sesgo de Selección (Data Snooping)** | Probar 20 símbolos y 50 combinaciones de horas/parámetros y quedarse con los 4 símbolos ganadores de la última semana. | Registrar **todos** los experimentos probados (`N_trials`) y aplicar **Deflated Sharpe Ratio (DSR)** o corrección de **Benjamini-Hochberg / White's Reality Check** sobre el p-value. |
| **Sesgo de Supervivencia / Régimen Único** | Evaluar solo Nov 26–Dic 03 (mercado tendencial alcista en índices/oro). | Exigir desglose de métricas en al menos **3 regímenes históricos**: tendencia alcista, tendencia bajista y rango lateral/alta volatilidad. |
| **Fuga de Correlación de Portafolio** | Tratar `USTECm`, `US500m` y `US30m` como 3 fuentes independientes de alfa. | Medir matriz de correlación de retornos diarios/por sesión y evaluar el Drawdown **agregado de portafolio**, no la suma aislada de activos. |

---

## 6. Criterios Cuantitativos Mínimos para Aprobar Backtest (Gate 1)

Ninguna estrategia o cambio de parámetros pasa a Shadow Mode sin cumplir **simultáneamente** en OOS concatenado (costos + slippage incluidos):
- **Muestra mínima:** `n >= 150` trades por símbolo (`>= 300` en portafolio) cubriendo `>= 6` meses.
- **Expectancy neta:** `>= +0.15R/trade` (con límite inferior del IC 95% por bootstrap `> 0.0R`).
- **Profit Factor (PF):** `>= 1.30` (y `>= 1.15` tras eliminar el top 5% de ganadoras).
- **Calmar / Recovery Factor:** `Net PnL / MaxDD >= 2.0`.
- **Monte Carlo (`1%` riesgo/trade):** `P95_DD <= 12%` y `Prob(DD >= 25%) < 1.0%`.
- **Sensibilidad:** Meseta estable en `±20%` de parámetros clave y `WFE >= 0.50`.
