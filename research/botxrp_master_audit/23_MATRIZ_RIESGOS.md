# 23 — Matriz de Riesgos (BOTXRP)

- **Especialistas responsables:** `risk-management` + `qa-sre` + `trading-orchestrator`

| ID | Riesgo | Categoría | Probabilidad | Impacto | Evidencia Verificada | Mitigación Concreta |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| **R1** | Pérdida acelerada por sobre-riesgo en cuenta `$50–$200` (forzar `$50/sesión` o usar `12.5%/trade` como en Demo) | Financiero | Muy Alta | Crítico (Ruina) | `DATA_SNAPSHOT.txt`: 3 SL en Demo = `-37.5%`; `$50/sesión` en `$200` exige `41.7%/trade`. | Riesgo fijo `1%–2%`, límite diario `-6%`, cuenta Standard Cent para `$50–$100`, prohibición de metas diarias forzadas. |
| **R2** | Incompatibilidad de `XAUUSDm` en Standard `$200` | Financiero | Alta | Alto | Incluso `0.01` lot arriesga `$9.18–$13.67` (`4.6%–6.8%` de `$200`). | Desactivar `XAUUSDm` en cuenta Standard `< $500` o usar Exness Standard Cent. |
| **R3** | Doble exposición correlacionada en Euro (`EURUSDm` + `EURJPYm`) | Portafolio | Alta | Alto | `12-03 10:47–11:05`: `-$47.02` en 18 min; `risk.py` carece de `EUR_EXPOSURE`. | Agregar bucket `EUR_EXPOSURE` con `max_unprotected_per_bucket: 1`. |
| **R4** | Fallo silencioso de BE tras cierre parcial 50% | Ejecución | Media | Alto | `12-03` `EURJPYm` (`-$6.12` neto) y `EURUSDm` (`-$4.55` neto) tras parciales de `+$17–$19`. | Reintento persistente de `modify_position_stops` en cada ciclo + cooldown `15 min`. |
| **R5** | Sangrado continuo de `m5_short` contratendencia | Estrategia | Alta | Alto | `20` trades `m5_short` = `-5.32R` (`-$96.50`); `H1 EMA20` solo en `EURUSDm`. | Extender `_h1_ema20_bias` a todos los símbolos y vetar `m5_short` en chop/tendencia alcista. |
| **R6** | Microcorte MT5 `-6 Authorization failed` + thundering herd de 20 hilos | Infraestructura | Media | Medio | `logs/bot.log` `12-03 20:52:01`: 62 errores en 1.83s. | Incluir `-6` en reconexión IPC con backoff compartido y no levantar 14 workers apagados. |
| **R7** | Corrupción de métricas / RAG por outliers `exchange_desync_closed` | Datos / ML | Media | Alto | `2026-09-01` `XAUUSDm`: `-$4,433.54` distorsionó toda la estadística histórica. | Sanity check `abs(pnl) > 5 * risk_usd`, trazabilidad `position_id` y clasificación de todos los `DEAL_REASON_*`. |
| **R8** | Sobreajuste al optimizar sobre muestra pequeña (`n=68` en 48h) | Estadístico | Alta | Alto | `DEC02_DEC03_ZBR` solo tiene `n=6..16` por símbolo. | Backtest Walk-Forward (`12–24` meses, `n >= 150/símbolo`) + Shadow Mode antes de promover a Real. |
| **R9** | Caída silenciosa del bot tras reinicio del SO/servidor | Operativo | Alta | Medio | `logs/watchdog.log` no existe; el bot se detuvo en la madrugada del `03 Dic`. | Programar `bot_watchdog.ps1` en Windows con chequeo `/health/live` + alerta Telegram. |
| **R10** | Credenciales / `web.access_token` en claro en `config/settings.json` | Seguridad | Baja | Medio | Verificado en `01_AUDITORIA_GENERAL.md`. | Migrar `web.access_token` a variable de entorno en `.env`. |
