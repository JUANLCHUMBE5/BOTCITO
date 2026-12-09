# 27. Arquitectura de Análisis Multitemporal (MTF) — M1 a H4

> **Alcance:** Diseño cuantitativo de la jerarquía multitemporal (`M1, M3, M5, M15, M30, H1, H2, H4`) para BOTXRP sobre los 6 mercados activos (`USTECm, US500m, US30m, XAUUSDm, EURUSDm, EURJPYm`), comparación contra arquitecturas simples y protocolo de validación Out-of-Sample (OOS).
> **Evidencia base:** [`DATA_SNAPSHOT.txt`](DATA_SNAPSHOT.txt), [`BIG_MOVES_SNAPSHOT.txt`](BIG_MOVES_SNAPSHOT.txt), [`zone_bos_retest.py`](../../backend/signals/zone_bos_retest.py), [`timeframes.py`](../../backend/signals/timeframes.py) y [`confluence.py`](../../backend/signals/confluence.py).

---

## 1. Diagnóstico del Estado Actual en BOTXRP

La inspección del código actual revela tres brechas estructurales en el manejo de temporalidades:

1. **Jerarquía incompleta y asimétrica:**
   - [`timeframes.py`](../../backend/signals/timeframes.py) y [`confluence.py`](../../backend/signals/confluence.py) contemplan `M5`, `M15`, `H1`, `H4` y velas diarias (`PDH/PDL`), además de un agregador auxiliar de `25m` (`aggregate_closed_25m`). No existen pipelines nativos para `H2`, `M30` ni `M3`.
   - [`zone_bos_retest.py`](../../backend/signals/zone_bos_retest.py) únicamente consume `H1`, `M15` y `M5`.
