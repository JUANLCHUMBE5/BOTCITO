# 03_CAUSAS_DE_PERDIDAS.md — Autopsia Forense de Causas de Pérdidas

## 1. Especialista responsable
- **Skill principal:** `trade-forensics` (nativa en Notion)
- **Soporte:** `market-regime-analysis` (contexto direccional H1 y régimen intradía)

## 2. Objetivo
Identificar, cuantificar y clasificar con evidencia verificable (código + PostgreSQL) las causas raíz exactas de las pérdidas en la operación reciente de BOTXRP (`2026-11-26` a `2026-12-03`, con foco en el régimen `zone_bos_retest` del `2026-12-02` al `2026-12-03`), diferenciando estrictamente **hechos demostrados** de **hipótesis**.

## 3. Fuentes
- [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt) y [DATA_SNAPSHOT.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.json).
- Consultas SQL solo-lectura sobre PostgreSQL (`trades`, `mode='demo'`, `2026-12-02` – `2026-12-03`).
- Inspección directa de código y configuración:
  - [zone_bos_retest.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L251-L302)
  - [position_evaluator.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/position_evaluator.py#L432-L502)
  - [execution.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py#L783-L798)
  - [risk.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/risk/risk.py#L11-L29)
  - [reconciliation.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/reconciliation.py#L71-L97)
  - [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L235-L660)

## 4. Evidencia

### 4.1 Causa #1 (Demostrada): `zone_bos_retest_m5_short` sin filtro H1 EMA20 (`-$79.46` / `-5.32R` en Dec 02–03)
- **Evidencia de código ([zone_bos_retest.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L285-L288)):**
  ```python
  allowed_direction = _h1_ema20_bias(h1) if "EURUSD" in sym_upper else None
  ```
  El sesgo tendencial `H1 EMA20` **solo se aplica a `EURUSDm`**. En los otros 5 mercados (`USTECm`, `US500m`, `US30m`, `XAUUSDm`, `EURJPYm`), `allowed_direction` es `None`, permitiendo disparar cortos en M5 directamente contra tendencias alcistas H1.
- **Evidencia empírica en PostgreSQL (Dec 02–03, Top 6, emparejando apertura -> cierres):**
  - `zone_bos_retest_m5_short`: `n=20`, `wins=10`, **Net = `-$79.46`** (equivalente a `~-5.32R` considerando 1R efectivo promedio ~$15–$25).
  - `zone_bos_retest_m5_long`: `n=15`, `wins=10`, **Net = `-$47.14`**.
  - En contraste, los setups de **M15** fueron masivamente rentables:
    - `zone_bos_retest_m15_long`: `n=25`, `wins=21` (`84.0%` WR), **Net = `+$198.24`**.
    - `zone_bos_retest_m15_short`: `n=6`, `wins=5` (`83.3%` WR), **Net = `+$36.82`**.
- **Impacto por mercado en cortos (Dec 02–03):**
  - `USTECm SHORT`: `n=4`, `WR=25.0%`, **Net = `-$50.70`**, `PF=0.13` (vs `LONG`: `+$81.62`, `PF=38.96`).
  - `US500m SHORT`: `n=3`, `WR=33.3%`, **Net = `-$28.30`**, `PF=0.02`.
  - `XAUUSDm SHORT`: `n=1`, `WR=0.0%`, **Net = `-$21.71`**, `PF=0.00` (vs `LONG`: `+$72.02`, `PF=4.17`).

### 4.2 Causa #2 (Demostrada): Break-Even prematuro en `US30m` y `US500m`
- **Evidencia de configuración ([settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L272-L626)):**
  - `USTECm` y `XAUUSDm` (los mercados más rentables) tienen `breakeven_trigger_pct = 0.05` (5%, efectivamente desactivado), dejando correr ganadores.
  - `US30m` tiene `breakeven_trigger_pct = 0.001` (**0.10%**).
  - `US500m` tiene `breakeven_trigger_pct = 0.0015` (**0.15%**).
- **Evidencia empírica en PostgreSQL (Dec 02–03):**
  - **`US30m`:** 5 de sus 8 cierres positivos fueron micro-BE en `mt5_stop_loss`: `+$0.33` (`id=3322`), `+$0.33` (`id=3326`), `+$0.16` (`id=3335`), `+$0.21` (`id=3336`), `+$0.36` (`id=3353`) -> promedio `+$0.28`/trade, mientras un solo SL completo costó `-$24.65` (`id=3327`). Resultado: `WR=72.7%` pero **Net = `-$8.17`**, `AvgW=$3.14` vs `AvgL=-$11.09`.
  - **`US500m`:** Micro-BE stops en `+$0.55` (`id=3325`) y `+$0.53` (`id=3396`), combinados con 4 full SLs (`-$24.83`, `-$24.73`, `-$25.33`, `-$24.96`). Resultado: `WR=54.5%` pero **Net = `-$59.90`**, `PF=0.42`, `AvgW=$7.34` vs `AvgL=-$20.79`.

### 4.3 Causa #3 (Demostrada): Re-entrada inmediata tras parcial+BE y vulnerabilidad de BE diferido tras parcial (`EURJPYm` / `EURUSDm`)
Se verificaron **dos mecanismos acoplados** en el flujo de parciales (`take_profit_ladder: 0.25%, 50%`):
1. **Bug/fragilidad de BE tras cierre parcial ([execution.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py#L784-L797) y [position_evaluator.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/position_evaluator.py#L449-L455)):**
   - Tras ejecutar el parcial 50%, `execution.py` intenta `modify_position_stops(...)`. Si MT5 rechaza o aplaza la modificación (`updated is False` o excepción por *stops level*), captura el error con `warning("Breakeven pendiente...")` y deja `position.breakeven_armed = False` y el SL original intacto.
   - En el siguiente tick, `position_evaluator.py` exige `sign * (price - breakeven_price) > 0` para armar BE; si el precio ya retrocedió al otro lado del BE, el runner **nunca se protege** y cae hasta el SL inicial.
2. **Re-entrada piramidal en el extremo tras proteger la primera posición (verificado en PostgreSQL el `2026-12-03`):**
   - **`EURJPYm`:** `id=3372` (`08:04:58`) cierra parcial `0.06` (`+$16.96`) y protege el runner en BE (liberando el cupo `max_unprotected_per_bucket = 1`). **26 segundos después** (`08:05:24`, `id=3373`), con `reentry_cooldown_minutes = 0.0`, el bot abre un **nuevo SHORT completo `0.12` @ `173.562`** (`zone_bos_retest_m5_short`) en el piso del movimiento -> revierte y golpea full SL `id=3381` (`10:47:13`) por **`-$23.08`**, borrando la ganancia del parcial.
   - **`EURUSDm`:** `id=3379` (`09:43:35`) cierra parcial `0.07` (`+$19.39`). **12 minutos después** (`09:55:36`, `id=3380`), abre un **nuevo SHORT completo `0.14` @ `1.08136`** (`zone_bos_retest_m5_short`) -> revierte y golpea full SL `id=3383` (`11:05:06`) por **`-$23.94`**.

### 4.4 Causa #4 (Demostrada): Cluster EUR sin bucket de correlación (`EURUSDm` + `EURJPYm`)
- **Evidencia de código ([risk.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/risk/risk.py#L11-L29)):**
  ```python
  SYMBOL_EXPOSURE_BUCKETS = {
      "US_EQUITY": ("USTECm", "US30m", "US500m", "NVDAm", "TSLAm", "AAPLm", "AMDm"),
      "USD_EXPOSURE": ("EURUSDm", "GBPUSDm", "AUDUSDm", "XAUUSDm", "XAGUSDm", "USDJPYm"),
      "JPY_CARRY": ("USDJPYm", "EURJPYm", "GBPJPYm"),
      ...
  }
  ```
  **No existe bucket `EUR_EXPOSURE`.** `EURUSDm` solo pertenece a `USD_EXPOSURE` y `EURJPYm` solo a `JPY_CARRY` (intersección = vacía).
- **Evidencia empírica en PostgreSQL (`2026-12-03`):** Entre `09:55` y `10:47`, el bot mantuvo abiertos simultáneamente **dos cortos desprotegidos sobre el EUR**: `EURJPYm` (`id=3373`, `0.12`) y `EURUSDm` (`id=3380`, `0.14`). Ambos saltaron por SL en un lapso de 18 minutos (`10:47:13` `-$23.08` y `11:05:06` `-$23.94`) generando un **golpe correlacionado de `-$47.02` (~2R en un solo movimiento del euro)**.

### 4.5 Causa #5 (Demostrada): `exchange_desync_closed` como foco de opacidad y riesgo contable
- **Histórico global:** `n=835`, `-$4,488.03` (dominado por el outlier corrupto `-$4,433.54` del `2026-09-01` en `real`; sin ese registro, `n=834`, `-$54.49`).
- **Ventana Dec 02–03 (Top 6):** `n=8` cierres con neto `+$5.01`, incluyendo pérdidas relevantes sin trazabilidad fina de causa de broker (`EURJPYm` `-$9.68`, `US30m` `-$7.29`, `USTECm` `-$2.15`). Ocurre cuando la posición desaparece en MT5 antes del ciclo local y `get_position_close_summary` no clasifica el deal como SL/TP nativo.

## 5. Archivos afectados
- [zone_bos_retest.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L251-L302)
- [position_evaluator.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/position_evaluator.py#L432-L502)
- [execution.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py#L783-L798)
- [risk.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/risk/risk.py#L11-L29)
- [reconciliation.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/reconciliation.py#L71-L97)
- [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L235-L660)

## 6. Consultas realizadas
- Agrupación por `reason` y por `(symbol, reason)` en `trades` (`mode='demo'`, `2026-12-02`–`2026-12-03`, Top 6).
- Emparejamiento cronológico `OPEN -> CLOSE` por símbolo para atribuir PnL por setup (`zone_bos_retest_m5_*` vs `zone_bos_retest_m15_*`).
- Auditoría fila-a-fila de `EURJPYm`, `EURUSDm`, `US30m` y `US500m` en `2026-12-02`–`2026-12-03`.

## 7. Métricas

| Causa de pérdida (Dec 02–03, Top 6) | Evidencia | Impacto cuantificado | Estatus |
| :--- | :--- | :---: | :---: |
| `zone_bos_retest_m5_short` sin H1 EMA20 | `n=20`, `WR=50%` | **`-$79.46` (~-5.3R)** | **Demostrado** |
| `zone_bos_retest_m5_long` (ruido M5) | `n=15`, `WR=66.7%` | **`-$47.14`** | **Demostrado** |
| BE prematuro en `US500m` (`0.15%`) y `US30m` (`0.10%`) | 7 micro-BE (`$0.16–$0.55`) vs 5 full SL (`-$25`) | **`-$68.07` combinados** | **Demostrado** |
| Re-entrada tras parcial + doble golpe cluster EUR | `id=3373` (`-$23.08`) + `id=3380` (`-$23.94`) | **`-$47.02` en 18 min** | **Demostrado** |
| `forex_htf_trend_invalidation` en `EURJPYm` | `n=5` (`1L + 4S`) | **`-$16.84`** | **Demostrado** |
| `exchange_desync_closed` (histórico / Dec 02–03) | `n=835` hist / `n=8` Dec 02–03 | **`-$4,488.03` hist / `+$5.01` rec.** | **Demostrado** |
| Contraste positivo: `zone_bos_retest_m15_*` | `n=31` (`25L + 6S`), `WR=83.9%` | **`+$235.06`** | **Demostrado** |

## 8. Hallazgos

### Resultados verificados
1. **El edge real de `zone_bos_retest` vive en M15 (`+$235.06`, `83.9%` WR), mientras M5 destruye `-$126.60` (`-$79.46` en `m5_short` + `-$47.14` en `m5_long`).**
2. **La omisión explícita del filtro `_h1_ema20_bias(h1)` fuera de `EURUSDm`** explica la sangría de cortos contratendencia en `USTECm` (`-$50.70`), `US500m` (`-$28.30`) y `XAUUSDm` (`-$21.71`).
3. **La asimetría de `breakeven_trigger_pct` (`0.10%`/`0.15%` en `US30m`/`US500m` vs `5.0%` en `USTECm`/`XAUUSDm`)** corta sistemáticamente las ganadoras de `US30m`/`US500m` en `+$0.20–$0.55` mientras deja intactos los SL de `-$25`.
4. **La ausencia de bucket `EUR_EXPOSURE` + `reentry_cooldown_minutes: 0.0`** permitió duplicar riesgo direccional EUR justo después de tomar parciales en el extremo del movimiento (`-$47.02` en 18 minutos).

### Hipótesis
- **Hipótesis H1 (rechazos silenciosos de `modify_position_stops` en MT5):** Es altamente probable que en velas rápidas de Forex (`EURJPYm`/`EURUSDm`) el *stops level* o latencia de MT5 haya diferido la actualización de BE en eventos históricos anteriores a Dec 02; requiere correlacionar `logs/bot.log` buscando `"Breakeven pendiente en"` para cuantificar la frecuencia exacta.
- **Hipótesis H2 (sensibilidad de `US500m` al ruido M5):** Parte de las pérdidas de `US500m` (`-$59.90`) podrían reducirse simultáneamente al elevar `breakeven_trigger_pct` y exigir M15 + H1 EMA20, pero requiere validación en replay/backtest antes de confirmar si `US500m` mantiene edge positivo neto.

## 9. Severidad
- **CRÍTICA (P0):** `m5_short` sin H1 EMA20, ausencia de bucket `EUR_EXPOSURE` y `reentry_cooldown_minutes: 0.0` tras parcial.
- **ALTA (P1):** BE prematuro en `US30m`/`US500m` y reintento/fallback no garantizado de BE tras cierre parcial en `execution.py`.
- **MEDIA (P2):** Clasificación residual de `exchange_desync_closed` cuando MT5 cierra antes del polling local.

## 10. Limitaciones
- La muestra `zone_bos_retest` (Dec 02–03) tiene `n=68` cierres brutos (2 días de mercado alcista en índices/oro y bajista en EUR), por lo que la magnitud exacta en dólares de cada causa puede variar en regímenes laterales o bajistas.
- El emparejamiento `OPEN -> CLOSE` por símbolo en `trades` asume FIFO por símbolo (suficiente para diagnóstico, aunque se recomienda FK `position_id`).

## 11. Recomendaciones
1. **Extender `_h1_ema20_bias(h1)` a TODOS los símbolos** en `zone_bos_retest.py` (no solo `EURUSDm`) y restringir o deshabilitar `m5_short` (o exigir confirmación M15) hasta validar edge positivo out-of-sample.
2. **Alinear `breakeven_trigger_pct` de `US30m` y `US500m`** a un nivel no prematuro (ej. `>= 1.0R` o `0.05` sincronizado con `USTECm`/`XAUUSDm`, dejando que la protección ocurra tras parcial 1R o trailing).
3. **Añadir bucket `"EUR_EXPOSURE": ("EURUSDm", "EURJPYm")`** en `SYMBOL_EXPOSURE_BUCKETS` (`backend/risk/risk.py`) y fijar `reentry_cooldown_minutes >= 30` (o prohibir nueva entrada en el mismo símbolo mientras exista un runner abierto del mismo lado).
4. **Endurecer BE post-parcial en `execution.py`:** Reintentar `modify_position_stops` (con backoff breve y respeto a `stops_level`) y, si falla, cerrar el remanente o marcar estado `be_retry_pending` prioritario sin requerir `price > breakeven_price` para proteger.
5. **Validación de cordura en `reconciliation.py`:** Bloquear la persistencia de PnL anómalo en `exchange_desync_closed` si excede el riesgo nocional físicamente posible, registrando alerta crítica.

## 12. Experimentos pendientes
- **EXP-LOSS-01:** Backtest comparativo `M15-only + H1 EMA20` vs `M15+M5 sin filtro` sobre los últimos 60 días de los Top 6.
- **EXP-LOSS-02:** Barrido de `breakeven_trigger_pct` (`0.0015`, `0.003`, `0.005`, `0.05` / `1.0R`) en `US500m` y `US30m` midiendo `PF`, `AvgW/AvgL` y `MaxDD`.
- **EXP-LOSS-03:** Auditoría de `logs/bot.log` para contar ocurrencias exactas de `"Breakeven pendiente en"` y `retcode=10016` (Invalid stops).

## 13. Criterios de aceptación
- `Expectancy` de `SHORT` >= `0.0R` en backtest/forward demo de 30+ trades tras activar H1 EMA20 global.
- Cero (0) instancias simultáneas de posiciones desprotegidas en `EURUSDm` + `EURJPYm` en la misma dirección EUR.
- Ratio `AvgW / |AvgL|` en `US30m` y `US500m` mejora de `< 0.35` actual a `>= 0.85` tras corregir el BE prematuro.
- Cero (0) re-entradas en el mismo símbolo dentro de los 30 minutos posteriores a un cierre parcial.
