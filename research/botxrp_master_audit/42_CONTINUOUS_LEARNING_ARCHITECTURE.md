# 42. Arquitectura de Aprendizaje Continuo Controlado (`Continuous Learning`)

**Equipos:** `continuous-learning` + `backtesting-optimization` + `risk-management` + `trading-orchestrator`  
**Fuentes base:** [16_BACKTESTING.md](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/16_BACKTESTING.md), [17_CHAMPION_CHALLENGER.md](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/17_CHAMPION_CHALLENGER.md), [18_CONTINUOUS_LEARNING.md](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/18_CONTINUOUS_LEARNING.md), [22_ROADMAP_IMPLEMENTACION.md](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/22_ROADMAP_IMPLEMENTACION.md).  
**Restricción:** Especificación arquitectónica y operativa. Ningún código operativo, configuración, base de datos ni modelo fue modificado.

---

## 1. Hallazgos Verificados y Principio Rector

1. **Brechas actuales que impiden aprendizaje continuo seguro hoy:**
   - Sin P0.1, `trades` no une `OPEN` ↔ parciales ↔ `CLOSE` por `position_id`/`parent_ticket`/`deal_id`, `max_initial_loss_usd = 0.0` desactiva el guard de outliers en `trader.py:324`, y `rag_trade_memory.json` no separa `trading_mode` (`demo`/`paper`/`real`).
   - El runtime sobrescribe `trained_threshold` (`0.57` en `forex`) con `minimum_probability = 0.35`, y los modelos v3 fueron entrenados en M1 en lugar de `zone_bos_retest` (M5/M15).
2. **Prohibición Total de Auto-Modificación en Vivo (Regla Inquebrantable):**
   - **Ningún** proceso de aprendizaje continuo, script programado, agente ni módulo RAG/ML puede modificar automáticamente `config/settings.json`, sobrescribir `data/models/*.joblib`, alterar `trading_mode` (`demo` → `real`), ni cambiar límites de riesgo, lotaje o estrategia en el bot activo.
   - Toda evolución ocurre **100% offline** y atraviesa Shadow Mode, comparación Champion vs Challenger y **aprobación humana explícita**.

---

## 2. Hipótesis de Diseño

Un ciclo **Offline-First** desacoplado del motor de ejecución (con cuarentena de datos post-P0, detección temprana de drift, validación causal sin fuga temporal, Shadow Mode aislado y promoción humana con rollback `< 2 min`) permite mejorar `zone_bos_retest` de forma acumulativa sin contaminar la memoria RAG ni introducir regresiones silenciosas en vivo.

---

## 3. Diseño Propuesto (Flujo End-to-End Offline Controlado)

```mermaid
flowchart TD
    LIVE["Bot Activo (Champion Demo)\nSolo Telemetría + Ejecución Congelada"] --> P0["1. Registro Post-P0\n(position_id, deal_id, mode, risk_usd)"]
    P0 --> VAL["2. Validación de Calidad\n(Allowlist close_reason + Match 1:1 + Limite Spread/Slippage)"]
    VAL --> ERR["3. Clasificación de Errores\n(Mercado vs Ejecución vs Desync/Outlier)"]
    ERR -->|Ejecución / Desync| QUAR["Cuarentena (Excluido de ML/RAG)"]
    ERR -->|Señal Limpia| MEM["4. Actualización Memoria RAG v3\n(Offline / Shadow, 14D-24D, TTL/Decay)"]
    ERR -->|Señal Limpia| DRIFT["5. Monitor de Drift\n(Data / Concept / Execution)"]
    DRIFT -->|Alerta + Ficha Hipótesis| TRAIN["6. Entrenamiento Candidato Offline\n(Purged CV + Embargo >= 90b + Lockbox 20%)"]
    TRAIN --> BT["7. Backtesting Causal v4 (Gate 1)\n(Exness M1/Ticks + Costes + Ablación C1-C5)"]
    BT -->|Aprobado Gate 1| SHADOW["8. Shadow Mode Aislado\n(Sin credenciales MT5, schema shadow_lab)"]
    SHADOW --> CVC["9. Champion vs Challenger\n(>= 20 sesiones / >= 60-100 trades pareados)"]
    CVC --> HUMAN["10. Human Approval Gate\n(Firma obligatoria para Demo / Real)"]
    HUMAN -->|Promoción| CANARY["Canary 10 días (0.5x riesgo)"]
    CANARY -->|Trigger Degradación| RB["11. Rollback < 2 min + fail_open"]
```

