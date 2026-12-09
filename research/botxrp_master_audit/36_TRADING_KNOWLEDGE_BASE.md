# 36. Base de Conocimiento Cuantitativo (`36_TRADING_KNOWLEDGE_BASE.md`)

> **Alcance:** Síntesis estructurada de literatura cuantitativa autorizada, traducción a hipótesis cuantificables y falsables para BOTXRP, y mapa de aplicabilidad sobre los 6 mercados activos (`USTECm`, `XAUUSDm`, `EURUSDm`, `EURJPYm`, `US500m`, `US30m`).
> **Reutilización de auditorías previas:** [`11_AUDITORIA_RAG.md`](11_AUDITORIA_RAG.md), [`RAG_ABLATION_SNAPSHOT.txt`](RAG_ABLATION_SNAPSHOT.txt) y [`27_ANALISIS_MULTITEMPORAL.md`](27_ANALISIS_MULTITEMPORAL.md)–[`30_TREND_REVERSAL_ENGINE.md`](30_TREND_REVERSAL_ENGINE.md).
> **Declaración de acceso:** Las referencias bibliográficas se documentan mediante **resúmenes metodológicos públicos, fórmulas estándar y principios ampliamente publicados**; **NO se leyeron libros completos ni PDFs locales**. Toda hipótesis derivada requiere validación Out-of-Sample (OOS) sobre datos de BOTXRP antes de pasar a producción.

---

## 1. Hallazgos Verificados (Base Empírica Previa de BOTXRP)

Sin repetir las auditorías `11` y `27`–`30`, los hechos verificados que restringen cualquier incorporación teórica son:
1. **Asimetría de payoff actual en `zone_bos_retest` (`n=68`, 02–03 Dic):** `avgR = +0.023R/trade` pese a `WR = 55.9%` (`+1.56R` neto), porque `AvgW < |AvgL|` en 5 de 6 mercados (`US30m` `0.28:1`, `US500m` `0.35:1`, `USTECm` `0.55:1`, `XAUUSDm` `0.61:1`, `EURUSDm` `0.88:1`; solo `EURJPYm` `1.19:1`), agravado por `trail_act=0.015` y `be` ultra-ajustados (`0.0007`–`0.0024`) en `config/settings.json`.
2. **Costo de operar contratendencia sin filtro HTF (`27`, `30`):** Solo 8 operaciones contratendencia en `USTECm`, `US500m` y `XAUUSDm` destruyeron `$-100.71` (`PF 0.00–0.13`), borrando >100% de la ganancia consolidada del Top 6 (`$+89.76`). `EURUSDm` fue el único protegido por `_h1_ema20_bias(h1)` (`PF=1.77` en `02–03 Dic`, `PF=2.11` en `26 Nov–03 Dic`).
3. **Concentración horaria (`29`):** Ventanas `05:00–06:59` (`PF 3.57–4.03`, `$+105.50`) y `08:00–08:59` Lima (`PF 1.58`, `$+34.87`) concentran el edge; `12:00–14:59` (`PF 0.00–0.32`, `$-59.63`) y `20:00–23:59` (`PF 0.47–0.93`, `$-39.35`) destruyen capital.
4. **Ceguera de RAG Experience actual (`11`, `RAG_ABLATION_SNAPSHOT.txt`):** `RAG_v2_actual_69D` tuvo `Actionable = 0/68`. La ablación causal muestra que `RAG_v3_24D` mejora a `Actionable = 14/68` y `Kept = 63` (`WR = 57.1%`, `+1.72R` vs `+1.56R` base).

---

## 2. Catálogo de Literatura Cuantitativa Autorizada

