# 00 — Resumen Ejecutivo (BOTXRP Auditoría Maestra)

- **Especialista responsable:** `trading-orchestrator` (coordinando 18 skills nativas de Notion + 3 perfiles temporales).
- **Fecha de corte:** 2026-12-03 23:35 (America/Lima).
- **Modo:** Investigación solo-lectura (`research/botxrp_master_audit/`). **Bot operativo intacto en Demo (`Exness-MT5Trial11`).**

---

## 1. Diagnóstico en 60 Segundos

1. **La "pérdida histórica de -$4,638.90" es un espejismo contable:** Un solo registro corrupto del `2026-09-01` (`mode=real`, `XAUUSDm`, `0.01` lot, `pnl=-$4,433.54`, literalmente el precio del oro guardado como pérdida) explica el **95.6%** del déficit histórico (`98.79%` de `exchange_desync_closed`). Sin ese outlier, el histórico Demo (`835` cierres) es **`+$1.28`** y la fase actual **`zone_bos_retest` (02–03 Dic)** gana **`+$89.76`** en Top 6 (`+$68.98` incluyendo 7 cierres residuales de `GBPUSDm`/`BTCUSDTm`).
2. **El motor actual tiene edge positivo, pero 4 fugas técnicas verificadas lo están drenando:**
   - **`zone_bos_retest_m5_short` sin filtro `H1 EMA20`** (`zone_bos_retest.py:287`): solo `EURUSDm` lo tiene activo y fue el **único** ganador en `m5_short` (`75% WR, +1.33R`); los otros 5 mercados perdieron **`-$130.28 (-6.65R)`**.
   - **Breakeven prematuro en `US500m` (`0.15%`) y `US30m` (`0.10%`):** estrangula ganadores en `+0.25R–+0.35R`, hundiendo sus PF a **`0.42`** y **`0.76`** (vs `XAUUSDm PF 2.13`, `EURJPYm PF 1.98`, `EURUSDm PF 1.77`, `USTECm PF 1.51`).
   - **RAG v2 inoperante (`0/68` matches accionables en `zone_bos_retest`):** `canonical_setup_name()` devuelve `""` y el z-score intra-grupo en 69D colapsa el coseno a mediana `0.049`. **ML v3** está apagado en 4/6 mercados y degradado por `minimum_probability: 0.35` en Forex.
   - **Fugas de riesgo y correlación:** falta bucket `EUR_EXPOSURE` (`-$47.02` en 18 min el 03 Dic), `reentry_cooldown_minutes: 0.0`, bug de conversión JPY en `risk.py:185-188` y **14 workers ociosos** que generaron 62 errores `-6 Authorization failed` en 1.83s.
3. **Sesiones (America/Lima):** **Mañana (`05:00–11:59`)** genera **`+$166.10` (`PF 1.48`, `123.7%` del PnL neto)**. La **Tarde (`12:00–14:59`)** pierde **`-$59.63`** (confirmando el bloqueo actual). En la **Noche (`18:00–23:59`, `MaxDD $134.51`)**, **solo `USTECm` gana (`+$52.17`)** mientras `XAUUSDm` pierde **`-$52.66`**.
4. **Capital pequeño (`$50 / $100 / $200`) y meta `$50/sesión` (`$100/día`):**
   - `$50` y `$100` requieren **Exness Standard Cent** obligatoriamente. En `$200` Standard, el riesgo óptimo es **`2.0%` (`$4/trade`) con `min_trade_volume_lots: 0.01`** y **sin `XAUUSDm`** (o usar cuenta **Cent**).
   - La meta de **`$50/sesión ($100/día)` NO es viable con `$50–$200`**: bajo una expectancy optimizada realista (`+0.20R/trade`, `3` trades/sesión), requiere **`$4,167` (@2%) u `$8,333` (@1%)**.

---

## 2. Resolución de Contradicciones entre Especialistas (`trading-orchestrator`)

| Contradicción | Posturas | Decisión del Orquestador |
| :--- | :--- | :--- |
| **`US500m` y `US30m`: ¿apagar ya o arreglar BE?** | `us500`/`us30-specialist` recomiendan desactivar experimentalmente; `quant-trading` muestra que su BE (`0.10–0.15%`) explica su bajo `AvgW`. | **Podar a 4 mercados core (`USTECm`, `XAUUSDm`, `EURUSDm`, `EURJPYm`) en Demo/Real inmediato** para concentrar capital y evitar duplicar `US_EQUITY`, y probar `US500m`/`US30m` con BE en `R` solo en **Challenger (Shadow Mode)**. |
| **`min_trade_volume_lots: 0.02` vs `0.01` en `$200`** | Parcial 50% requiere `>= 0.02`; `risk-management` demuestra bloqueos del 20%–100% con `0.02` en `$200`. | **Usar `min_trade_volume_lots: 0.01` en perfiles Real `$50–$200`** (el sizer asignará `0.02+` + parcial 50% automáticamente cuando el SL quepa en `$4`, y degradará a `0.01` sin cancelar cuando sea más amplio). |
| **Sesión Nocturna (`18:00–23:59`)** | Noche global pierde `-$21.99`, pero `USTECm` gana `+$52.17`. | **Horario por instrumento (no global):** operar `XAUUSDm` y `EURJPYm` **solo en Mañana (`05:00–11:59`)**, y permitir `USTECm` en **Mañana + Noche**. |
