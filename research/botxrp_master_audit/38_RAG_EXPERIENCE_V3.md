# 38. RAG Experience v3 — Auditoría de Ablación Causal y Diseño de Memoria Limpia

> **Alcance:** Análisis forense de los resultados reproducibles de [`RAG_ABLATION_SNAPSHOT.txt`](RAG_ABLATION_SNAPSHOT.txt), diagnóstico de fallos estructurales de [`rag_memory.py`](../../backend/intelligence/rag_memory.py), [`ml_filter.py`](../../backend/intelligence/ml_filter.py) y [`trader.py`](../../backend/services/trader.py), y especificación de **RAG v3 (24D)** con cuarentena estricta.
> **Restricción:** Documento de diseño y auditoría. No modifica código operativo, configuración, base de datos ni memorias RAG existentes.

---

## 1. Hallazgos Verificados

### 1.1 Resultados Reproducibles de Ablación Causal (`RAG_ABLATION_SNAPSHOT.txt`)
Sobre los **68 registros reales** de `zone_bos_retest_*` con vector 69D en `data/memory/rag_trade_memory.json` (`59/69` dimensiones no constantes), el replay estrictamente causal (cada operación consulta únicamente la memoria cerrada antes de su entrada) arrojó los siguientes resultados:

| Variante | Accionables (`>= min_samples`) | Vetados (`n`, `W`, `PnL USD`, `R`) | Conservados (`n`, `WR`, `PnL USD`, `R`) | Veredicto Verificado |
| :--- | :---: | :---: | :---: | :--- |
| **`C0_RAG_v2_actual_69D`** | `0 / 68` (`0.0%`) | `0` (`W=0`, `$+0.00`, `+0.00R`) | `68` (`55.9%`, `$+33.28`, **`+1.56R`**) | **Inoperante** (100% passthrough) |
| **`RAG_v2_fixed_no_zscore`** | `20 / 68` (`29.4%`) | `6` (`W=4`, **`$+32.55`**, **`+1.32R`**) | `62` (`54.8%`, `$+0.73`, **`+0.24R`**) | **Destructiva** (vetó casi todo el edge) |
| **`RAG_v3_14D_compact`** | `17 / 68` (`25.0%`) | `7` (`W=4`, `$+3.20`, `+0.13R`) | `61` (`55.7%`, `$+30.08`, **`+1.43R`**) | **Subóptima** (pierde contexto útil) |
| **`RAG_v3_24D`** | `14 / 68` (`20.6%`) | `5` (`W=2`, **`$-3.26`**, **`-0.16R`**) | `63` (`57.1%`, **`$+36.54`**, **`+1.72R`**) | **Única variante superior a C0** |
| **`RAG_v3_32D`** | `14 / 68` (`20.6%`) | `6` (`W=3`, `$+0.40`, `-0.01R`) | `62` (`56.5%`, `$+32.88`, `+1.56R`) | **Neutra** (dilución por exceso de dims) |

### 1.2 Explicación Forense de Cada Resultado
1. **Por qué `C0 = 0/68 (+1.56R)`:**
   - **Colapso del coseno por z-score intra-grupo (`rag_memory.py:268-273`):** Al existir `>= 3` muestras en un ancho de vector, centrar y escalar 69 dimensiones con muestras pequeñas (`N = 3..15`) proyecta los vectores sobre un hiperplano donde el ruido de lags/one-hots domina (`mean cos = -0.004`, solo `4.4%` supera `0.42`).
   - **`canonical_setup_name()` devuelve `""` (`ml_filter.py:60-79`):** Ninguna rama reconoce `zone_bos_retest_*`, anulando el fallback a `family_candidates` (`rag_memory.py:238-243`).
   - **Fragmentación de esquema (`11_AUDITORIA_RAG.md`):** Conviven `427` vectores 59D y `141` vectores 69D frente a `75` nombres en `FEATURE_NAMES`, mientras `trader.py:1234` recorta `[:69]`.
2. **Por qué `69D_sin_zscore = +0.24R` vetó ganadores (`+1.32R` vetados):**
   - Al quitar el z-score sin limpiar las dimensiones, el coseno crudo sube artificialmente (`mean = 0.713`, `96.1% >= 0.42`), generando `20/68` casos accionables llenos de **falsos vecinos** dominados por variables de escala no estacionaria o redundantes (10 lags de retorno M1, `is_btc`, `is_long`, 9 one-hots en cero).
   - De los `6` trades vetados, `4` eran ganadores que concentraban `$+32.55` (`+1.32R`), desplomando la expectativa retenida a `$+0.73` (`+0.24R`).
3. **Por qué `14D = +1.43R` quedó por debajo de `C0`:**
   - La compresión a 14D elimina señales discriminantes de microestructura y contexto intradía (p. ej. posición en rango, eficiencia direccional, compresión de volatilidad y rechazo de mecha), vetando `7` trades (`4` ganadores, `+0.13R` perdidos respecto a `C0`).