| ID | Autor | Título (Año) | ISBN / Identificador | Método de Acceso | Núcleo Metodológico Aplicable a BOTXRP |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **LDP18** | Marcos López de Prado | *Advances in Financial Machine Learning* (2018) | ISBN `978-1-119-48208-6` | Metodología pública / resúmenes académicos | Triple Barrier Method, Meta-Labeling, Purged & Embargoed K-Fold CV, Deflated Sharpe Ratio (DSR), estacionariedad (fracdiff). |
| **CHA13** | Ernest P. Chan | *Algorithmic Trading: Winning Strategies and Their Rationale* (2013) | ISBN `978-1-118-46014-6` | Metodología pública / resúmenes | Pruebas formales de régimen (Hurst, Variance Ratio, ADF) para separar momentum/trend vs mean-reversion; backtesting libre de sesgo de supervivencia y look-ahead. |
| **KAU13** | Perry J. Kaufman | *Trading Systems and Methods* (5th/6th ed., 2013/2020) | ISBN `978-1-118-04356-1` / `978-1-119-60535-5` | Metodología pública / fórmulas estándar | Efficiency Ratio (ER) de Kaufman, KAMA adaptativa, filtros de ruido/volatilidad, comparación objetiva de stops (ATR, Chandelier, tiempo). |
| **CLE13** | Andreas F. Clenow | *Following the Trend: Diversified Managed Futures Trading* (2013) | ISBN `978-1-118-41085-1` | Metodología pública / resúmenes | Reglas parsimoniosas de seguimiento de tendencia, dimensionamiento inverso a la volatilidad (ATR parity), aceptación de WR 35–45% con colas derechas largas (`AvgW >> |AvgL|`). |
| **CAR15** | Robert Carver | *Systematic Trading* (2015) | ISBN `978-0-857-19445-9` | Metodología pública / blog y fórmulas públicas | Volatility Targeting, Forecast Scaling & Combination, Instrument Diversification Multiplier (IDM), control de correlación y aversión al sobreajuste (*handcrafting*). |
| **MUR99** | John J. Murphy | *Technical Analysis of the Financial Markets* (1999) | ISBN `978-0-735-20066-1` | Metodología pública / principios estándar | Jerarquía multitemporal (HTF domina LTF), confirmación de rupturas con volumen/expansión, divergencias de momentum y soportes/resistencias mayores. |

---

## 3. Hipótesis Cuantificables por Dominio

Todas las hipótesis se expresan en formato **Condición -> Métrica OOS objetivo -> Criterio de refutación**:

### 3.1 Tendencias Prolongadas (`1h–6h+`) y Momentum
- **H1 (Filtro de eficiencia y régimen — `KAU13`, `CHA13`, `MUR99`):** Operar continuaciones (`TrendFollowingEngine`) solo cuando `H1` está alineado (`Close_H1 > EMA20_H1 > EMA50_H1` o simétrico), `ADX(14)_H1 >= 22` y `Kaufman_ER(10)_H1 >= 0.30` incrementa `AvgW / |AvgL|` de `< 0.9` actual a `>= 1.80` y captura mediana de duración en ganadores `>= 60 min`. *Refutación:* si `Expectancy OOS < +0.15R` o `WR < 35%`.
- **H2 (Meta-Labeling de señal — `LDP18`):** Usar la señal estructural (`BOS/Pullback`) únicamente para la **dirección** y entrenar un clasificador secundario ligero (o score de régimen/sesión) para decidir **si tomarla y con qué tamaño** (`0.5x` vs `1.0x`) mejora el `Profit Factor OOS` en `>= +0.15` frente a tomar todas las señales.

### 3.2 Breakouts y Reversiones
- **H3 (Contracción previa a expansión — `KAU13`, `CLE13`, `MUR99`):** Los breakouts en `M15/M5` precedidos por compresión (`ATR(7)_M15 / ATR(50)_M15 <= 0.72` por `>= 6` velas) en ventanas de liquidez (`05:00–08:59` Lima) superan en `Expectancy OOS` (`>= +0.18R`) a rupturas sin compresión previa.
- **H4 (Reversión solo bajo régimen estacionario y agotamiento — `CHA13`, `MUR99`):** Las reversiones (`TrendReversalEngine`) solo tienen `Expectancy OOS > 0` cuando `ADX_H1 < 25` (o decreciente), hay barrido de liquidez `PDH/PDL/H4` y `CHoCH` confirmado en `M5/M15`; con `ADX_H1 >= 28` creciente, la reversión tiene esperanza matemática negativa (`PF < 0.8`).

