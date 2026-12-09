# 11. Auditoría Técnica de RAG v2 (`RAGMemoryEngine`)

**Alcance:** Diagnóstico forense de `backend/intelligence/rag_memory.py`, `data/memory/rag_trade_memory.json` y su integración en `backend/services/trader.py`.  
**Veredicto Ejecutivo:** **NO OPERATIVO EN `zone_bos_retest` (0% de activación accionable).** Aunque RAG v2 almacena 568 memorias y bloquea `exchange_desync_closed`, sufre una combinación de tres fallos estructurales (colapso coseno en 69D por z-score con `N >= 3`, mapeo vacío en `canonical_setup_name()` para `zone_bos_retest_*`, y desalineación de esquema 59D/69D/75D) que lo dejan completamente ciego en la estrategia activa.

---

## 1. Inventario Verificado de Memoria (`data/memory/rag_trade_memory.json`)

| Dimensión / Campo | Valor Verificado | Observación Técnica |
| :--- | :--- | :--- |
| Versión de esquema | `version: 2` | Límite FIFO de 2,000 entradas (`rag_memory.py:170`) |
| Total de memorias | **568 entradas** | 278 wins (48.9%) / 290 losses (51.1%); PnL mín `$-25.33`, máx `$+55.73` |
| Dimensionalidad de vectores | **427 en 59D** / **141 en 69D** | `FEATURE_NAMES` actual en `ml_filter.py` tiene **75D**; `trader.py:1234` recorta `[:69]` |
| Cobertura de `pnl_r` y `risk_usd > 0` | **115 / 568 (20.2%)** | 79.8% de memorias solo tienen `pnl_usd` bruto (dependiente de lotaje) |
| Cobertura de `session` y `regime` | **113 / 568 (19.9%)** | Penalización/bono de peso (`1.20` vs `0.85/0.80`) sesgado hacia entradas recientes |
| Distribución por familia | `crypto`: 179, `gold`: 149, `forex`: 127, `indices`: 81, `energy`: 24, `general`: 8 | Sobrerrepresentación de crypto (deshabilitado en Top 6 actual) |
| Entradas `zone_bos_retest_*` | **68 / 568 (12.0%)** | `m5_long`: 20, `m15_long`: 20, `m5_short`: 20, `m15_short`: 8 |

---

## 2. Replay Causal en `zone_bos_retest` (Evidencia Empírica)

Ejecutando replay estrictamente causal (cada trade consulta solo la memoria acumulada previa a su cierre) con los parámetros reales de producción (`similarity_threshold=0.42`, `min_samples=4`, `k_neighbors=10`):

| Setup `zone_bos_retest` | Trades Evaluados | Con >= 1 vecino (`cos >= 0.42`) | Accionables (`samples >= 4`) | Impacto Real en Score |
| :--- | :---: | :---: | :---: | :---: |
| `zone_bos_retest_m5_short` | **20** | 6 (30.0%) | **0 / 20 (0.0%)** | `delta = 0.0` (nulo) |
| `zone_bos_retest_m5_long` | 20 | 10 (50.0%) | **0 / 20 (0.0%)** | `delta = 0.0` (nulo) |
| `zone_bos_retest_m15_long` | 20 | 10 (50.0%) | **0 / 20 (0.0%)** | `delta = 0.0` (nulo) |
| `zone_bos_retest_m15_short` | 8 | 3 (37.5%) | **0 / 8 (0.0%)** | `delta = 0.0` (nulo) |
| **Total ZBR** | **68** | **29 (42.6%)** | **0 / 68 (0.0%)** | **100% inoperante** |

**Conclusión:** RAG v2 no vetó ni fortaleció ni una sola operación de `zone_bos_retest` en el periodo auditado.

---

## 3. Causas Raíz del Fallo de Recuperación

