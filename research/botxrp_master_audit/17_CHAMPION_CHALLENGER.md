# 17. Arquitectura Champion vs. Challenger en Laboratorio Aislado (BOTXRP)

**Equipo:** `quant-trading` + `backtesting-optimization` + `market-regime-analysis`  
**Objetivo:** Diseñar un laboratorio seguro donde el **Champion** opere en cuenta **Demo** y uno o más **Challengers** corran en **Shadow Mode** (sin enviar órdenes reales ni demo al broker), con versionado estricto, promoción estadística, rollback inmediato y aprobación humana obligatoria.

---

## 1. Principio de Aislamiento Absoluto

El problema operativo más grave al iterar bots de trading es modificar parámetros en caliente sobre la instancia activa (contaminando la muestra y destruyendo trazabilidad). La arquitectura debe garantizar **cero interferencia** entre Champion y Challenger:

```mermaid
flowchart LR
    MT5["Feed MT5 en Vivo (Ticks / OHLCV / Spread)"] --> BUS["Event Bus Solo-Lectura (Market Snapshot)"]
    BUS --> CHAMP["Champion Engine (Demo MT5)\nEjecución Real en Demo"]
    BUS --> CHAL1["Challenger A (Shadow Mode)\nVirtual Execution Engine"]
    BUS --> CHAL2["Challenger B (Shadow Mode)\nVirtual Execution Engine"]
    CHAMP --> DB_C["PostgreSQL: schema champion / trading_mode='demo'"]
    CHAL1 --> DB_S["PostgreSQL: schema shadow_lab (shadow_signals, shadow_trades)"]
    CHAL2 --> DB_S
    DB_C --> EVAL["Comparador Estadístico + Drift Monitor"]
    DB_S --> EVAL
    EVAL --> GATE["Human Approval Gate (Promoción / Rechazo / Rollback)"]
```

### Reglas de Aislamiento
1. **Puerto de Ejecución Bloqueado en Shadow:** Los Challengers reciben un `ShadowExecutionAdapter` que **no posee credenciales MT5 ni referencia al cliente `MetaTrader5`**. Cualquier intento de invocar `order_send` lanza `SecurityIsolationError`.
2. **Mismo Feed, Mismo Timestamp:** Champion y Challengers consumen exactamente el mismo snapshot de mercado (`bid`, `ask`, `spread`, `m1/m5/m15/h1`) para eliminar sesgo temporal en la comparación pareada.
3. **Estado y Persistencia Separados:**
   - Champion escribe en las tablas actuales (`trades`, `positions`, `account_snapshots`) con `strategy_version_id`.
   - Challengers escriben en tablas aisladas (`shadow_runs`, `shadow_signals`, `shadow_positions`, `shadow_trades`, `shadow_equity_curve`), sin tocar el balance ni el circuit breaker del Champion.
4. **Simulación de Fricción en Shadow:** El `ShadowExecutionAdapter` ejecuta entradas/salidas al `Ask`/`Bid` vivo del siguiente tick (latencia simulada `250–500ms`) + slippage calibrado contra el slippage empírico medido en los fills del Champion en Demo.

---

## 2. Versionado y Trazabilidad de Estrategias

Cada variante (Champion o Challenger) es un artefacto inmutable identificado por:
- **`strategy_id`:** ej. `zbr_v1.0_champion`, `zbr_v2.0_h1ema_rmult`, `orb_v1.0_london_ny`.
- **Manifiesto de versión (`research/registry/<strategy_id>.json`):**
  - `git_commit`: SHA exacto del código.
  - `config_hash`: SHA-256 del bloque de parámetros del candidato.
  - `backtest_report_id`: vínculo obligatorio al reporte OOS que superó Gate 1 (`16_BACKTESTING.md`).
  - `universe`: lista cerrada de símbolos permitidos y horarios bloqueados.
  - `status`: `DRAFT | BACKTEST_PASSED | SHADOW_ACTIVE | READY_FOR_PROMOTION | CHAMPION_DEMO | RETIRED | ROLLED_BACK`.
- **Etiquetado en órdenes MT5 (Champion):** Incluir código de versión corto en `comment` (ej. `NEXUS_v1.0`) para reconciliación 1:1 con `audit_events` y evitar desyncs (`exchange_desync_closed`).

---

## 3. Ciclo de Vida y Criterios de Promoción / Rechazo

