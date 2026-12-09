# 78 — Reconstrucción de Decisiones de Entrada y Visualización Multi-Temporalidad

**Fecha:** 2026-12-04  
**Carpeta de gráficos generados:** `research/botxrp_master_audit/charts/winning_20261204/`

---

## 1. Arquitectura de Decisión en Pre-P0 (`task-2917`)

Las 8 entradas ganadoras comparten una misma cadena de decisión (`strategy_mode="zone_bos_retest"`, `experiment.enabled=false`):

1. **Detección estructural (`zone_bos_retest_m5_short` / `m15_short`):**
   - 7 de 8 entradas fueron en **`M5`** (`score = 84.0`) y 1 en **`M15`** (`792639936 USTECm`, `score = 88.0`).
   - Todas siguieron el patrón textual registrado en `context_json.reasons`: `Zona <nivel> -> BOS bajista M5/M15 (< nivel) -> retroceso + confirmación 1:3`.
2. **Gate de ML (`signal_fusion.ml_probability`):**
   - En **Forex (`EURUSDm`, `EURJPYm`)**, el filtro ML sí evaluó probabilidad contra `ml_threshold = 0.35`:
     - `791909859 EURUSDm`: `0.4324 >= 0.35` (`aprobado`).
     - `791943842 EURJPYm`: `0.5745 >= 0.35` (`aprobado`).
     - `792643191 EURJPYm`: `0.4616 >= 0.35` (`aprobado`).
   - En **Índices (`US30m`, `USTECm`, `US500m`)**, `ml_probability = null` (`ml_approved = true` por defecto).
3. **Memoria RAG (`audit_events`):**
   - En las 8 entradas, `historical_return = 0.0` y `historical_positive_ratio = 0.5` (neutral), confirmando que **RAG no impulsó ni vetó** ninguna de estas 8 entradas.
4. **Dimensionamiento de riesgo pre-P0:**
   - Todas usaron `risk_budget = $25.00` (aprox. `12%` del balance `$205`), produciendo `risk_usd` entre **`$22.50` y `$24.95`** y lotes sin tope (`0.10` a `0.85` lotes).
   - La regla de *scale-in* permitió abrir segundas posiciones en `US30m` (`792273459`), `USTECm` (`792639936`) y `EURJPYm` (`792643191`) **apenas segundos o minutos después de armar Break-Even** en la primera pierna.

---

## 2. Matriz Comparativa de Señal y Contexto de Entrada

| Ticket | Símbolo | Setup | Score | ML Prob | Macro | RSI | ATR% | Vol Ratio | Spread% | Slippage% | Gráfico MTF |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `791909859` | `EURUSDm` | `m5_short` | `84` | `0.432` | `1` | `40.91` | `0.0044%` | `0.532` | `0.0055%` | `0.0018%` | [791909859_EURUSDm_mtf.png](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/charts/winning_20261204/791909859_EURUSDm_mtf.png) |
| `791935543` | `US30m` | `m5_short` | `84` | `null` | `0` | `43.90` | `0.0185%` | `0.744` | `0.0025%` | `0.0135%` | [791935543_US30m_mtf.png](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/charts/winning_20261204/791935543_US30m_mtf.png) |
| `791943842` | `EURJPYm` | `m5_short` | `84` | `0.575` | `1` | `28.06` | `0.0130%` | `1.062` | `0.0092%` | `0.0052%` | [791943842_EURJPYm_mtf.png](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/charts/winning_20261204/791943842_EURJPYm_mtf.png) |
| `792273459` | `US30m` | `m5_short` | `84` | `null` | `0` | `21.82` | `0.0347%` | `2.080` | `0.0025%` | `0.0137%` | [792273459_US30m_mtf.png](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/charts/winning_20261204/792273459_US30m_mtf.png) |
| `792352301` | `USTECm` | `m5_short` | `84` | `null` | `0` | `55.38` | `0.1065%` | `0.620` | `0.0033%` | `0.0322%` | [792352301_USTECm_mtf.png](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/charts/winning_20261204/792352301_USTECm_mtf.png) |
| `792373436` | `US500m` | `m5_short` | `84` | `null` | `0` | `22.93` | `0.0534%` | `0.793` | `0.0055%` | `0.0102%` | [792373436_US500m_mtf.png](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/charts/winning_20261204/792373436_US500m_mtf.png) |
| `792639936` | `USTECm` | `m15_short` | `88` | `null` | `0` | `28.61` | `0.0593%` | `1.232` | `0.0033%` | `0.0093%` | [792639936_USTECm_mtf.png](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/charts/winning_20261204/792639936_USTECm_mtf.png) |
| `792643191` | `EURJPYm` | `m5_short` | `84` | `0.462` | `1` | `25.66` | `0.0111%` | `1.344` | `0.0092%` | `0.0086%` | [792643191_EURJPYm_mtf.png](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/charts/winning_20261204/792643191_EURJPYm_mtf.png) |

---

## 3. Lectura Visual Pre-Entrada vs Post-Entrada

- **Pre-entrada (sombreado azul en los 4 TFs `H4, H1, M15, M5`):** Se observa en `USTECm`, `US500m` y `US30m` el agotamiento del rebote tras la apertura overnight (`23:00–02:30 UTC`) bajo EMA20/EMA50 en `M15`/`H1`, y en `EURJPYm` el rechazo limpio de `174.000` (número redondo) tras un `MAE` inicial de `0.829R` (`174.170`) que no llegó al SL (`174.226`).
- **Post-entrada (sombreado verde):** La caída sincronizada entre `02:45` y `06:00 UTC` permitió que 5 de las 8 posiciones activaran **Break-Even + Parcial 50%** (`US30m x2`, `USTECm x2`, `US500m`), mientras `EURJPYm (791943842)` activaba BE a las `05:35:19 UTC` habilitando de inmediato la segunda entrada `792643191` a las `05:35:27 UTC`.
- **Salida `06:01:15 UTC`:** Todas cerraron manualmente (`DEAL_REASON=0`) antes de tocar sus respectivos TP (`1:3` R:R), capturando entre `41.0%` (`EURUSDm`) y `88.1%` (`EURJPYm 791943842`) del MFE alcanzado hasta ese instante.
