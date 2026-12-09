# 31. Optimización de Salidas, Captura de Tendencias e Integración RAG + ML (Sin Lookahead)

> **Alcance:** Auditoría técnica y diseño arquitectónico de salidas (`risk-management` + `execution-optimization` + `ai-ml-engineering`). Solo lectura en código/config/DB; documento normativo en `research/botxrp_master_audit/`.

---

## 1. Diagnóstico Verificado del Motor de Salidas Actual

El análisis de [`backend/services/position_evaluator.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/position_evaluator.py), [`backend/execution/execution.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py), [`config/settings.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json) y [`DATA_SNAPSHOT.txt`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt) revela **cinco cuellos de botella estructurales** que impiden capturar tendencias de 15m a 6h+ y producen una asimetría negativa de payoff (`AvgW < |AvgL|`):

### 1.1 Evidencia de Asimetría Negativa (02–03 Dic, `DEC02_DEC03_ZBR`)

| Mercado | Trades (`n`) | Win Rate | Net PnL | Avg Win | Avg Loss | Ratio `AvgW / |AvgL|` | MaxL | Diagnóstico de Salida |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **USTECm** | 15 | 73.3% | +$30.92 | +$8.31 | -$15.13 | **0.55x** | 2 | Gana corto, pierde completo (`LONG PF=38.96`, `SHORT PF=0.13`) |
| **US500m** | 11 | 54.5% | -$59.90 | +$7.34 | -$20.79 | **0.35x** | 4 | Payoff severamente invertido; pérdidas 2.83x mayores que ganancias |
| **US30m** | 11 | 72.7% | -$8.17 | +$3.14 | -$11.09 | **0.28x** | 1 | 72.7% WR y aun así negativo por salidas prematuras / SL amplio |
| **XAUUSDm** | 9 | 77.8% | +$50.31 | +$13.53 | -$22.20 | **0.61x** | 2 | Dependiente de WR extremo; una pérdida borra 1.64 ganadoras |
| **EURUSDm** | 6 | 66.7% | +$25.08 | +$14.43 | -$16.32 | **0.88x** | 1 | TP fijo `0.0025` corta recorridos tendenciales |
| **EURJPYm** | 16 | 62.5% | +$51.52 | +$10.39 | -$8.73 | **1.19x** | 2 | Único mercado > 1.0x, pero limitado por `take_profit_pct: 0.0028` |

> **Impacto estadístico (`DATA_SNAPSHOT.txt`):** Con el perfil actual (`ACTUAL_68_ZBR`), la esperanza matemática es apenas **`+0.023R/trade`**. Optimizar el filtro + salidas hacia **`+0.214R/trade`** (`POST_FILTRO_LONG_LIKE`) eleva la mediana a 100 trades en $100 (riesgo 2%) de **$103.07** (P95 DD 25.5%) a **$150.15** (P95 DD 11.7%).

### 1.2 Descalibraciones Verificadas en Código y Configuración

1. **Breakeven anulado de facto en `XAUUSDm` y `USTECm`:** En `position_evaluator.py:L441`, `be_trigger_dist = max(entry * breakeven_trigger, atr_val * 1.2)`. Como `config/settings.json` tiene `breakeven_trigger_pct: 0.05` (**5.0%**) en `XAUUSDm` y `USTECm`, el `max()` siempre elige 5%, un umbral inalcanzable intradía. En contraste, `US30m` (`0.001`) y `EURJPYm` (`0.0007`) arman BE demasiado cerca del ruido M1.
2. **Trailing Stop inalcanzable en los 6 mercados Top 6:** `trailing_activation_pct: 0.015` (**1.5%**) y `trailing_distance_pct: 0.004` (**0.4%**) en los 6 símbolos (`settings.json:L242,273,406,438,535,627`). Un movimiento de 1.5% en `EURUSDm` (~160 pips) o `US500m` (~90 puntos) rara vez ocurre en 15m–2h, dejando el trailing apagado durante toda la tendencia media.
3. **`profit_lock_activation_usd: 45.0` y `ratchet_floor` en USD fijos:** En `settings.json`, los 6 mercados tienen activación en **$45 USD** (inalcanzable con lotes 0.01–0.04 en cuentas de $50–$200). A la inversa, si se bajara el umbral, `position_evaluator.py:L154-179` aplica escalones fijos en dólares (`peak >= $2.0 -> $1.35`, `>= $4.0 -> $2.80`, `>= $7.0 -> $5.00`, retención 50%–70%) que **no escalan con `R` ni con el lotaje**, estrangulando runners en cuanto superan $2–$7 USD.
4. **Cierre parcial bloqueado en 0.01 lotes:** `take_profit_ladder` (`target_pct: 0.0025`, `close_ratio: 0.5`) exige `position.quantity >= 0.02` (`position_evaluator.py:L480`, `execution.py:L601`). En cuentas pequeñas que deban operar 0.01 lotes, el parcial nunca se ejecuta.
5. **Código muerto y brecha de observabilidad:** `position_evaluator.py:L506-521` calcula `strong_trend`, `rsi_extreme`, `wick`, `engulfing` y `trade_age` pero no los usa (`return {"should_close": False}`). Además, [`BIG_MOVES_SNAPSHOT.txt`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/BIG_MOVES_SNAPSHOT.txt) muestra `n=0` en todos los buckets de duración (02–03 Dic) por falta de registro estructurado de `hold_minutes`, `MFE` y `MAE` al cierre.

---

## 2. Regla Inviolable: Prohibición Absoluta de Ampliar el Stop Loss Inicial

> **REGLA HARD-INVARIANT DE RIESGO:**
> El `initial_stop_loss_price` fijado en `execution.py:L498` define **`1R` (pérdida máxima monetaria autorizada)**. **Queda estrictamente prohibido** que cualquier módulo (evaluador de salidas, trailing, RAG, ML, LLM o reajuste post-entrada) mueva `stop_loss_price` en contra de la posición.

- **Invariante matemática:**
  - Para **LONG**: `new_sl >= current_sl >= initial_stop_loss_price` (monótonamente no decreciente).
  - Para **SHORT**: `new_sl <= current_sl <= initial_stop_loss_price` (monótonamente no creciente).
- **Aplicación:** Si una entrada es rechazada por `max_initial_loss_usd` o `risk_budget`, se reduce el lote o se cancela la orden (`execution.py:L314-333`); **nunca** se amplía el SL tras la apertura ni se promedia a la baja (no martingale / no averaging down).

---

## 3. Arquitectura de Captura de Tendencias por Horizonte (15m a 6h+)

Para capturar desde impulsos intradía de 15m hasta tendencias de sesión completa (6h+) sin estrangular retrocesos normales, la gestión de salida debe pasar de **porcentajes fijos y dólares absolutos** a **múltiplos de riesgo (`R`) + volatilidad (`ATR`) + estructura HTF (M5/M15/H1)**.

| Horizonte Objetivo | Perfil de Movimiento | Fase de Gestión Activa | Regla de Protección / Trailing | Salida Esperada |
| :--- | :--- | :--- | :--- | :--- |
| **0–15 min** (Maduración) | Impulso inicial + ruido M1 | **Fase 0: Protección Inicial** | SL técnico intacto (`-1.0R`). No mover a BE en micro-mechas (`age < 150s` o `< +0.8R`). Invalidación estructural institucional activa (`evaluate_institutional_invalidation`). | `-1.0R` (SL) o invalidación temprana (`-0.4R` a `-0.7R`) |
| **15–30 min** (Scalp / Impulso) | +1.0R a +1.5R | **Fase 1: BE Adaptativo** | Al alcanzar `+1.0R` (o `>= 1.5 * ATR_M5`), mover SL a **BE + costos** (`entry + spread + fees + buffer`). | `0.0R` (BE) si falla continuación |
| **30–60 min** (Extensión M5) | +1.5R a +2.5R | **Fase 2: Parcial + ATR Trail** | Si `qty >= 0.02`: cerrar 40%–50% en `+1.5R` a `+2.0R`. Activar **ATR Trailing** (`2.0 * ATR_M5`) sobre el remanente. | `+0.8R` a `+1.5R` asegurados |
| **1–2 horas** (Tendencia M15) | +2.5R a +4.0R | **Fase 3: Structural Trail M15** | Cambiar trail de M5 a **swings estructurales M15** (`último Higher Low` en LONG / `Lower High` en SHORT `- 0.5 * ATR_M15`). | Captura `+2.0R` a `+3.5R` |
| **2–4 horas** (Sesión H1) | +4.0R a +6.0R | **Fase 4: Runner H1** | Trail por `EMA20_M15` o `2.5 * ATR_M15` + filtro **CHoCH M15** confirmado al cierre de vela (nunca por mecha M1). | Captura `+3.5R` a `+5.5R` |
| **4–6h+** (Tendencia Macro) | > +6.0R | **Fase 5: Runner Macro / Cierre de Sesión** | Trail por swing estructural H1 (`3.0 * ATR_M15`) + cierre/ajuste estricto antes de ventanas bloqueadas (`blocked_utc_hours`) o eventos macro (`macro_shield_enabled`). | Captura colas derechas (`+6R+`) |

---

## 4. Evaluación Comparativa de Mecanismos de Salida

| Mecanismo | Ventaja Principal | Riesgo / Punto de Falla | Veredicto para BOTXRP | Configuración Recomendada |
| :--- | :--- | :--- | :--- | :--- |
| **1. ATR Trailing** | Se adapta automáticamente a la volatilidad real de cada mercado (`XAU` vs `EURUSD`). | En M1 saca por ruido; requiere timeframe M5/M15. | **APROBADO (Base)** | Activar a `+1.5R`; distancia `2.0 * ATR_M5` (Fase 2) escalando a `2.5 * ATR_M15` (Fase 4). |
| **2. Structural Trailing** | Respeta la geometría real del mercado (HL/LH), ideal para 1h–6h+. | Más lento en reversiones en V (devuelve más ganancia si no hay aceleración). | **APROBADO (Runners > +2.5R)** | Usar último swing validado M15/H1 `± 0.5 * ATR_M15` solo tras superar `+2.5R`. |
| **3. Breakeven Adaptativo** | Elimina riesgo de capital una vez confirmado el desplazamiento. | Si se activa muy pronto (`< 0.8R` o `< 1.2 * ATR_M5`), convierte ganadoras en BE. | **APROBADO (Reemplaza `0.05` fijo)** | Activar a `max(1.0R, 1.5 * ATR_M5)` con offset real de spread + comisión. |
| **4. Parcial + Runner** | Reduce varianza psicológica y financia el runner sin riesgo. | Imposible con `0.01` lotes; reduce el payoff máximo si se cierra > 50% muy pronto. | **CONDICIONAL (`qty >= 0.02`)** | Solo si `qty >= 0.02`: cerrar 50% en `+1.5R` y dejar 50% en runner sin TP fijo. Si `qty == 0.01`: 100% ATR/Structural Trail. |
| **5. Salida por CHoCH / Agotamiento / Momentum** | Protege beneficios ante reversión real sin esperar a devolver 2.5 ATR. | En M1 genera falsas salidas constantes por mechas. | **APROBADO SOLO EN M5/M15** | Exigir cierre de vela M5/M15 rompiendo estructura (CHoCH) + divergencia momentum/MACD, **solo si `PnL >= +1.5R`**. Prohibido en M1. |
| **6. TP Dinámico** | Captura liquidez en zonas institucionales (HTF High/Low, POC, FVG opuesto). | Un TP fijo porcentual (`0.0025`) trunca colas largas en días de tendencia. | **APROBADO (Solo como parcial o TP elástico)** | Usar zonas HTF para parcial o apretar trailing (`1.2 * ATR_M5`), **no** como techo duro único en mercados tendenciales (`XAU`, `USTEC`, `US30`). |

> **Eliminación recomendada:** Reemplazar el `ratchet_floor` en dólares fijos (`position_evaluator.py:L154-179`) por una curva expresada **exclusivamente en múltiplos de `R`** (ej. a `+2.0R` retener `>= +0.8R`; a `+3.0R` retener `>= +1.8R`; a `+5.0R` retener `>= +3.5R`), haciendo la lógica invariante al tamaño de cuenta ($50, $100, $200 o $5,000) y al lotaje.

---

## 5. Métricas Obligatorias: MFE, MAE y Eficiencia de Salida

Para auditar y optimizar salidas con rigor cuantitativo, cada posición cerrada en PostgreSQL (`trades.context_json` / `positions`) debe persistir:

| Métrica | Fórmula | Qué Diagnostica | Umbral Objetivo (BOTXRP) |
| :--- | :--- | :--- | :--- |
| **MFE (`max_favorable_excursion_r`)** | `max_favorable_pnl_usd / initial_risk_usd` | Potencial real de la entrada antes de revertir | Mediana ganadores `>= 2.2R` |
| **MAE (`max_adverse_excursion_r`)** | `abs(min_adverse_pnl_usd) / initial_risk_usd` | Precisión del timing de entrada y suficiencia del SL | Percentil 80 de ganadoras `<= 0.65R` |
| **Exit Efficiency (`exit_efficiency`)** | `realized_pnl_r / max(mfe_r, 1e-6)` (para `mfe_r >= 1.0`) | Qué porcentaje del recorrido favorable captura el motor de salida | **`>= 55%`** en trades con `MFE >= 1.5R` |
| **Giveback Ratio (`giveback_r`)** | `mfe_r - realized_pnl_r` | Ganancia devuelta por trailing lento o falta de CHoCH | `<= 0.8R` en scalps; `<= 1.5R` en runners |
| **Edge Ratio (`E-Ratio`)** | `avg(MFE_r) / avg(MAE_r)` por horizonte (15m, 30m, 1h, 2h, 4h) | Si la ventaja de la señal persiste o decae con el tiempo | `> 1.30` en horizontes activos |
| **Duración Real (`hold_minutes`)** | `(closed_at - opened_at) / 60` | Corrige el `n=0` actual en `BIG_MOVES_SNAPSHOT.txt` | 100% de cierres etiquetados |

---

## 6. Integración de RAG y ML: Modelos de Entrada y Salida Independientes (Zero Lookahead)

Actualmente el repositorio cuenta con [`backend/intelligence/ml_filter.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/intelligence/ml_filter.py) (modelo único de calidad de entrada) y [`backend/intelligence/rag_memory.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/intelligence/rag_memory.py) (`RAGMemoryEngine` con `TradeMemoryEntry` basado en similitud coseno). **Un error grave sería usar el mismo modelo para decidir entradas y salidas** o mezclar features post-entrada en el entrenamiento de entradas.

### 6.1 Separación Estricta de Modelos

| Dimensión | Modelo A: **Entrada** (`entry_quality`) | Modelo B: **Salida / Gestión** (`exit_policy_model`) |
| :--- | :--- | :--- |
| **Pregunta que responde** | *¿Tiene esta señal en `t0` esperanza positiva (`E[R] > 0`)?* | *Dado el estado actual en `t > t0`, ¿conviene mantener (`HOLD`), apretar trail (`TIGHTEN`) o cerrar (`EXIT`)?* |
| **Features permitidas (strictly causal)** | Solo datos cerrados en `<= t0`: estructura HTF, `ATR_M5/M15`, `ADX`, `RSI`, spread, sesión horaria, `asset_family`, setup canónico, `RAG_entry_insight`. | Estado en `t` conocido hasta la vela cerrada `t`: `age_minutes`, `current_r`, `mfe_r_so_far`, `mae_r_so_far`, `drawdown_from_mfe_r`, pendiente `EMA20_M5/M15`, `ADX(t)`, `CHoCH_M5/M15(t)`, `RAG_exit_profile`. |
| **Variable objetivo (Label)** | `y_entry = 1` si `realized_r > 0` (o regresión sobre `clipped_r` con política de salida fija). | `y_exit(t) =` ganancia incremental futura `R(t_final) - R(t)` si se mantiene vs cierre inmediato (clasificación `HOLD` vs `TIGHTEN/EXIT`). |
| **Acción permitida** | Filtrar/puntuar entrada (`allow / block / size_mult <= 1.0`). | Solo **proteger o acelerar salida**: apretar trailing, disparar parcial o cerrar. **NUNCA ampliar SL inicial**. |

### 6.2 Integración de RAG sin Fuga de Información (Zero Lookahead)

1. **Memoria RAG Dual (o enriquecida por fase):**
   - Extender `TradeMemoryEntry` con campos post-cierre (`mfe_r`, `mae_r`, `hold_minutes`, `exit_reason`, `peak_time_minutes`) **solo escritos después del cierre confirmado**.
   - **En `t0` (Entrada):** `RAGMemoryEngine` recupera `k` vecinos históricos cuyo `timestamp < t0` y devuelve `RAGMemoryInsight` + percentiles históricos de `MFE_r` y `peak_time_minutes` para configurar el perfil inicial del runner (ej. si los vecinos análogos en `USTECm` sesión mañana alcanzan mediana `MFE = 2.8R` en 45 min, se usa perfil *Trend Runner*; si alcanzan `1.1R` en 12 min, perfil *Scalp*).
   - **En `t > t0` (Salida):** Consultar la distribución empírica de los vecinos recuperados en `t0`: si el trade actual ya superó el percentil 75 de `MFE_r` histórico y aparece debilidad M5/M15, el evaluador pasa a `TIGHTEN` (`1.2 * ATR_M5`).
2. **Protocolo Anti-Lookahead (Obligatorio para Backtest y Entrenamiento):**
   - **Split temporal estricto (Walk-Forward / Purged K-Fold con embargo):** Nunca usar split aleatorio (`train_test_split(..., shuffle=True)`). Todo entrenamiento para predecir el día `D` solo puede ver trades cerrados con `closed_at < start_of_day(D)`.
   - **Timestamp causal en RAG:** En backtest/simulación, filtrar el índice RAG con `entry.closed_at < current_candle_time`. Prohibido incluir trades aún abiertos en `t` o cerrados en el futuro.
   - **Separación de modos:** Excluir registros `exchange_desync_closed` con outliers corruptos (ej. `-$4,433.54` en `DATA_SNAPSHOT.txt:L22`) y no mezclar `paper` con `real/demo` sin ponderación explícita.
   - **Fallback determinista (`fail_open` seguro):** Si ML o RAG no tienen suficientes muestras (`effective_samples < 8` o baja confianza), la posición **siempre** queda protegida por las reglas deterministas (SL inicial + BE adaptativo + ATR/Structural Trailing).

---

## 7. Criterios de Aceptación para Activar el Nuevo Motor de Salidas

El rediseño de salidas solo se considerará validado y listo para pasar de `demo` a `real` cuando cumpla **todos** estos umbrales en una muestra mínima de `n >= 100` trades cerrados (walk-forward + demo):

1. **Invariante de SL:** `0` violaciones de `stop_loss_price` ampliado respecto a `initial_stop_loss_price` (100% cumplimiento auditado).
2. **Payoff positivo:** Ratio `AvgW / |AvgL| >= 1.35` en el portafolio Top 6 (vs `0.28–0.88` actual en 5 de 6 mercados).
3. **Expectancy:** Esperanza neta `>= +0.20R/trade` con `Profit Factor >= 1.50`.
4. **Eficiencia de salida:** `Exit Efficiency >= 55%` en trades con `MFE >= 1.5R`, y `100%` de trades cerrados con `hold_minutes`, `mfe_r` y `mae_r` registrados en PostgreSQL.
5. **Captura de tendencias:** Al menos `15%` de los trades ganadores superan `+2.5R` y duran `> 30 min`, sin que las pérdidas individuales excedan `-1.05R` (incluyendo slippage).
6. **Validación ML/RAG:** El modelo de salida supera al baseline determinista (ATR + Structural Trail) en `Sharpe` y `Expectancy (R)` fuera de muestra (out-of-sample walk-forward) con cero fuga temporal verificada por test automatizado.