### 3.1 Colapso del Coseno en 69D por Z-Score con `N >= 3`
En `backend/intelligence/rag_memory.py:268-273`, cuando un grupo por ancho de vector tiene `len(group) >= 3`, el motor centra y escala cada una de las 69 columnas contra la media y desviación estándar muestral del propio subgrupo (`(matrix - mean) / scale`) antes de calcular la similitud coseno.

- **Efecto geométrico verificado sobre `zone_bos_retest` (`n = 206` pares query-candidato con `N >= 3`):**
  - **Con z-score (actual):** `mean = -0.004`, `mediana = -0.013`, `P90 = 0.304`, `max = 0.651` -> solo **9 / 206 (4.4%)** superan `0.42`.
  - **Sin z-score (coseno crudo):** `mean = 0.713`, `mediana = 0.738`, `P90 = 0.892`, `max = 0.967` -> **198 / 206 (96.1%)** superan `0.42`.
- **Por qué colapsa:** Restar la media por característica en 69 dimensiones con muestras diminutas (`N = 3..15`) proyecta los vectores sobre un hiperplano centrado en el origen donde decenas de features ruidosas/ortogonales (lags de retorno, senos/cosenos horarios, indicadores redundantes, one-hots en cero) dominan el producto punto, haciendo que dos trades genuinamente análogos sean casi ortogonales (`cos ~ 0`).

### 3.2 Fallo de `canonical_setup_name()` en `ml_filter.py:60-79`
Ninguna rama de `canonical_setup_name()` reconoce `zone_bos_retest_*`:
- Los **68 registros** de `zone_bos_retest_*` mapean a `""` (cadena vacía).
- En `rag_memory.py:235-243`, cuando `exact_candidates < min_samples (4)`, RAG intenta ampliar a `family_candidates` usando `target_canonical`. Al ser `""`, el fallback por familia de setup queda completamente anulado y nunca recupera análogos de `m5`/`m15` ni de setups estructurales equivalentes.

### 3.3 Degradación del Vector en Runtime (`trader.py:1231-1234`)
En inferencia en vivo, `trader.py` construye `row_frame = pd.DataFrame([row.to_dict()])` (una **única fila**) y recorta `features.iloc[0, :69]`:
- Se descartan las últimas 6 columnas de `FEATURE_NAMES` (75D) que requieren ventanas rolling de 10–20 velas (`kaufman_efficiency_ratio_10`, `choppiness_index_14`, `directional_vol_norm_momentum_20`, etc.), pero el vector sigue cargado de 10 lags + 9 one-hots de setup (todos en `0.0` para ZBR) + ruido de alta dimensión.
- Además, conviven 427 vectores de 59D y 141 de 69D en el mismo archivo JSON; `by_width` los particiona en grupos separados, fragmentando aún más el tamaño muestral `N`.

---

## 4. Comparativa Arquitectónica: Global vs Familia vs Instrumento vs Híbrido

| Arquitectura RAG | Ventajas | Riesgos / Limitaciones | Idoneidad para BOTXRP (Top 6) |
| :--- | :--- | :--- | :--- |
| **RAG Global** | Máxima densidad muestral desde el día 1. | Mezcla microestructuras incompatibles (ej. `BTCUSDTm` 24/7 con `EURUSDm` Forex o `USTECm` apertura NY). | **Descartado** como capa única. |
| **RAG por Familia** (`indices`, `gold`, `forex`) | Balancea muestra y física de mercado; comparte sesiones y volatilidad relativa. | `US500m` (`PF=0.42` en ZBR) y `USTECm` (`PF=1.51`) divergen fuerte; diluye trampas específicas de símbolo. | **Útil como respaldo** (Tier 2). |
| **RAG por Instrumento** | Máxima especificidad local (spread, sesión, sesgo direccional propio). | Arranque en frío severo (`N < 20` por símbolo y dirección en ZBR). | **Insuficiente solo** en fase temprana. |
| **Híbrido Jerárquico (Recomendado)** | Prioriza `símbolo + dirección + setup` (Tier 1); si `N_eff < 6`, hace backoff ponderado a `familia + dirección + setup_canónico` (Tier 2) con peso `0.60x` y shrinkage bayesiano hacia el prior de familia. | Requiere limpieza de esquema y espacio compacto para evitar ruido dimensional. | **Óptimo** para el volumen real del bot. |