4. **Por qué `24D = +1.72R` fue la única variante superior:**
   - Captura el punto óptimo entre **capacidad discriminante** y **baja dimensionalidad efectiva** para `N ~ 14–68`. Los `5` trades vetados tenían expectativa negativa real (`$-3.26`, `-0.16R`), elevando el WR de `55.9%` a `57.1%` y el PnL retenido de `$+33.28` (`+1.56R`) a `$+36.54` (`+1.72R`).
   - Al subir a `32D`, las `8` dimensiones adicionales reintroducen colinealidad y ruido, devolviendo el rendimiento a `+1.56R` (idéntico a `C0`).

### 1.3 Contaminación Activa y Brechas de Integridad (`trader.py:304-375`, `11_AUDITORIA_RAG.md`)
- **Protección parcial existente:** `exchange_desync_closed` se filtra (`trader.py`), evitando que `835` cierres desincronizados (`$-4,488.03`) entren en memoria.
- **Brechas abiertas verificadas:**
  1. `max_initial_loss_usd = 0.0` en `config/settings.json` desactiva el filtro de outliers en `trader.py:324`.
  2. **Atribución errónea de features (`trader.py:341-342`):** Si `entry_order_id` no aparece en los últimos `500` trades, hace fallback al último trade del símbolo, asociando el PnL de un trade al vector de otro.
  3. **Sin filtro de cierres parciales, manuales o de ejecución degradada:** Rechazos parciales, `slippage_pct` extremo y desconexiones entran como "fallo de patrón".
  4. **Mezcla `demo` / `paper` / `real`:** `rag_trade_memory.json` no separa ni filtra por `trading_mode`, contaminando memorias reales/demo con ejecuciones paper o viceversa.
  5. **Baja cobertura de `pnl_r` (`20.2%`, `115/568`):** El `79.8%` restante solo tiene `pnl_usd`, que depende del lotaje (`0.01` vs `0.04` vs `0.08`) y distorsiona la media ponderada.

---

## 2. Hipótesis

- **H1 (Espacio 24D estacionario):** Un vector de `24` features estacionarias normalizadas por familia con escalado robusto congelado (mediana/IQR offline, sin z-score intra-grupo `N >= 3`) maximiza la relación señal/ruido en muestras pequeñas (`N = 10..200`) y reduce los falsos vetos.
- **H2 (Cuarentena + Aislamiento de Modo):** Exigir `match exacto de entry_order_id`, `risk_usd > 0`, `close_reason` en allowlist y aislamiento estricto por `trading_mode` elimina la contaminación por errores de ejecución y heterogeneidad de lotaje.
- **H3 (Backoff Jerárquico):** Priorizar `símbolo + dirección + setup_canónico` (Tier 1) y hacer backoff ponderado `0.60x` a `familia + dirección + setup_canónico` (Tier 2) resuelve el arranque en frío sin mezclar físicas incompatibles (`crypto` vs `forex` vs `indices`).

---

## 3. Diseño Propuesto: RAG Experience v3

### 3.1 Corrección de `canonical_setup_name()`
Debe incorporarse explícitamente el contrato de `zone_bos_retest` y los 5 motores futuros antes de cualquier fallback:
- `zone_bos_retest_*` -> `"zone_bos_retest"`
- `trend_following_*` / `trend_continuation` -> `"trend_continuation"`
- `momentum_breakout_*` / `orb_breakout` -> `"breakout"`
- `trend_reversal_*` / `liquidity_sweep` -> `"swing_reversal"`
- `scalping_*` -> `"scalping_range"`

### 3.2 Esquema y Orden de Features 24D (Disponibilidad Temporal Estricta)
Todas las features deben calcularse **exclusivamente** sobre velas cerradas `<= t_entry` (sin `shift(-k)`, sin rango futuro de la vela en curso, sin datos post-entrada). Orden canónico congelado (`schema_version = "rag_v3_24d"`):