### Fase 1: Gate de Backtest (Offline)
- Cumple todos los umbrales de [16_BACKTESTING.md](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/16_BACKTESTING.md) (`n >= 150/símbolo`, `Exp >= +0.15R`, `PF >= 1.30`, `WFE >= 0.50`, `P95_DD <= 12%`).

### Fase 2: Shadow Mode en Vivo (Evaluación Pareada contra Champion)
- **Duración mínima:** **20 sesiones operativas completas (~4 semanas)** Y un mínimo de **`n >= 60` trades cerrados** por Challenger (al menos 15 por símbolo activo).
- **Auditoría de Paridad (Shadow vs. Backtest):** La diferencia entre la Expectancy de Shadow y el Backtest OOS reciente no debe exceder `±25%` (detecta bugs de look-ahead o slippage subestimado).

### Matriz de Decisión: Promoción vs. Rechazo

| Criterio | Umbral de **Promoción** (Challenger -> Champion Demo) | Umbral de **Rechazo Automático** |
| :--- | :--- | :--- |
| **Expectancy Neta (R)** | `Exp_Challenger >= Exp_Champion + 0.08R` **y** `Exp_Challenger >= +0.15R` | `Exp_Challenger < +0.05R` tras `n >= 40` trades |
| **Significancia Estadística** | Bootstrap pareado (o Mann-Whitney / t-test de diferencia de R): `p-value <= 0.10` (o `Prob(Chal > Champ) >= 85%`) | `Prob(Chal > Champ) < 40%` al cierre de ventana |
| **Profit Factor** | `PF >= 1.35` (y superior al Champion) | `PF < 1.10` |
| **Drawdown Máximo** | `MaxDD_Challenger <= MaxDD_Champion` y `<= 10%` | `MaxDD_Challenger > 15%` en cualquier momento (kill-switch de shadow) |
| **Payoff Symmetry (`AvgW/|AvgL|`)** | `>= 1.10` (evita estrategias dependientes de WR frágil) | `< 0.70` |
| **Estabilidad Operativa** | 0 excepciones no manejadas, 0 señales duplicadas, latencia de evaluación `< 500ms` | Errores críticos o divergencia de datos `> 2%` |

---

## 4. Rollback Inmediato y Circuit Breakers del Nuevo Champion

Una vez promovido un Challenger a Champion en Demo (y en el futuro, si el usuario autoriza capital Real):
- **Periodo de Carencia / Observación (Canary 10 días):** Opera con `0.5x` del riesgo objetivo (`0.5%` en vez de `1.0%`).
- **Disparadores Automáticos de Rollback (Revertir a versión anterior congelada):**
  1. `Drawdown` desde pico `>= 8%` (en Canary) o `>= 12%` (en régimen normal).
  2. Racha de pérdidas consecutivas supera el `P99` del Monte Carlo del backtest (ej. `>= 7` pérdidas seguidas).
  3. Desviación de ejecución: slippage real promedio supera `> 2.0x` el modelado en shadow durante 10 trades consecutivos, o aparece cualquier `exchange_desync_closed` con impacto `> 0.5R`.
  4. Degradación de Expectancy móvil (`rolling 30 trades < -0.10R`).
- **Procedimiento de Rollback (< 2 minutos):**
  1. Pausar nuevas entradas (`execution_enabled = false`), mantener gestión de salidas activas hasta cierre limpio.
  2. Restaurar `settings.json` + tag Git del Champion previo (`git checkout <prev_champion_tag>`).
  3. Registrar incidente y post-mortem en `audit_events` y `research/registry/`.

---

## 5. Gobernanza y Aprobación Humana Obligatoria

Ninguna promoción ni cambio de modo (`demo -> real`) puede ejecutarse automáticamente:
1. **Promoción `Shadow -> Champion Demo`:** Requiere reporte comparativo firmado por el operador humano (revisión de curva de equity, desglose por símbolo/sesión, peores 5 trades y métricas de slippage).
2. **Promoción `Champion Demo -> Real`:** Requiere **mínimo 60 días calendario y `n >= 150` trades limpios en Demo** con el mismo código congelado, 0 incidentes de desync, verificación de capital mínimo para el riesgo objetivo (ver `DATA_SNAPSHOT.txt` sección 8) y **autorización explícita por escrito del usuario**.
