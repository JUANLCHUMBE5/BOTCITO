# 10. Auditoría Cuantitativa de Estrategias y Gestión de Salidas (BOTXRP)

**Equipo:** `quant-trading` + `backtesting-optimization` + `market-regime-analysis`  
**Alcance:** Auditoría de solo lectura sobre [zone_bos_retest.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py), [position_evaluator.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/position_evaluator.py), [market_entries.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/market_entries.py), [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json) y [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt).

---

## 1. Diagnóstico Ejecutivo

La estrategia activa (`strategy_mode = "zone_bos_retest"`) presenta una **asimetría negativa severa entre su diseño teórico (RR 1:3) y su distribución empírica realizada (AvgW/AvgL entre 0.28 y 0.88 en 5 de 6 mercados)**. En la muestra limpia ZBR (02–03 Dic, Top 6, `n = 68`), el sistema logra un Win Rate alto (54.5%–77.8%) pero una esperanza matemática casi nula (**`+0.023R/trade`**, Net PnL `+$89.76` en 68 cierres).

Las **dos causas raíz cuantitativas** verificadas en el código son:
1. **Ausencia de filtro direccional macro en 5 de 6 activos:** `_h1_ema20_bias(h1)` está hardcodeado exclusivamente para `EURUSD` (`zone_bos_retest.py:L287`). Los cortos contratendencia en `USTECm` (`-$50.70`, PF `0.13`) y `XAUUSDm` (`-$21.71`, PF `0.00`) destruyeron la mayoría del alfa.
2. **Desacople de escala entrada vs. salida (truncamiento de cola derecha):** Las entradas se definen con riesgo estructural M5/M15 (`1R`), pero `position_evaluator.py` gestiona parciales, BE y trailing usando **ATR de M1, porcentajes fijos (`0.06%–0.25%`) y escalones en USD fijos**, cortando ganadoras alrededor de `0.3R–0.6R` mientras las perdedoras cierran en `-1.0R`.

---

## 2. Auditoría Forense de `zone_bos_retest.py`

| Componente | Implementación Actual | Defecto Cuantitativo / Riesgo | Severidad |
| :--- | :--- | :--- | :---: |
| **Filtro H1 EMA20** ([L251-L260](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L251-L260), [L287](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L287)) | `allowed_direction = _h1_ema20_bias(h1) if "EURUSD" in sym_upper else None` | Solo protege `EURUSDm` (PF `1.77` en ZBR; `2.11` en Nov26–Dic03). `USTECm`, `US500m`, `US30m`, `XAUUSDm` y `EURJPYm` operan contra tendencia H1 sin restricción. Además usa `close > ema20` sin pendiente ni buffer ATR (whipsaw en lateralidad). | **Crítica** |
| **Detección de Zonas** ([L62-L77](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L62-L77)) | Mezcla PDH/PDL + pivots H1 (40 velas) + pivots M15 (35 velas) + 5 niveles redondos. Tolerancia `zone_tol = 1.0 * ATR`. | **Sobre-saturación de zonas:** genera ~25–45 niveles simultáneos. Con tolerancia `±1 ATR`, casi cualquier vela cae "en zona importante", diluyendo el poder discriminativo del filtro. | **Alta** |
| **Ventana BOS / Retest** ([L139-L146](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L139-L146)) | `tail = 14` velas: `prior` (9 velas), `bos_window` (4 velas), `confirm` (1 vela). | Un extremo de 9 velas en M5 equivale a solo 45 minutos (ruido microestructural), no a un quiebre estructural institucional. Además exige que la vela de confirmación sea exactamente `iloc[-1]` sin ventana de retest multi-vela. | **Alta** |
| **Sesgo de Prioridad Direccional** ([L164-L246](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L164-L246)) | Evalúa `SHORT` primero y hace `return` inmediato antes de evaluar `LONG`. | En velas de alta volatilidad o rangos estrechos introduce sesgo estructural hacia cortos cuando ambos bloques coinciden. | **Media** |
| **Filtro de Acumulación M5** ([L95-L119](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L95-L119)) | Bloquea si `flips >= 3` y `small_bodies >= 2`, o `total_span < 1.6 * atr_m5` y `small_bodies >= 3`. | Conceptualmente útil para evitar chop, pero en rupturas tras compresión (NR4/NR7) puede bloquear los mejores inicios de expansión. | **Media** |
| **Scoring y RR Hardcodeados** ([L196](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L196), [L286](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L286)) | `score = 88.0` (M15) / `84.0` (M5); `rr_target = 3.0` (`2.0` BTC). | El score es binario (no mide calidad del impulso, volumen ni distancia a liquidez opuesta), haciendo inútil el ranking por score en `strategy.leverage_*` y prioridades de portafolio. | **Media** |

### Evidencia Empírica por Mercado (`DEC02_DEC03_ZBR`, `n = 68`)