### 3.1 Etapas del Pipeline

1. **Registro Post-P0 (Prerequisito Bloqueante):**
   - Migración idempotente P0.1 con `position_id`, `parent_ticket`, `deal_id` y mapeo completo de `DEAL_REASON_*`.
   - Etiquetado obligatorio de `trading_mode` (`demo` | `paper` | `real`), `strategy_version_id`, `risk_usd` y `pnl_r_neto`.
2. **Validación de Calidad e Higiene:**
   - **Allowlist de `close_reason`:** Solo `mt5_stop_loss`, `mt5_take_profit`, `trailing_stop`, `breakeven_stop`, `structure_exit`, `profit_lock`.
   - **Integridad:** Match exacto por `entry_order_id`, `risk_usd > 0`, y guard de anomalías (`abs(pnl) > 5 * risk_usd` → cuarentena inmediata).
   - **Fricción:** Excluir de datasets de señal cualquier trade con `slippage_pct > 2 * slippage_limit_pct` o `spread_at_entry > spread_limit_pct`.
3. **Clasificación de Errores:**
   - Separar explícitamente: **(a) Fallo de señal/mercado** (va a estudio de hipótesis/RAG/ML), **(b) Fallo de ejecución** (slippage/spread extremo → va a calibración de costos/horarios), y **(c) Fallo de infraestructura/desync** (`exchange_desync_closed` → va a QA/SRE, **nunca** a RAG ni ML).
4. **Actualización de Memoria (RAG Experience v3):**
   - Ingesta offline/batch únicamente de trades limpios que pasaron validación.
   - Vector compacto `14D–24D` con escalado robusto global congelado (mediana/IQR), mapeo canónico de `zone_bos_retest_*`, backoff jerárquico (`símbolo+dirección+setup` → `familia+dirección`) y decaimiento temporal (half-life 30 días).
5. **Detección de Drift (Asíncrona, Solo Lectura):**
   - **Data Drift:** `PSI > 0.25` (aviso `0.10–0.25`) o `KS-Test p < 0.01` en 100 señales → ticket de reentrenamiento offline.
   - **Concept Drift:** `Rolling Expectancy (30 trades) < 0.0R` en 2 ventanas consecutivas, `Brier Score OOS > baseline`, o alarma `Page-Hinkley / CUSUM` → recomendar paso a `fail_open` (`C1`), **nunca reentrenar en caliente**.
   - **Execution Drift:** `slippage_pct P90 > 1.5x` límite o `exchange_desync_closed > 1%` → cuarentena automática de ingesta.
6. **Entrenamiento Candidato (Offline-First):**
   - Disparo solo mediante ficha de hipótesis pre-registrada (`research/hypotheses/`).
   - Resampling MTF estrictamente causal (`shift(1)`), `Pipeline` con scalers dentro de cada fold, **Purged K-Fold CV + Embargo `>= 90` barras**, **Test Lockbox (20% final intocable)**, calibración OOF (Platt/Sigmoid), `minimum_probability = 0.0` (prohibido sobrescribir `trained_threshold`), y ablación obligatoria **`C1`–`C5`**.
7. **Backtesting Causal v4 (Gate 1 de `16_BACKTESTING.md`):**
   - Históricos Exness M1 (12–24m) + Ticks (3–6m) con Bid/Ask real, comisión, swap, slippage estocástico y regla pesimista intravela (SL antes que TP).
   - Umbrales mínimos OOS: `n >= 150` trades/símbolo (`>= 300` portafolio), `Expectancy >= +0.15R`, `PF >= 1.30` (`>= 1.15` sin top 5%), `WFE >= 0.50`, meseta `±20%`, y Monte Carlo (`1%` riesgo) con `P95_DD <= 12%`.