### 3.3 Salidas, Riesgo y Correlación
- **H5 (Triple Barrera y eliminación de BE prematuro — `LDP18`, `CLE13`):** Reemplazar el `BE` ultra-ajustado (`0.0007`–`0.0024`) por `BE >= +1.2R` + `Chandelier Exit (2.5 * ATR_M15)` + `Time-Stop` (`90 min` si `< +0.4R`) eleva el porcentaje de ganadores `>= 2.5R` a `>= 25%`.
- **H6 (Volatility Targeting y Control de Correlación — `CAR15`, `CLE13`):** Limitar exposición simultánea en clústeres correlacionados (`USTECm + US500m + US30m` como un único bucket `US_EQUITY` con tope `<= 1.5R` abierto) y normalizar riesgo por `ATR` reduce `MaxDD OOS` en `>= 20%` respecto a riesgo fijo por símbolo sin reducir el Sharpe del portafolio.

### 3.4 Regímenes y Cuentas Pequeñas (`$50–$200`, lote mínimo `0.01`)
- **H7 (Detección de régimen previa al motor — `CHA13`, `CAR15`):** Clasificar cada hora cerrada `H1` en `{TREND, COMPRESSION, CHOP}` y rutear motores según régimen reduce el volumen de trades en `CHOP` en `>= 50%` y mejora `Expectancy OOS` global.
- **H8 (Restricción discreta de lote `0.01` — `CAR15`):** En cuentas `$50–$200` donde `0.01` no admite cierres parciales (`TP1 30% + Runner 70%`), usar **trailing puro sin parciales** evita el cierre completo prematuro y preserva el payoff `>= 2.0R`, mientras que activos con riesgo mínimo `> 5%` del capital en `0.01` (`XAUUSDm` `$11.45/trade`) deben excluirse hasta capital `>= $500` o cuenta Cent.

---

## 4. Diseño Propuesto: Aplicabilidad por los 6 Mercados de BOTXRP

| Mercado | Régimen Dominante Observado | Motores Aplicables (Prioridad) | Literatura / Principio Rector | Restricción Operativa Clave |
| :--- | :--- | :--- | :--- | :--- |
| **USTECm** | Tendencia limpia NY/Noche (`LONG PF=3.60`) | 1. `TrendFollowing` (P1)<br>2. `MomentumBreakout` (P1)<br>3. `Reversal` (Solo LONG tras PDL) | `CLE13` (runners largos), `CAR15` (IDM), `MUR99` (HTF) | Veto estricto `SHORT` contra `H1` alcista (`PF=0.20` histórico). |
| **XAUUSDm** | Expansión Londres/NY (`Mañana $+99.94`), mechas agresivas | 1. `MomentumBreakout` (P1)<br>2. `TrendFollowing` (P1)<br>3. `Reversal` (P2 en PDH/PDL) | `KAU13` (stops ATR amplios), `MUR99` (sweeps), `CAR15` (sizing) | **Prohibido Noche/Madrugada** (`$-70.31`). En `$50–$200`, bloqueado por riesgo mínimo `$11.45` en `0.01`. |
| **EURUSDm** | Tendencia ordenada / reversión a media (`PF=2.11`) | 1. `TrendFollowing` (P2)<br>2. `Reversal` (P2)<br>3. `Breakout` (Break-and-Retest) | `CHA13` (Hurst/mean-reversion), `MUR99` (H1 bias) | Mantener `_h1_ema20_bias` obligatorio; trailing `2.0 * ATR_M15`. |
| **EURJPYm** | Impulsos Londres/NY (`ZBR PF=1.98`, `AvgW > |AvgL|`) | 1. `TrendFollowing` (P1)<br>2. `MomentumBreakout` (P2)<br>3. `Reversal` (Solo `ADX<25`) | `CLE13` (momentum FX), `KAU13` (filtro M30) | Solo `Mañana` (`05:00–11:59` Lima); veto en Tarde/Noche. |
| **US500m** | Alta correlación con `USTECm`, peor SNR (`PF=0.91`, ZBR `0.42`) | 1. `TrendFollowing` (Condicional)<br>2. `Breakout` (Baja)<br>3. `Reversal` (Apagado) | `CAR15` (evitar duplicar riesgo correlacionado) | **Subordinado a `USTECm`**: no abrir en paralelo en la misma dirección; requiere `M15 + H1`. |
| **US30m** | Rango sucio apertura NY (`PF=0.80`, `AvgW/AvgL=0.28`) | 1. `TrendFollowing` (Solo `ADX>=28`)<br>2. `Reversal` (Solo post `09:30` con CHoCH) | `CHA13` (evitar ruido), `LDP18` (meta-labeling veto) | **Deshabilitado** para breakout directo; evitar hasta validar OOS. |