| Índice | Feature | Grupo | Disponibilidad Temporal |
| :---: | :--- | :--- | :--- |
| `0` | `directional_trend_5m` | Contexto MTF | Última vela M5 cerrada `<= t_entry` |
| `1` | `directional_trend_15m` | Contexto MTF | Última vela M15 cerrada `<= t_entry` |
| `2` | `directional_trend_1h` | Contexto MTF | Última vela H1 cerrada `<= t_entry` |
| `3` | `directional_structure_5m` | Estructura | Última vela M5 cerrada `<= t_entry` |
| `4` | `directional_structure_15m` | Estructura | Última vela M15 cerrada `<= t_entry` |
| `5` | `directional_structure_1h` | Estructura | Última vela H1 cerrada `<= t_entry` |
| `6` | `directional_ema20_distance_atr` | Distancia/Tendencia | Cierre de vela de señal `t_entry` |
| `7` | `directional_ema50_distance_atr` | Distancia/Tendencia | Cierre de vela de señal `t_entry` |
| `8` | `directional_ema20_slope_5_atr` | Pendiente | Ventana `[t-5, t_entry]` |
| `9` | `adx_scaled` | Régimen | ADX(14) cerrado en `t_entry` |
| `10` | `choppiness_index_14` | Régimen | Ventana 14 velas cerrada en `t_entry` |
| `11` | `kaufman_efficiency_ratio_10` | Eficiencia | Ventana 10 velas cerrada en `t_entry` |
| `12` | `atr_ratio_20` | Volatilidad | `ATR_7 / ATR_20` en `t_entry` |
| `13` | `vol_regime_compression` | Compresión | `BB_width` / `ATR` en `t_entry` |
| `14` | `bb_width_atr` | Volatilidad | Bandas Bollinger cerradas en `t_entry` |
| `15` | `directional_rsi` | Momentum | RSI(14) cerrado en `t_entry` |
| `16` | `directional_momentum_3_atr` | Momentum | Retorno 3 velas / ATR en `t_entry` |
| `17` | `directional_vol_norm_momentum_20` | Momentum | Retorno 20 velas / vol en `t_entry` |
| `18` | `directional_range_position_20` | Posición en Rango | Posición en `[min_20, max_20]` en `t_entry` |
| `19` | `body_to_range_ratio` | Price Action | Vela de señal cerrada en `t_entry` |
| `20` | `favorable_wick_rejection_ratio` | Price Action | Vela de señal cerrada en `t_entry` |
| `21` | `spread_atr` | Costo/Liquidez | Spread snapshot exacto al momento `t_entry` |
| `22` | `hour_sin` | Sesión | Hora UTC de `t_entry` |
| `23` | `hour_cos` | Sesión | Hora UTC de `t_entry` |

### 3.3 Reglas de Cuarentena y Gobernanza de Ingesta
1. **Allowlist estricta de `close_reason`:** Solo `mt5_stop_loss`, `mt5_take_profit`, `trailing_stop`, `breakeven_stop`, `structure_exit`, `profit_lock`. Bloqueo duro a `exchange_desync_closed`, cierres manuales, errores de broker y cierres parciales huérfanos.
2. **Trazabilidad obligatoria:** Rechazar ingesta si `entry_order_id` no coincide exactamente (eliminar fallback al último trade del símbolo) o si `risk_usd <= 0` / `pnl_r is None`.
3. **Filtro de ejecución limpia:** Excluir trades donde `slippage_pct > 2 * slippage_limit_pct` o `spread_at_entry > spread_limit_pct` (registrarlos en telemetría de ejecución, nunca como experiencia de mercado).
4. **Aislamiento de entorno:** Cada registro almacena `trading_mode` (`demo` / `paper` / `real`), `engine_id` y `schema_version = "rag_v3_24d"`. Las consultas en `real` solo leen memoria `real` (o `demo` validada explícitamente en cuarentena separada), nunca `paper` mezclado.
5. **Escalado sin z-score intra-grupo:** Usar mediana/IQR robusta precalculada offline por familia (`indices`, `gold`, `forex`) + similitud coseno con decaimiento temporal exponencial (`half-life = 30 días`).

---

## 4. Implementación Experimental y Resultados Reproducibles

- **Implementación experimental:** El replay causal de ablación se ejecutó sobre los `68` registros `zone_bos_retest_*` con vector 69D en `data/memory/rag_trade_memory.json`, recortando los subconjuntos de features (`14D`, `24D`, `32D`) y evaluando con `z-score` desactivado.
- **Resultados reproducibles:** Verificados directamente en [`RAG_ABLATION_SNAPSHOT.txt`](RAG_ABLATION_SNAPSHOT.txt) (`C0: +1.56R`, `69D sin z-score: +0.24R`, `14D: +1.43R`, **`24D: +1.72R`**, `32D: +1.56R`).

---

## 5. Limitaciones y Trabajo Pendiente

- **Limitaciones:**
  - El tamaño muestral de la ablación es pequeño (`n = 68` trades ZBR, `14` accionables en `24D`), insuficiente para significancia estadística definitiva sin ampliar histórico.
  - El `79.8%` de la memoria histórica total (`453/568`) carece de `pnl_r` verificado y proviene de setups legacy M1 incompatibles.
- **Trabajo pendiente:**
  1. Generar memoria histórica limpia de `24D` mediante el simulador causal de Dataset v4 (`39_TRAINING_DATASET_V4.md`) para poblar el arranque en frío por familia y símbolo.
  2. Desplegar **RAG v3 (24D)** primero en **modo Shadow** (`solo logging`, `delta_score = 0`) durante `>= 200` trades ZBR antes de autorizar vetos (`delta < 0`) en vivo.
  3. Validar la configuración `C2 (Solo RAG v3)` vs `C1 (Sin RAG/Sin ML)` y `C4 (RAG v3 + ML)` en Walk-Forward OOS.
