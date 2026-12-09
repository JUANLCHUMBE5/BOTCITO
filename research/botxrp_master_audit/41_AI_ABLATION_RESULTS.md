# 41. Resultados de Ablación de IA (`C0`–`C5`) y Estado Experimental

**Equipos:** `continuous-learning` + `backtesting-optimization` + `risk-management` + `trading-orchestrator`  
**Fuentes base:** [RAG_ABLATION_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/RAG_ABLATION_SNAPSHOT.txt), [11_AUDITORIA_RAG.md](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/11_AUDITORIA_RAG.md), [12_AUDITORIA_MACHINE_LEARNING.md](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/12_AUDITORIA_MACHINE_LEARNING.md), [16_BACKTESTING.md](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/16_BACKTESTING.md), [22_ROADMAP_IMPLEMENTACION.md](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/22_ROADMAP_IMPLEMENTACION.md).  
**Restricción:** Documento de auditoría y experimentación offline. Ningún parámetro operativo, modelo ni memoria RAG fue modificado.

---

## 1. Hallazgos Verificados

1. **Baseline congelado (`C0`) inoperante en `zone_bos_retest` (ZBR):**
   - **RAG v2 (`69D` + z-score intra-grupo con `N >= 3`):** En replay causal sobre `68/68` registros ZBR (`59/69` dimensiones no constantes), logra **`0 / 68` decisiones accionables** (`Vetoed = 0`, `Kept = 68`, `WR = 55.9%`, `PnL = $+33.28`, `R = +1.56R`). Además, `canonical_setup_name()` mapea `zone_bos_retest_*` a `""`, anulando el fallback por familia.
   - **ML v3 (`HistGradientBoostingClassifier` en M1):** `4/6` artefactos están desaprobados (`approved_for_filter: false`, incluyendo `indices` con `Test AUC = 0.4861` y `gold` con `Test AUC = 0.4831`). El único modelo activo en Top 6 (`forex`, `Test AUC = 0.5614`, `trained_threshold = 0.57`) sufre sobrescritura por `minimum_probability = 0.35` en `config/settings.json`, degradándolo a casi passthrough. Todos los modelos están entrenados en velas **M1** con 9 setups sintéticos (`setup_* = 0.0` en ZBR).
2. **Contaminación y brechas de trazabilidad previas a P0:**
   - Existen `835` registros `exchange_desync_closed` (`-$4,488.03`, con outlier `-$4,433.54` en `XAUUSDm`) y `trades` no consolida `OPEN` ↔ parciales ↔ `CLOSE` vía `position_id`/`parent_ticket`/`deal_id` (P0.1).
   - `rag_trade_memory.json` (`568` memorias: `427` en `59D` y `141` en `69D`) solo tiene `pnl_r` y `risk_usd > 0` en `115/568 (20.2%)` y carece de aislamiento por `trading_mode` (`demo`/`paper`/`real`).

---

## 2. Hipótesis

- **H1 (RAG Experience compacto, `C2`):** Eliminar el z-score intra-grupo (`N >= 3`), mapear `zone_bos_retest_*` en `canonical_setup_name()` y reducir el vector de `69D` a `14D–24D` con escalado robusto global restaura la recuperabilidad causal en ZBR y permite vetar setups perdedores sin destruir la expectancy positiva.
- **H2 (ML v4 / Meta-Labeling ZBR, `C3`):** Reentrenar clasificadores regularizados (`LogisticRegression L2` / `CatBoost` superficial) sobre eventos nativos ZBR M5/M15 con Purged K-Fold CV + Embargo (`>= 90` barras), respetando `trained_threshold` (`minimum_probability = 0.0`), aportará mejora OOS sobre reglas puras (`C1`).
- **H3 (RAG + ML v4, `C4` y RAG Knowledge, `C5`):** Combinar ML v4 + RAG Experience (`C4`) o añadir RAG Knowledge estructurado (`C5`) solo es justificable si supera estrictamente a `max(C1, C2, C3)` en Expectancy neta y estabilidad Monte Carlo bajo backtester causal v4.

---

## 3. Diseño Propuesto (Matriz de Ablación `C0`–`C5`)

| Config | Componentes Activos | Propósito Experimental | Estado Actual |
| :--- | :--- | :--- | :--- |
| **`C0`** | Baseline congelado (RAG v2 69D + ML v3 M1 `0.35` en `forex`) | Referencia histórica de producción | **VERIFICADO (inoperante en ZBR)** |
| **`C1`** | Sin RAG / Sin ML (reglas puras `zone_bos_retest` + filtros de sesión/riesgo) | Línea base causal limpia sin IA | **PARCIAL** (coincide con `C0` en RAG sobre los 68 ZBR; **NO EVALUADO** en OOS 12–24m) |
| **`C2`** | `C1` + RAG Experience (ablación 69D sin z-score vs `14D` / `24D` / `32D`) | Medir aporte aislado de memoria episódica | **EVALUADO en replay causal `n=68`** (`RAG_ABLATION_SNAPSHOT.txt`); **NO EVALUADO** en OOS largo |
| **`C3`** | `C1` + ML v4 (Meta-Labeling ZBR M5/M15, calibración OOF, sin override `0.35`) | Medir aporte aislado de ML supervisado | **NO EVALUADO / BLOQUEADO** |
| **`C4`** | `C1` + RAG Experience v3 + ML v4 (consenso sin doble conteo) | Verificar sinergia vs redundancia | **NO EVALUADO / BLOQUEADO** |
| **`C5`** | `C1` (+ `C2`/`C3`) + RAG Knowledge (reglas/regímenes documentados) | Evaluar conocimiento estructural curado | **NO EVALUADO / BLOQUEADO** |

---