---

## 5. Implementación Experimental (Solo Protocolo de Investigación)

> **Nota:** No se modifica código productivo. El protocolo siguiente define cómo evaluar las hipótesis `H1`–`H8` en `research/` mediante `Champion-Challenger`:
1. **Validación temporal purgada (`LDP18`):** Walk-Forward de `60 días IS / 20 días OOS` con **embargo de 24h** y mínimo `6 folds` sobre velas `M1` reconstruidas (`6–12 meses` Exness Standard).
2. **Evaluación estadística:** Calcular `Expectancy (R)`, `Profit Factor`, `MaxDD (R)`, `Calmar`, `Bootstrap P(Exp > 0)` (2,000 iteraciones) y **Deflated Sharpe Ratio (`DSR > 0.5`)** penalizando el número de variantes probadas (`N_trials`).
3. **Ablación incremental:** Ninguna regla de literatura entra por dogma; cada regla (`Kaufman ER`, `Chandelier`, `Time-Stop`, `IDM`) se prueba como ablación +/- respecto al baseline `H4+H1+M15+M5`.

---

## 6. Resultados Reproducibles (Anclados a Evidencia Previa)

| Experimento / Evidencia Previa | Muestra | Métrica Verificada | Fuente |
| :--- | :---: | :--- | :--- |
| Baseline `zone_bos_retest` (02–03 Dic) | `n=68` | `WR=55.9%`, `Net=$+33.28`, `avgR=+0.023R` (`AvgW < |AvgL|` en 5/6) | [`11_AUDITORIA_RAG.md`](11_AUDITORIA_RAG.md), [`28_TREND_FOLLOWING_ENGINE.md`](28_TREND_FOLLOWING_ENGINE.md) |
| Impacto sesgo H1 en `EURUSDm` vs sin sesgo | `n=68` / `n=328` | `EURUSDm PF=1.77–2.11` (`0` contratendencia) vs `USTECm SHORT PF=0.13–0.20` | [`27_ANALISIS_MULTITEMPORAL.md`](27_ANALISIS_MULTITEMPORAL.md), [`30_TREND_REVERSAL_ENGINE.md`](30_TREND_REVERSAL_ENGINE.md) |
| Ablación `RAG_v3_24D` vs `RAG_v2_actual_69D` | `n=68` | Actionable `0/68 -> 14/68`; Kept `+1.56R -> +1.72R` (`WR 57.1%`) | [`RAG_ABLATION_SNAPSHOT.txt`](RAG_ABLATION_SNAPSHOT.txt) |

---

## 7. Limitaciones y Trabajo Pendiente

- **Limitaciones:**
  1. Las fuentes bibliográficas se basan en metodología pública y resúmenes, no en lectura de PDFs completos; los parámetros numéricos exactos (ej. `ADX=22`, `ER=0.30`, `Chandelier=2.5*ATR`) son **priors iniciales**, no constantes universales.
  2. La muestra auditada de `zone_bos_retest` (`n=68`, 2 días) y la serie `26 Nov–03 Dic` (`n=328`) son insuficientes para significancia estadística por símbolo individual.
  3. Hueco de telemetría de duración (`n=0` en buckets de duración en `BIG_MOVES_SNAPSHOT.txt`) impide aún medir empíricamente la tasa actual de captura de tendencias `1h–6h+`.
- **Trabajo pendiente:**
  1. Reconstruir histórico `M1` de `6–12 meses` para los 6 símbolos con spreads variables de Exness.
  2. Ejecutar WFO purgado de `H1`–`H8` en `research/` y registrar resultados en `Champion-Challenger`.
  3. Ingerir esta base de conocimiento (versionada y con citas obligatorias) en el índice separado `RAG Knowledge` especificado en [`37_RAG_KNOWLEDGE_ARCHITECTURE.md`](37_RAG_KNOWLEDGE_ARCHITECTURE.md).