| Mercado | `n` | WR | Net PnL | PF | AvgW | AvgL | Ratio `AvgW/|AvgL|` | Diagnóstico Direccional |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **USTECm** | 15 | 73.3% | `+$30.92` | 1.51 | `+$8.31` | `-$15.13` | **0.55** | LONG `+$81.62` (PF 38.96) vs SHORT `-$50.70` (PF 0.13) |
| **XAUUSDm** | 9 | 77.8% | `+$50.31` | 2.13 | `+$13.53` | `-$22.20` | **0.61** | LONG `+$72.02` (PF 4.17) vs SHORT `-$21.71` (PF 0.00) |
| **EURJPYm** | 16 | 62.5% | `+$51.52` | 1.98 | `+$10.39` | `-$8.73` | **1.19** | Único con ratio `>1.0`. LONG PF `2.81`, SHORT PF `1.43` |
| **EURUSDm** | 6 | 66.7% | `+$25.08` | 1.77 | `+$14.43` | `-$16.32` | **0.88** | Único con filtro H1 EMA20 (100% SHORT alineados) |
| **US30m** | 11 | 72.7% | `-$8.17` | 0.76 | `+$3.14` | `-$11.09` | **0.28** | Ganadoras estranguladas (`$3.14` vs `-$11.09`) |
| **US500m** | 11 | 54.5% | `-$59.90` | 0.42 | `+$7.34` | `-$20.79` | **0.35** | Peor activo (`MaxDD $78.99`); alta correlación redundante con USTEC |

> **Validación estadística de la muestra:** Con `n = 68` en solo 2 días (02–03 Dic), el poder estadístico es insuficiente para declarar edge definitivo (`SE` alto; p-value no significativo para `+0.023R`). La serie `POST_FILTRO_LONG_LIKE` (`n = 40`, `+0.214R/trade`) muestra el potencial real al eliminar contratendencia, pero requiere validación OOS multi-régimen.

---

## 3. Auditoría de Gestión de Posición: BE, Parcial y Runner en Múltiplos R

