# 02_RECONCILIACION_DATOS.md — Reconciliación Forense de Datos y Contabilidad

## 1. Especialista responsable
- **Skill principal:** `trade-forensics` (nativa en Notion)
- **Soporte:** `market-regime-analysis` (contexto de periodos de evaluación)

## 2. Objetivo
Resolver de forma exacta, reproducible y al centavo todas las discrepancias numéricas detectadas entre reportes previos y la base de datos PostgreSQL activa de BOTXRP:
1. Diferencia de conteo **67 vs 68** cierres (y **75** totales) en la ventana `2026-12-02` – `2026-12-03`.
2. Diferencia de PnL neto **+$68.98 vs +$89.76** en la misma ventana.
3. Separación estricta de entornos **Demo vs Paper vs Real** en la tabla `trades`.
4. Diagnóstico forense del outlier extremo **-$4,433.54** del `2026-09-01` etiquetado como `exchange_desync_closed`.

## 3. Fuentes
- Snapshot maestro solo-lectura: [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt) y [DATA_SNAPSHOT.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.json).
- Base de datos PostgreSQL (consultas `SELECT` en modo `readonly=True` sobre `trades`; timezone verificada del servidor: `America/Bogota`, UTC-5 equivalente a `America/Lima`).
- Código fuente de reconciliación y cierre:
  - [reconciliation.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/reconciliation.py#L71-L97)
  - [execution.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py#L582-L650)

## 4. Evidencia

### 4.1 Separación por modo (`demo` vs `paper` vs `real`) — Verificado
De `DATA_SNAPSHOT.txt` (sección 1), la tabla `trades` contiene **3,339 filas totales** y **1,786 cierres brutos (`side LIKE 'CLOSE%'`)**:

| Modo | Filas totales | Cierres brutos | Net PnL (USD) | Observación contable |
| :--- | :---: | :---: | :---: | :--- |
| `demo` | 1,510 | 835 | `+$1.28` | Entorno operativo activo (`task-2917`) |
| `paper` | 594 | 296 | `-$287.00` | Simulación interna histórica |
| `real` | 1,235 | 655 | `-$4,353.18` | Distorsionado por outlier `-$4,433.54` (`2026-09-01`); sin ese outlier sería `+$80.36` |
| **Total** | **3,339** | **1,786** | **`-$4,638.90`** | Mezclar modos invalida cualquier KPI |

### 4.2 Reconciliación exacta `+$68.98` vs `+$89.76` y `68` vs `75` cierres (02–03 Dic) — Verificado
En `mode='demo'` con `created_at >= '2026-12-02 00:00:00'` (hora local `America/Bogota` / `America/Lima`):
- **Universo completo (todos los símbolos):** `75` cierres brutos | `Net PnL = +$68.98`
- **Universo Top 6 (`USTECm`, `US500m`, `US30m`, `XAUUSDm`, `EURUSDm`, `EURJPYm`):** `68` cierres brutos | `Net PnL = +$89.76`
- **Símbolos fuera de Top 6 (7 cierres residuales del 02 Dic entre 06:45 y 07:27):** `Net PnL = -$20.78`

Desglose exacto de los **7 cierres no-Top 6** (`DATA_SNAPSHOT.txt`, líneas 12–18):
1. `12-02 06:45 | GBPUSDm | CLOSE_SHORT | 0.05 | -$11.70 | mt5_stop_loss`
2. `12-02 06:45 | BTCUSDTm | CLOSE_LONG | 0.08 | -$0.80 | crypto_htf_macro_invalidation_long`
3. `12-02 06:47 | BTCUSDTm | CLOSE_LONG | 0.08 | -$1.22 | crypto_htf_macro_invalidation_long`
4. `12-02 06:49 | BTCUSDTm | CLOSE_LONG | 0.09 | -$0.86 | crypto_htf_macro_invalidation_long`
5. `12-02 06:54 | BTCUSDTm | CLOSE_LONG | 0.08 | -$1.27 | crypto_htf_macro_invalidation_long`
6. `12-02 07:19 | BTCUSDTm | CLOSE_LONG | 0.11 | +$0.97 | mt5_stop_loss`
7. `12-02 07:27 | GBPUSDm | CLOSE_LONG | 0.10 | -$5.90 | exchange_desync_closed`

**Comprobación aritmética:** `+$89.76 + (-$20.78) = +$68.98` (discrepancia = `$0.00`).

### 4.3 Reconciliación exacta `67` vs `68` cierres en Top 6 (02–03 Dic) — Verificado
- El snapshot en vivo de PostgreSQL al cierre del `2026-12-03` registra **68 filas de cierre** en Top 6 (`+$89.76`), que se descomponen en **58 cierres finales + 10 cierres parciales** (`partial_tp_ladder_1` = 6, `short_partial_tp_ladder_1` = 4).
- El último cierre registrado en la ventana fue:
  - `id=3406 | 2026-12-03 22:16:43 | USTECm | CLOSE_SHORT | 0.11 | +$7.68 | short_partial_tp_ladder_1`
- **Causa exacta del 67 vs 68:** El conteo de **67** correspondía a un corte previo a las `22:16:43` del `2026-12-03` (cuando `NetPnL Top 6 = +$82.08` antes de registrarse el parcial `id=3406` de `+$7.68` en `USTECm`). No existe pérdida de registros ni duplicidad contable: es un desplazamiento temporal de corte sobre un bot activo en Demo.

### 4.4 Forense del outlier `-$4,433.54` en `exchange_desync_closed` — Verificado
De `DATA_SNAPSHOT.txt` (sección 3), el motivo `exchange_desync_closed` acumula `n=835` cierres históricos con suma total `-$4,488.03`:
- **Outlier único extremo (`pnl <= -500`):**
  - `2026-09-01 01:17:07 | mode=real | XAUUSDm | CLOSE_LONG | qty=0.01 | price=4432.982 | pnl=-$4,433.54`
- **Resto de los 834 cierres `exchange_desync_closed`:** `n=834 | sum = -$54.49` (promedio `-$0.065`/cierre).
- **Prueba física de corrupción contable (no pérdida real de mercado):** Para `0.01` lotes de `XAUUSDm` (contract size = `100 oz`, es decir `1 oz` por `0.01` lote), una pérdida real de `-$4,433.54` a precio `4,432.982` implicaría que el oro habría caído `~$4,433.54/oz` (prácticamente a precio `$0.00` desde `~$8,866/oz`, o que se imputó el nocional completo `1 × 4,432.982` como pérdida por `entry_price ≈ 0` o desincronización de precio/PNL en la reconciliación).
- En [reconciliation.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/reconciliation.py#L84-L96), cuando `exchange_position` ya no existe en MT5 y `get_position_close_summary` no devuelve `close_reason` específico, el sistema asigna `exchange_desync_closed` y delega el cálculo a `close_position_quantity`. Un registro corrupto en `mode='real'` el `2026-09-01` contaminó la suma histórica global de `real` (`-$4,353.18`).

## 5. Archivos afectados
- [reconciliation.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/reconciliation.py#L71-L97)
- [execution.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py#L615-L655)
- [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt)

## 6. Consultas realizadas
- `SHOW TIMEZONE` -> `America/Bogota` (UTC-5, idéntico a `America/Lima`).
- `SELECT count(*), sum(case when reason like '%partial%' ...), round(sum(pnl)::numeric, 2)` sobre `trades` (`mode='demo'`, `side LIKE 'CLOSE%'`, `created_at >= '2026-12-02 00:00:00'`, Top 6).
- `SELECT id, created_at, symbol, side, quantity, pnl, reason ... ORDER BY created_at DESC LIMIT 6` para verificar `id=3406`.
- Validación cruzada contra `DATA_SNAPSHOT.txt` secciones 1, 2 y 3.

## 7. Métricas

| Métrica | Valor verificado |
| :--- | :--- |
| Total filas `trades` | `3,339` (`demo`: 1,510 · `paper`: 594 · `real`: 1,235) |
| Total cierres brutos | `1,786` (`demo`: 835 · `paper`: 296 · `real`: 655) |
| Dec 02–03 Todos los símbolos (`demo`) | `75` cierres · `+$68.98` |
| Dec 02–03 Solo Top 6 (`demo`) | `68` cierres (`58` finales + `10` parciales) · `+$89.76` |
| Dec 02–03 No-Top 6 (`GBPUSDm` + `BTCUSDTm`) | `7` cierres · `-$20.78` |
| Impacto del cierre `id=3406` (67 -> 68) | `+1` cierre parcial (`USTECm`, `+$7.68`, `2026-12-03 22:16:43`) |
| `exchange_desync_closed` total histórico | `835` cierres · `-$4,488.03` |
| `exchange_desync_closed` sin outlier `<= -$500` | `834` cierres · `-$54.49` |
| Outlier `2026-09-01` (`real`, `XAUUSDm`) | `-$4,433.54` (`98.79%` del PnL negativo de `exchange_desync_closed`) |

## 8. Hallazgos

### Resultados verificados
1. **Discrepancia `+$68.98` vs `+$89.76` 100% resuelta:** Corresponde exactamente a los 7 cierres residuales de `GBPUSDm` (`-$17.60`) y `BTCUSDTm` (`-$3.18`) ocurridos el `2026-12-02` entre `06:45` y `07:27` antes de operar exclusivamente Top 6.
2. **Discrepancia `67` vs `68` 100% resuelta:** Corresponde al cierre parcial `id=3406` (`USTECm`, `2026-12-03 22:16:43`, `+$7.68`) ejecutado por el bot vivo entre el corte anterior (67) y el snapshot actual (68).
3. **Contaminación de `mode='real'` por un único registro corrupto:** El evento `-$4,433.54` del `2026-09-01` en `0.01` lotes de `XAUUSDm` es físicamente imposible como pérdida de mercado para `1 oz` de oro y explica el `98.79%` del neto de `exchange_desync_closed`.
4. **Conflación de parciales y cierres finales:** La tabla `trades` registra cada parcial (`partial_tp_ladder_1`) como una fila `CLOSE_*` independiente. Por ello `68` cierres brutos incluyen `10` piernas parciales, lo cual infla el Win Rate aparente y reduce el `AvgW` por fila si no se agrupa por posición/ticket (`order_id` de entrada).

### Hipótesis
- **Hipótesis H1 (causa técnica del `-$4,433.54`):** En la versión de septiembre 2026 del código de reconciliación, al faltar `broker_pnl` o tener `entry_price` desalineado/nulo, el cálculo fallback `(exit_price - entry_price) * qty * contract_size` habría computado `~ -4,433` USD en una sola fila sin validación de cordura (`sanity bound`). Requiere inspeccionar el `context_json` histórico de esa fila y el git history de septiembre (no presente en el commit único del repo actual).

## 9. Severidad
- **CRÍTICA (P0)** para reporting, ML y RAG: Mezclar `mode` o incluir el outlier `-$4,433.54` y parciales sin agrupar corrompe métricas de expectancy, drawdown, entrenamiento ML y decisiones de riesgo.

## 10. Limitaciones
- El repositorio local tiene un único commit inicial (`f5b6481`), por lo que no es posible auditar por `git blame` el código exacto que corría el `2026-09-01`.
- Las filas `CLOSE_*` de `trades` no tienen una columna FK `position_id` dedicada que una directamente parcial + cierre final (requiere emparejamiento por símbolo/ticket/ventana temporal).

## 11. Recomendaciones
1. **Estandarizar vistas contables (solo lectura / reporting):** Separar siempre por `mode`, filtrar universo activo (`Top 6`), y reportar tanto **cierres brutos** (filas) como **operaciones agregadas por ticket/posición** (uniendo parcial + runner).
2. **Marcar/aislar outliers corruptos en analítica:** Excluir o etiquetar en capa analítica el registro `2026-09-01 01:17:07` (`-$4,433.54`, `mode='real'`) sin borrar el historial crudo, y añadir validación de cordura (`abs(pnl) > max_notional_loss`) en `close_position_quantity` antes de persistir o alimentar callbacks adaptativos.
3. **Congelar timestamp de corte en auditorías:** Toda métrica reportada debe incluir `cutoff_ts` explícito (`America/Lima`) para eliminar ambigüedades tipo `67 vs 68`.

## 12. Experimentos pendientes
- **EXP-REC-01:** Construir una vista SQL read-only `v_trades_aggregated_by_position` que agrupe parciales + cierre final y recalcule `WR`, `PF`, `AvgW/AvgL` y `Expectancy (R)` reales por posición completa.
- **EXP-REC-02:** Verificar en `audit_events` y `trades.context_json` si existen otros registros con `abs(pnl) > 5 * initial_risk` en `demo` o `real`.

## 13. Criterios de aceptación
- `NetPnL(Todos) - NetPnL(No-Top6) == NetPnL(Top6)` con tolerancia `$0.00` en todos los reportes.
- Ningún reporte de KPIs mezcla `demo`, `paper` y `real`.
- Todo outlier de reconciliación con `|PnL|` físicamente imposible respecto a `qty * contract_size` queda marcado y aislado del pipeline de ML/RAG.