2. **Filtro direccional HTF desactivado en 5 de 6 mercados:**
   - En [`zone_bos_retest.py#L287`](../../backend/signals/zone_bos_retest.py#L287), el sesgo direccional `_h1_ema20_bias(h1)` **solo se aplica a `EURUSDm`** (`allowed_direction = _h1_ema20_bias(h1) if "EURUSD" in sym_upper else None`).
   - **Impacto verificado (02–03 Dic, ZBR, n=68):**
     - `EURUSDm` (único con sesgo H1): `SHORT n=6, WR=66.7%, Net=$+25.08, PF=1.77` y `0` operaciones contratendencia (`LONG n=0`).
     - `USTECm` (sin sesgo H1): `LONG n=11, WR=90.9%, Net=$+81.62, PF=38.96` vs `SHORT n=4, WR=25.0%, Net=$-50.70, PF=0.13`.
     - `XAUUSDm` (sin sesgo H1): `LONG n=8, WR=87.5%, Net=$+72.02, PF=4.17` vs `SHORT n=1, WR=0.0%, Net=$-21.71, PF=0.00`.
     - `US500m` (sin sesgo H1): `SHORT n=3, WR=33.3%, Net=$-28.30, PF=0.02`.
   - En la serie ampliada (26 Nov – 03 Dic, n=328), los `SHORT` contratendencia en `USTECm` perdieron `$-75.75` (`PF=0.20`), en `US500m` `$-21.61` (`PF=0.46`) y en `XAUUSDm` `$-8.93` (`PF=0.82`).
3. **Desconexión entre temporalidad de entrada y gestión de salida:**
   - `zone_bos_retest.py` calcula SL/TP con objetivo `1:3` en `M15/M5`, pero `config/settings.json` aplica `trail_act=0.015` y `be` tan ajustados como `0.0007` (`EURJPYm`) o `0.001` (`US30m`), recortando ganancias antes de que madure el movimiento H1/M15. Resultado: `AvgW < |AvgL|` en 5 de los 6 mercados en ZBR (`avgR = +0.023R/trade` global vs `+0.214R/trade` post-filtro).

---

## 2. Arquitectura Multitemporal Propuesta (Jerarquía de 8 Temporalidades)

Cada temporalidad tiene un **rol exclusivo y no redundante** (principio de ortogonalidad para evitar colinealidad y sobreajuste). Ninguna capa inferior puede anular un veto de régimen de una capa superior, y ninguna capa superior puede forzar una entrada sin precisión de ejecución abajo.

| Capa | Temporalidad | Rol Operativo | Señales / Variables Extraídas | Frecuencia de Actualización |
| :--- | :--- | :--- | :--- | :--- |
| **1. Macro-Contexto** | **H4** | Mapa estructural mayor y liquidez institucional | Estructura primaria (HH/HL vs LH/LL), zonas de oferta/demanda mayor, extremos semanales/PDH-PDL, distancia a resistencia/soporte mayor (`room_to_run >= 2.5R`). | Cierre de vela H4 (4h) |
| **2. Puente Macro** | **H2** | Validación de transición y agotamiento intermedio | Confirma si un retroceso en H1 sigue siendo corrección de H4 o ya rompió estructura intermedia (CHoCH H2). Evita entrar tarde al final de una pierna H4. | Cierre de vela H2 (2h) |
| **3. Dirección & Régimen** | **H1** | **Autoridad direccional y clasificador de régimen** | Sesgo direccional (`EMA20/EMA50` + estructura), régimen (`ADX(14)`, `ATR_ratio = ATR14/ATR50`, `BB_width_pct`), permiso de dirección (`LONG_ONLY`, `SHORT_ONLY`, `BOTH`, `FLAT`). | Cierre de vela H1 (1h) |
| **4. Zona de Oportunidad** | **M30** | Selección de ventana de impulso y compresión | Identificación de rangos de sesión (Asia/Londres), compresión ATR/BB pre-ruptura, Order Blocks y FVGs de continuación para tendencias de 1h–6h+. | Cierre de vela M30 (30m) |
| **5. Setup Estructural** | **M15** | Formación del patrón (BOS, Retest, Breakout, Sweep) | Detección de BOS/MSS, pullbacks a zona flip, rupturas de rango de sesión y barridos de liquidez (SFP). Define el **SL estructural primario** en motores Intraday/Trend. | Cierre de vela M15 (15m) |
| **6. Confirmación Táctica** | **M5** | Gatillo de confirmación y filtro anti-acumulación | Confirmación de cierre con cuerpo válido (`body/range >= 0.40`, `body/ATR >= 0.35`), filtro `is_m5_accumulating` (solo veta entradas tendenciales, no compresiones de breakout). | Cierre de vela M5 (5m) |
| **7. Micro-Estructura** | **M3** | Refinamiento de retest y absorción intermedia | Solo activo para **Scalping** y refinamiento de **Breakout Retest** en mercados rápidos (`USTECm`, `XAUUSDm`). Filtra velas de mecha extrema que en M1 son ruido y en M5 llegan tarde. | Cierre de vela M3 (3m) |
| **8. Precisión de Ejecución** | **M1** | Timing fino, spread/microestructura y reducción de SL | Entrada límite/mercado tras micro-rechazo o micro-CHoCH M1 dentro de zona M15/M5 validada. Control estricto de `spread / SL_distance <= 0.12`. **Prohibido generar sesgo direccional en M1.** | Cierre de vela M1 (1m) |

### Reglas de Cascada (Anti Look-Ahead y Consistencia)
- **Solo velas cerradas:** Al igual que `build_closed_timeframe_context` en [`timeframes.py#L32`](../../backend/signals/timeframes.py#L32), toda consulta a `H4/H2/H1/M30/M15/M5/M3/M1` debe usar exclusivamente la última vela cerrada (`iloc[-1]` sobre serie sin barra en formación) para garantizar paridad 1:1 entre backtest y producción.
- **Presupuesto de latencia:** MT5 entrega `H4, H1, M30, M15, M5, M1` nativamente; `H2` y `M3` se resamplean determinísticamente desde `H1` (2 barras) y `M1` (3 barras) alineadas a época UTC (`origin="epoch"`), evitando peticiones redundantes al broker.

---

## 3. Comparación Cuantitativa: 8 Temporalidades vs Alternativas Simples

Agregar temporalidades **no mejora automáticamente el edge**; incrementa los grados de libertad, el riesgo de sobreajuste y la tasa de falsos rechazos (oportunidades perdidas). A continuación se evalúan 3 arquitecturas candidatas:

| Criterio | Arquitectura A: Simple (2 TF: `H1 + M5`) | Arquitectura B: Balanceada (4 TF: `H4 + H1 + M15 + M5`) | Arquitectura C: Completa (8 TF: `H4, H2, H1, M30, M15, M5, M3, M1`) |
| :--- | :--- | :--- | :--- |
| **Parámetros libres aprox.** | 6–10 | 14–20 | 28–42 |
| **Riesgo de sobreajuste (Overfitting)** | Bajo | Moderado | **Alto** si todas las capas son filtros obligatorios |
| **Frecuencia de señales (Top 6)** | Alta (60–100/sem) | Media (25–45/sem) | Baja (10–20/sem) si es conjuntiva (`AND` estricto) |
| **Capacidad de capturar tendencias 1h–6h+** | Limitada (sale pronto o entra sin contexto H4) | **Óptima** (`H4` contexto, `H1` régimen, `M15` setup, `M5` gatillo) | Marginalmente superior solo en precisión de SL (`M1/M3`) |
| **Complejidad de backtesting / datos** | Mínima | Baja (todas nativas en MT5) | Alta (requiere sincronización de 8 series sin look-ahead + histórico M1 largo) |
| **Costo computacional / latencia** | < 15 ms | ~30 ms | ~80–120 ms (resampleo M3/H2 + indicadores) |

### Veredicto Cuantitativo (Principio de Parsimonia)
1. **Línea base obligatoria (Champion candidato): Arquitectura B (`H4 + H1 + M15 + M5`)**. Ya existe soporte casi completo en [`timeframes.py`](../../backend/signals/timeframes.py) (`4h, 1h, 15m, 5m`), resuelve el 85%+ del problema actual (falta de sesgo H1/H4) y mantiene baja dimensionalidad.
2. **Uso selectivo de las 4 temporalidades adicionales (`H2, M30, M3, M1`):** **NO deben usarse como filtros `AND` obligatorios globales**, sino como **módulos especializados por motor**:
   - `M30`: exclusivo para **Momentum Breakout** (rango de sesión / compresión) y **Trend Following** (estructura intermedia).
   - `H2`: exclusivo para **Trend Reversal** (confirmar agotamiento intermedio sin esperar cierre H4).
   - `M3 / M1`: exclusivos para **Scalping** y **refinamiento de entrada (limit/micro-timing)** una vez que `H1 + M15 + M5` ya aprobaron el setup.

---

## 4. Adecuación de Temporalidades por Mercado (Top 6)

| Mercado | Perfil Observado (Nov 26 – Dic 03) | TF Contexto / Régimen | TF Setup / Gatillo | Nota de Microestructura |
| :--- | :--- | :--- | :--- | :--- |
| **USTECm** | `PF=1.41`, LONG `PF=3.60`, SHORT `PF=0.20` | `H4 + H1` | `M15 + M5` (`M1` timing) | Tendencias limpias en NY y Noche; M1 útil solo para reducir SL, nunca para sesgo. |
| **XAUUSDm** | `PF=1.20` (ZBR `PF=2.13`), Mañana `$+99.94`, Noche `$-52.66` | `H4 + H1` | `M30/M15 + M5` | Mechas agresivas en M1/M3 generan stops prematuros; preferir cierre `M5/M15`. |
| **EURUSDm** | `PF=2.11`, WR `80.5%`, único con sesgo H1 activo | `H4 + H1` | `M15 + M5` | Responde excelentemente a `H1` direccional; `M1` innecesario salvo spread check. |
| **EURJPYm** | `PF=1.20` (ZBR `PF=1.98`), Mañana `$+41.05` | `H4 + H1` | `M30/M15 + M5` | Impulsos de 1h–4h en Londres/NY; `M30` filtra ruido de cruces JPY. |
| **US500m** | `PF=0.91` (ZBR `PF=0.42`, `AvgL=$-20.79`) | `H4 + H1` | `M15 + M5` | Alta tasa de falsos quiebres en M5; requiere confirmación obligatoria en `M15` + `H1`. |
| **US30m** | `PF=0.80` (ZBR `PF=0.76`, `AvgW=$+3.14` vs `AvgL=$-11.09`) | `H4 + H1` | `M15 + M5` | Rango intradía sucio en apertura; exige `H1` alineado y prohibición de `M1` autónomo. |

---

## 5. Protocolo de Backtesting y Validación OOS para MTF

Antes de promover cualquier capa adicional sobre `H4 + H1 + M15 + M5`, debe superar una prueba **ablation (ablación) incremental**:

1. **Datos y Costos Realistas:**
   - Mínimo **6–12 meses** de histórico `M1` reconstruido a `M3/M5/M15/M30/H1/H2/H4` por símbolo (Exness Standard), modelando spread variable por sesión (Asia vs Londres/NY) + slippage conservador (`0.25–0.50` ticks en índices/oro).
2. **Walk-Forward Purgado (Purged & Embargoed WFO):**
   - Ventanas deslizantes: **60 días In-Sample (IS) / 20 días Out-of-Sample (OOS)** con embargo de 24h entre IS y OOS para evitar fuga por posiciones abiertas.
   - Mínimo **6 folds OOS** por símbolo y **n >= 100 trades OOS** totales por configuración.
3. **Criterios Cuantitativos de Aceptación (Gate OOS):**
   - La arquitectura candidata (`4 TF` o `8 TF`) solo vence a la simple (`2 TF`) si en OOS cumple simultáneamente:
     - `Delta Expectancy >= +0.05R/trade` (con `Expectancy OOS >= +0.15R`).
     - `Profit Factor OOS >= 1.35` (y `>= 1.15` en al menos 4 de los 6 mercados).
     - `Max Drawdown OOS` reducido en `>= 15%` o `Calmar Ratio` superior en `>= 20%`.
     - **Test de significancia:** Bootstrap de bloques (2,000 iteraciones) con `P(Expectancy_OOS > 0) >= 95%` y `Deflated Sharpe Ratio (DSR) > 0.5`.
   - Si una temporalidad adicional (`H2, M30, M3, M1`) no aporta `+0.03R` neto OOS o reduce la muestra en `> 40%` sin mejorar `Calmar`, **se descarta por parsimonia**.