### 3.1 Defectos Críticos en `position_evaluator.py`
1. **BE prematuro calibrado en M1** ([L441-L455](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/position_evaluator.py#L441-L455)): `be_trigger_dist = max(entry * breakeven_trigger, atr_val * 1.2)` usa `row` (vela **M1**). En índices/oro, `1.2 * ATR_M1` es apenas `0.25R–0.45R` del stop M5/M15. El precio regresa en ruido normal y barre el BE.
2. **Parcial (`take_profit_ladder`) desconectado de R** ([L479-L501](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/position_evaluator.py#L479-L501)): `settings.json` fija `target_pct = 0.0025` (0.25%) y `close_ratio = 0.50` para todos los activos. En `US500m` (`fixed_stop_loss_pct = 0.004`), el parcial se dispara a `0.625R` y arma BE de inmediato, limitando la ganancia cuando el runner toca BE a `+0.31R` contra pérdidas de `-1.0R`.
3. **Ratchet de `profit_lock` en USD absolutos** ([L153-L173](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/position_evaluator.py#L153-L173)): Escalones fijos (`$0.70 -> $0.40`, `$2.00 -> $1.35`, `$20.00 -> $16.00`) rompen la invariancia de escala (no sirven igual para cuenta de `$50` que de `$2,000`).
4. **Cómputo muerto por ciclo** ([L506-L521](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/position_evaluator.py#L506-L521)): Calcula `current_pnl`, `ema20`, `ema50`, `strong_trend`, `rsi_extreme`, `wick`, `body`, `engulfing` y `trade_age` cada 2s sin usarlos.

### 3.2 Rediseño Matemático Propuesto (100% en Múltiplos R)

Definir `R_initial = |entry_price - initial_stop_loss_price|` (persistido inmutable al abrir):
- **Zona de respiración (`0.0R` a `+1.0R`):** Prohibido mover SL a BE o cerrar parciales. Dejar que la estructura M5/M15 trabaje sin estrangulamiento.
- **Hito 1 (`+1.0R` o `+1.2R`):**
  - Opción A (Conservadora / Cuenta pequeña): Cerrar **40%–50%** en `+1.2R` y mover SL a **BE + costos** (`+0.05R`).
  - Opción B (Óptima en Expectancy para RR 1:3): **No cerrar parcial antes de `+1.5R`**; mover SL a BE únicamente al alcanzar `+1.2R` (o tras cierre de vela M5 más allá de `+1.0R`).
- **Runner (`+1.5R` a `+3.0R+`):**
  - Trailing estructural en **M5** (último swing low/high confirmado o `Chandelier Exit = High_N - 2.0 * ATR_M5`), **nunca** `ATR_M1`.
  - Take Profit final en `+3.0R` (o liquidez HTF más cercana si está entre `2.2R` y `3.5R`).
- **Cálculo de Expectancy resultante (simulación analítica):** Con WR actual `60%` sobre setups filtrados:
  - *Actual:* `0.60 * (+0.50R) - 0.40 * (1.0R) = -0.10R` (requiere WR > 67% solo para empatar).
  - *Propuesto (R-múltiplos, 50% en +1.2R, 50% runner promedio +2.4R, 15% BE, 35% SL):* `0.50 * (+1.80R) + 0.15 * (0R) - 0.35 * (1.0R) = +0.55R` bruto (`~+0.40R` neto tras slippage/spread).

---

## 4. Comparación Cuantitativa de Familias de Estrategias y Regímenes

Evaluación comparativa para el universo Top 6 (Índices US, XAU, Majors/Crosses FX) en intradía (M5/M15/H1):

| Familia de Estrategia | Mecanismo Core | Régimen Óptimo | Régimen Letal | Ventaja en BOTXRP | Riesgo / Costo de Fricción |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Zone BOS + Retest (Actual + H1 EMA20)** | Quiebre estructural M5/M15 en zona HTF + pullback + confirmación. | Tendencia limpia / post-expansión (Sesión Mañana Lima 05–11h, PF `1.48`). | Rango estrecho, chop nocturno (18–23h, PF `0.90`, MaxDD `$134.51`). | Entradas con SL estructural acotado y alto RR teórico (`1:2.5–1:3`). | Sensible a retest fallidos y truncamiento por BE prematuro. |
| **2. Trend Following (Donchian / EMA Ribbon + ADX)** | Continuación en dirección H1/H4 tras pullback a EMA20 M15 cuando `ADX_H1 >= 22`. | Tendencia sostenida (XAUUSDm, USTECm, EURJPYm). | Mercados laterales (whipsaw repetitivo). | Simplicidad extrema (3 parámetros), baja tasa de sobreajuste, fácil de backtestear. | WR moderado (38%–48%); requiere disciplina estricta para dejar correr runners. |
| **3. Momentum / Impulse Continuation** | Expansión de rango + volumen relativo (`RVOL >= 1.5`) + ruptura de máximo/mínimo de sesión. | Aperturas Londres (02–05h Lima) y NY (08–11h Lima). | Horarios de baja liquidez (12–15h Lima: WR `0%–40%`). | Captura movimientos explosivos donde `BOS+Retest` nunca retrocede y pierde el trade. | Mayor slippage en mercado rápido y stops iniciales más amplios. |
| **4. Mean Reversion (VWAP / Bandas + RSI/Z-Score)** | Retorno a la media en extremos estadísticos (`|Z| >= 2.0`) solo cuando `ADX_H1 < 18`. | Rango / compresión de volatilidad (EURUSDm, tarde/noche). | Tendencias fuertes unidireccionales (riesgo de cola / blow-up). | Alto WR (60%–72%) y descorrelación con estrategias tendenciales. | **Peligroso en cuentas pequeñas** si no tiene hard-stop estricto y veto de noticias. |
| **5. Volatility / Session Breakout (ORB / London-NY Box)** | Ruptura de caja de pre-sesión (Asia o primeros 30–60 min NY) con filtro ATR comprimido. | Transición de baja a alta volatilidad (05–08h y 08–11h Lima). | Fakes/barridas de liquidez sin seguimiento (stop hunts). | Reglas 100% objetivas, 1–2 trades/día por símbolo, cero discrecionalidad. | Frecuencia baja (`n` pequeño exige horizonte de validación más largo). |

### Estrategia Recomendada por Régimen (Selector Determinista)

En lugar de aplicar una sola lógica a todas las horas y regímenes, clasificar el estado de cada símbolo en H1 antes de habilitar señales:
1. **Régimen Tendencial (`ADX_H1 >= 22` y pendiente `EMA20_H1` consistente):** Habilitar **solo** `Zone BOS Retest` o `Trend Pullback` **exclusivamente a favor de H1 EMA20**.
2. **Régimen Compresión -> Expansión (`ATR_M15 / ATR_M15_SMA50 < 0.75` en apertura de sesión 05–11h Lima):** Habilitar **Session / Volatility Breakout**.
3. **Régimen Lateral / Chop (`ADX_H1 < 18` o fuera de ventana 05–11h Lima):** **NO OPERAR** (Cash is a position). La evidencia de `DATA_SNAPSHOT.txt` confirma que Madrugada (`-$14.28`, PF `0.46`), Tarde 12–14h (`-$59.63`, WR `0%–40%`) y Noche (`-$21.99`, MaxDD `$134.51`) destruyen valor neto.

---

## 5. Recomendaciones Priorizadas (Sin Modificar Código Aún)

1. **P0 — Generalizar filtro `H1 EMA20` + pendiente a todos los símbolos** (eliminar el `if "EURUSD"` de `zone_bos_retest.py:L287`).
2. **P0 — Migrar `position_evaluator.py` a gestión 100% basada en múltiplos R y ATR M5** (eliminar BE por ATR M1, `target_pct = 0.0025` fijo y ratchets en USD).
3. **P1 — Restringir ventanas operativas a sesiones con edge verificado** (priorizar 05:00–11:59 Lima, bloqueando 00:00–03:59, 12:00–14:59 y 19:00–23:59 salvo validación OOS específica por símbolo).
4. **P1 — Reducir universo activo** eliminando `US500m` (PF `0.42`, redundante con `USTECm`) y `US30m` (PF `0.76`) hasta demostrar edge en backtest OOS; concentrar pruebas en `USTECm`, `XAUUSDm`, `EURUSDm` y `EURJPYm`.
