# 22 — Roadmap Priorizado de Implementación (P0 a P4)

- **Especialista responsable:** `trading-orchestrator`
- **Estado:** Propuesta para aprobación humana. **Ningún cambio ha sido aplicado al bot activo.**

---

## P0 — Crítica (Integridad de Datos, Protección de Capital y Ejecución)

### P0.1 — Trazabilidad relacional (`position_id`, `parent_ticket`, `deal_id`) + clasificación MT5 + filtro de outliers
- **Problema:** `trades` no une `OPEN` ↔ parciales ↔ `CLOSE`; `exchange_desync_closed` mezcló 1 outlier de `-$4,433.54` y cierres manuales.
- **Causa:** `db_schema.py:147-160`, `execution.py:717-732`, `exchange_client.py:715-723`.
- **Evidencia:** `02_RECONCILIACION_DATOS.md`, `19_INFRAESTRUCTURA_QA.md`.
- **Solución:** Migración idempotente con `position_id`/`parent_ticket`/`deal_id`; mapear todos los `DEAL_REASON_*`; sanity check `abs(pnl) > 5 * risk_usd` para cuarentena de datos.
- **Impacto / Complejidad / Riesgo:** Alto / Media / Bajo.
- **Criterio de aceptación:** `100%` de parciales consolidables por SQL exacto; `0` outliers corruptos en RAG/métricas.
- **Rollback:** Revertir commit; columnas nuevas son nullable y compatibles hacia atrás.

### P0.2 — Resiliencia MT5 IPC (`-6 Authorization failed`) + desactivar 14 workers ociosos
- **Problema:** 62 errores `-6` en 1.83s por thundering herd de 20 hilos (14 de símbolos apagados).
- **Causa:** `exchange_client.py:18,393-398` omite `-6`; `main.py:148-153` levanta workers para símbolos con `execution_enabled: false`.
- **Solución:** Añadir `-6` a `IPC_ERROR_CODES` con backoff compartido; no instanciar workers sin `execution_enabled: true` (salvo posición abierta).
- **Impacto / Complejidad / Riesgo:** Alto / Baja / Bajo.
- **Criterio de aceptación:** Solo 4–6 workers activos; reconexión limpia con `<= 1` reintento coordinado por corte.
- **Rollback:** Revertir 2 archivos (`main.py`, `exchange_client.py`).

### P0.3 — Bucket `EUR_EXPOSURE`, bug de conversión JPY y BE persistente tras parcial
- **Problema:** Cluster `EURJPYm + EURUSDm` perdió `-$47.02` en 18 min; 2 runners tras parcial perdieron `-$23`; `risk.py:185-188` divide cruces JPY por su propio precio si falta `tick_value`.
- **Solución:** Agregar `EUR_EXPOSURE: ("EURUSDm", "EURJPYm")` en `risk.py`; corregir fallback JPY; reintento obligatorio de `modify_position_stops` en cada ciclo si `ladder_step > 0 and not breakeven_armed`; activar `reentry_cooldown_minutes: 15`.
- **Impacto / Complejidad / Riesgo:** Muy Alto / Baja / Bajo.
- **Criterio de aceptación:** `0` clusters EUR simultáneos; `0` runners cerrados en `-1R` tras parcial en `>= 50` parciales.
- **Rollback:** Revertir `risk.py`, `position_evaluator.py`, `settings.json`.

---

## P1 — Alta (Optimización de Estrategias, Entradas, Salidas y Sesiones)

### P1.1 — Filtro `H1 EMA20` global + veto de `m5_short` en tendencia alcista y chop
- **Problema:** `m5_short` perdió `-5.32R` (`-$96.50`), concentrado en símbolos sin `_h1_ema20_bias`.
- **Causa:** `zone_bos_retest.py:287` limita `_h1_ema20_bias` solo a `EURUSDm`.
- **Solución:** Aplicar `_h1_ema20_bias(h1)` a todos los mercados y vetar `m5_short` en `STRONG_TREND_BULLISH` / `RANGING_CHOP`.
- **Impacto / Complejidad / Riesgo:** Muy Alto (`+5R` potenciales) / Baja / Bajo.
- **Criterio de aceptación:** Backtest OOS (`>= 150` trades) + Demo (`>= 40` trades): SHORTs `>= 0.0R`, PF global `>= 1.45`.
- **Rollback:** Restaurar línea 287 en `zone_bos_retest.py`.