8. **Shadow Mode Aislado:**
   - `ShadowExecutionAdapter` **sin credenciales MT5** ni referencia a `MetaTrader5` (`SecurityIsolationError` si intenta `order_send`).
   - Persistencia en schema `shadow_lab` (`shadow_runs`, `shadow_signals`, `shadow_positions`, `shadow_trades`), consumiendo el mismo snapshot de mercado que el Champion.
   - Duración mínima: **20 sesiones (~4 semanas)** y **`n >= 60–100` trades**; paridad Shadow vs Backtest dentro de `±25%`.
9. **Champion vs Challenger:**
   - Promoción requiere: `Exp_Chal >= Exp_Champ + 0.08R` y `>= +0.15R`, `Prob(Chal > Champ) >= 85%` (`p <= 0.10`), `PF >= 1.35`, `MaxDD <= MaxDD_Champ` y `<= 10%`, `AvgW/|AvgL| >= 1.10`, `0` excepciones.
   - Rechazo automático si `Exp_Chal < +0.05R` tras `n >= 40` trades, `PF < 1.10`, o kill-switch `MaxDD > 15%`.
10. **Aprobación Humana Obligatoria (`Human Approval Gate`):**
    - **`Shadow -> Champion Demo`:** Reporte comparativo firmado por operador humano (curva de equity, peores 5 trades, slippage, desglose por símbolo/sesión).
    - **`Champion Demo -> Real`:** Mínimo **60 días calendario** y **`n >= 150` trades limpios en Demo** con código congelado, `0` desyncs, verificación de capital mínimo y **autorización explícita por escrito del usuario**.
11. **Canary, Model TTL y Rollback (`< 2 min`):**
    - Nuevo Champion en Demo inicia en **Canary 10 días a `0.5x` riesgo**.
    - **Rollback automático/inmediato** si: `DD >= 8%` (Canary) o `>= 12%` (normal), racha de pérdidas `> P99` Monte Carlo, slippage real `> 2.0x` shadow en 10 trades, `exchange_desync_closed > 0.5R`, o `Rolling 30 trades < -0.10R`.
    - Procedimiento: `execution_enabled = false` (mantener gestión de salidas), `git checkout <prev_champion_tag>`, registro en `audit_events`.
    - **Model TTL:** Si un artefacto supera `expires_at_utc` (máx. 60 días) sin revalidación offline, degrada automáticamente a `fail_open = True` (`C1`).

---

## 4. Implementación Experimental y Resultados Reproducibles

- **Estado de la arquitectura completa:** **`NO EVALUADO / BLOQUEADO`** en ejecución end-to-end hasta completar:
  1. **P0.1** (trazabilidad `position_id`/`parent_ticket`/`deal_id` y cuarentena de outliers).
  2. **P2.2** (motor de backtesting causal v4 y reentrenamiento ML v4).
  3. **P3.4** (monitor offline de Drift).
  4. **P4.1–P4.2** (`ShadowExecutionAdapter` y schema `shadow_lab`).
- **Único componente con evidencia reproducible previa:** Replay causal de memoria RAG (`C0` vs `C2` sobre `n = 68` ZBR en [41_AI_ABLATION_RESULTS.md](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/41_AI_ABLATION_RESULTS.md)), donde `RAG_v3_24D` obtuvo `+1.72R` frente a `+1.56R` de `C0`.

---

## 5. Limitaciones y Trabajo Pendiente

- **Limitaciones:** Mientras no exista P0.1 ni backtester causal v4, cualquier reentrenamiento automático o actualización ciega de RAG corre riesgo de aprender sobre `exchange_desync_closed` o sesgo look-ahead M1.
- **Trabajo pendiente inmediato:**
  1. Implementar P0.1 en DB y ejecución (`22_ROADMAP_IMPLEMENTACION.md`).
  2. Construir el backtester causal v4 (`16_BACKTESTING.md`) y correr la ablación `C1`–`C5` (`41_AI_ABLATION_RESULTS.md`).
  3. Implementar el monitor offline de Drift (P3.4) y el laboratorio Shadow (`shadow_lab`, P4.1) antes de habilitar cualquier Challenger.