---

## 5. Prevención de Contaminación por Errores de Ejecución

### Estado Actual en `backend/services/trader.py:304-375`
- **Lo que SÍ protege:** `if close_reason == "exchange_desync_closed": return` impide que los 835 cierres desincronizados (`$-4,488.03` acumulados en PostgreSQL, incluyendo el outlier `$-4,433.54` en `XAUUSDm`) contaminen RAG.
- **Brechas activas que SÍ pueden contaminar la memoria:**
  1. **Guard de PnL extremo inactivo:** `trader.py:324` exige `max_initial_loss > 0`, pero en `config/settings.json` el parámetro `max_initial_loss_usd` es `0.0` para todos los símbolos Top 6 -> el filtro de outliers nunca se ejecuta.
  2. **Atribución errónea de features (`trader.py:341-342`):** Si `position.entry_order_id` no coincide con los últimos 500 trades, el código cae silenciosamente al último trade del símbolo (`if entry_trade is None: entry_trade = trade`), asociando el PnL actual a un vector de entrada de otra operación.
  3. **Sin filtro de calidad de ejecución:** Cierres por desconexión, rechazo parcial, `slippage_pct` extremo, spread fuera de rango o intervención manual entran como "patrón de mercado fallido".
  4. **Sin separación de `trading_mode`:** `rag_trade_memory.json` no almacena el campo `mode` (`demo` / `paper` / `real`), mezclando ejecuciones de entornos distintos.

### Reglas Obligatorias de Cuarentena e Ingesta (RAG v3)
1. **Allowlist de `close_reason`:** Solo ingerir cierres de mercado válidos (`mt5_stop_loss`, `mt5_take_profit`, `trailing_stop`, `breakeven_stop`, `structure_exit`, `profit_lock`). Excluir `exchange_desync_closed`, cierres manuales, errores de broker y timeouts de conectividad.
2. **Integridad de trazabilidad:** Rechazar ingesta si no hay match exacto por `entry_order_id` o si `risk_usd <= 0` (obligar `pnl_r` verificado; no mezclar USD sin normalizar por riesgo).
3. **Filtro de ejecución limpia:** Excluir trades con `slippage_pct > 2 * slippage_limit_pct` o `spread_at_entry > spread_limit_pct` (etiquetarlos como fallo de ejecución, nunca de señal).
4. **Aislamiento por modo y versión de estrategia:** Guardar `mode`, `strategy_mode` y `schema_version`; consultar únicamente memorias compatibles.

---

## 6. Recomendaciones Priorizadas para RAG v3

1. **Reducir dimensionalidad de 69D a 14–16 features curadas y estacionarias** (ej. `directional_trend_5m/15m/1h`, `directional_structure_15m/1h`, `atr_ratio_20`, `adx_scaled`, `directional_rsi`, `directional_ema20_distance_atr`, `body_to_range_ratio`, `favorable_wick_rejection_ratio`, `spread_atr`, `hour_sin/cos`).
2. **Eliminar el z-score intra-grupo con `N >= 3`:** Reemplazar por escalado robusto global congelado (mediana/IQR calculado offline sobre histórico por familia) + distancia coseno o RBF/Mahalanobis diagonal con decaimiento exponencial por antigüedad (half-life 30 días).
3. **Mapear `zone_bos_retest_*` en `canonical_setup_name()`** a su propio contrato canónico (`"zone_bos_retest"`), separándolo de setups legacy M1.
4. **Activar RAG en modo Shadow (solo logging) durante 200+ trades ZBR** antes de permitir vetos (`delta < 0`) o boosts (`delta > 0`) en el score operativo.