## 4. Implementación Experimental y Resultados Reproducibles (`C0` vs `C2`)

### 4.1 Replay Causal sobre 68 Registros `zone_bos_retest`
Fuente exacta: [RAG_ABLATION_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/RAG_ABLATION_SNAPSHOT.txt) (evaluación estrictamente causal; cada trade consulta únicamente memorias previas a su cierre).

| Variante | Actionable | Vetoed (Trades / Wins / PnL / R) | Kept (Trades / WR / PnL / R) | Delta R vs `C0` | Diagnóstico |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`C0_RAG_v2_actual_69D`** | `0 / 68` | `0` (`W=0`, `$+0.00`, `+0.00R`) | `68` (`WR=55.9%`, `$+33.28`, **`+1.56R`**) | `0.00R` | Colapso coseno por z-score 69D + `canonical=""` |
| **`C2: RAG_v2_fixed_no_zscore`** | `20 / 68` | `6` (`W=4`, `$+32.55`, `+1.32R`) | `62` (`WR=54.8%`, `$+0.73`, **`+0.24R`**) | **`-1.32R`** | **Falla:** 69D sin z-score veta ganadores clave |
| **`C2: RAG_v3_14D_compact`** | `17 / 68` | `7` (`W=4`, `$+3.20`, `+0.13R`) | `61` (`WR=55.7%`, `$+30.08`, **`+1.43R`**) | `-0.13R` | Recupera accionabilidad (`25%`), leve merma |
| **`C2: RAG_v3_24D`** | **`14 / 68`** | **`5` (`W=2`, `$-3.26`, `-0.16R`)** | **`63` (`WR=57.1%`, `$+36.54`, `+1.72R`)** | **`+0.16R`** | **Única variante > `C0`:** veta pérdidas netas |
| **`C2: RAG_v3_32D`** | `14 / 68` | `6` (`W=3`, `$+0.40`, `-0.01R`) | `62` (`WR=56.5%`, `$+32.88`, **`+1.56R`**) | `0.00R` | Neutro respecto a `C0` |

### 4.2 Lectura Técnica de Resultados
- Quitar el z-score manteniendo `69D` (`RAG_v2_fixed_no_zscore`) destruye la rentabilidad (`+1.56R` → `+0.24R`) porque las dimensiones ruidosas dominan la similitud.
- La compactación de dimensionalidad (`14D`, `24D`, `32D`) resuelve el colapso coseno (`14–17/68` accionables vs `0/68` en `C0`). **`RAG_v3_24D`** es el único candidato que supera a `C0` en la muestra disponible (`+1.72R` vs `+1.56R`, `WR = 57.1%` vs `55.9%`, vetando 5 trades con PnL neto `$-3.26` / `-0.16R`).

### 4.3 Experimentos Marcados como `NO EVALUADO / BLOQUEADO`
- **`C1` (OOS histórico puro):** `NO EVALUADO / BLOQUEADO` hasta contar con el **backtester causal v4** (históricos OHLCV M1 + Bid/Ask Exness 12–24 meses, `shift(1)` MTF, spread/slippage real, sin look-ahead).
- **`C3` (ML v4):** `NO EVALUADO / BLOQUEADO` por falta de: (a) **P0.1** (trazabilidad `position_id`/`parent_ticket`/`deal_id` y cuarentena de outliers), (b) **backtester causal v4** para etiquetar eventos nativos ZBR M5/M15, y (c) **reentrenamiento offline** con Purged K-Fold + Embargo (`>= 90` barras).
- **`C4` (RAG + ML v4):** `NO EVALUADO / BLOQUEADO` hasta completar `C2` en OOS largo y `C3`.
- **`C5` (RAG Knowledge):** `NO EVALUADO / BLOQUEADO` hasta completar P0, backtester causal v4 y definir/indexar el corpus de conocimiento sin fuga temporal.

---

## 5. Limitaciones

1. **Tamaño muestral reducido en `C2`:** `n = 68` trades ZBR (~2 días) es insuficiente para significancia estadística definitiva (Gate 1 de `16_BACKTESTING.md` exige `n >= 150` trades por símbolo / `>= 300` en portafolio en `>= 6` meses OOS).
2. **Ausencia de manifest en `DATA/TRAINING/RAW`:** `RAG_ABLATION_SNAPSHOT.txt` sección 1 reporta manifiesto vacío, confirmando ausencia de dataset offline versionado listo para `C3`/`C4`.
3. **Asimetría `C0` vs `C1` en `forex`:** En `EURUSDm`/`EURJPYm`, `C0` tiene `ml_filter` activo con umbral degradado `0.35`, lo que impide igualar `C0` con `C1` fuera de la muestra ZBR aislada.

---

## 6. Trabajo Pendiente (Secuencia Obligatoria)

1. **Ejecutar P0.1** (migración `position_id`/`parent_ticket`/`deal_id`, mapeo `DEAL_REASON_*`, cuarentena `abs(pnl) > 5 * risk_usd`) para garantizar datos limpios.
2. **Construir Backtester Causal v4** (`16_BACKTESTING.md`) con datos Exness M1 + Bid/Ask (12–24 meses) y evaluar **`C1`** como línea base real.
3. **Evaluar `C2` (`RAG_v3_14D`/`24D`/`32D`)** en el backtester causal v4 sobre `>= 300` trades OOS para confirmar si la ganancia de `24D` (`+0.16R` en `n=68`) se sostiene.
4. **Reentrenar ML v4 (`C3`)** offline sobre ZBR M5/M15 (Purged CV + Embargo + holdout 20% intocable) con `minimum_probability = 0.0`, y ejecutar ablación completa **`C1` vs `C2` vs `C3` vs `C4` vs `C5`** antes de pasar a Shadow Mode.