### P1.2 — Migrar BE, Parcial 50% y Trailing a múltiplos `R` + Podar a 4 mercados core + Horarios por símbolo
- **Problema:** `US500m`/`US30m` pierden por BE en `+0.25R`; `XAUUSDm` pierde `-$52.66` de noche; `EURJPYm` pierde `-$23.36` tarde/noche.
- **Solución:** BE en `+1.0R`, parcial 50% en `+1.0R`, trailing desde `+1.5R`; desactivar experimentalmente `US500m` y `US30m` en Demo (probarlos en Shadow); restringir `XAUUSDm` y `EURJPYm` a Mañana Lima (`05:00–11:59`), mantener `USTECm` en Mañana + Noche.
- **Impacto / Complejidad / Riesgo:** Muy Alto / Media / Bajo.
- **Criterio de aceptación:** `AvgW / |AvgL| >= 1.10`, `MaxDD` nocturno reducido `>= 50%`, `PF >= 1.45`.
- **Rollback:** Restaurar overrides en `config/settings.json`.

### P1.3 — Perfiles `SMALL_ACCOUNT_50/100/200` (Standard vs Cent) + ajuste de `settings_real_profile.json`
- **Problema:** Perfil Real actual (`3%`, `min_lot=0.02`, `profit_lock=$45`) bloquea o sobre-arriesga cuentas de `$200`.
- **Solución:** Actualizar `settings_real_profile.json` a `2.0%` (`$4/trade`), `min_trade_volume_lots: 0.01`, `circuit_breaker_daily_loss_usd: 12.0`, `max_simultaneous_positions: 3`, `second_position_requires_protected: true`, y deshabilitar `XAUUSDm` en Standard (habilitar solo en perfil Cent).
- **Criterio de aceptación:** `0%` rechazos en los 5 símbolos compatibles y `P95_DD <= 12.8%` en Monte Carlo.

---

## P2 — Alta (RAG v3, ML v3 y Backtesting Profesional)

### P2.1 — Reparar RAG v2 → RAG v3 (Híbrido Jerárquico 14–16D)
- **Problema:** `0/68` matches accionables en `zone_bos_retest*`.
- **Solución:** Registrar `zone_bos_retest*` en `canonical_setup_name()`; reemplazar z-score local 69D por 14–16 features compactas con escalado global robusto; regla de bloqueo si `n_eff >= 6` y `avg_r <= -0.20`.
- **Criterio de aceptación:** Replay causal sobre `m5_short` debe vetar `>= 40%` de pérdidas sin reducir ganancia de LONGs `> 10%`.

### P2.2 — Motor de Backtesting Causal + Re-entrenamiento ML v3 sobre `zone_bos_retest`
- **Problema:** 4/6 modelos ML desaprobados; Forex degradado por `minimum_probability: 0.35`; entrenados en M1 (no ZBR).
- **Solución:** Fijar `minimum_probability: 0.0`; extender `train_entry_quality_model.py` con eventos causales ZBR (M5/M15), Purged CV + Embargo `>= 90` barras, comparar Logistic Regression vs CatBoost/HGB y ejecutar ablación **C1 vs C2 vs C3 vs C4**.
- **Criterio de aceptación:** Mejora verificada de `expectancy_r` y `AUC > 0.52` en validación y holdout sellado (`20%`).

---

## P3 — Media (Infraestructura QA, Watchdog, Dashboard y Aprendizaje Continuo)

- **P3.1:** Aislar los 9 tests legacy de `config/settings.json` vivo → **100% pytest PASS** (`225/225`).
- **P3.2:** Programar `scripts/bot_watchdog.ps1` en Windows consultando `/health/live` + `/health/ready` y retirar `watchdog.py` legacy.
- **P3.3:** Activar `ExperimentsTable.tsx` + 6 paneles faltantes en Dashboard `:8082` (PnL por sesión, Open Risk, Correlación, RAG/ML, Alertas MT5).
- **P3.4:** Implementar monitoreo offline de Data/Concept Drift (`continuous-learning`) sin auto-modificación.

---

## P4 — Experimental (Shadow Lab / Champion vs Challenger)

- **P4.1:** Desplegar `ShadowExecutionAdapter` + schema `shadow_lab` sin credenciales MT5.
- **P4.2:** Evaluar 3 Challengers minimalistas (`ZBR-Clean`, `HTF-Pullback-EMA20`, `Session-ORB-ATR`) y re-evaluar `US500m`/`US30m` en Shadow por `>= 20` sesiones / `>= 60` trades antes de cualquier promoción.
