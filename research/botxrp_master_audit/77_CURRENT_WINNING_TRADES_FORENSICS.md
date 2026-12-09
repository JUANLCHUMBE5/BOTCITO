# 77 — Forense de las 8 Operaciones Ganadoras Actuales (BOTXRP)

**Fecha de auditoría:** 2026-12-04 (UTC / America/Lima)  
**Fuentes verificadas (solo lectura):**
- `research/botxrp_master_audit/snapshots/20261204_0105/mt5_snapshot.json`
- `research/botxrp_master_audit/snapshots/20261204_0105/pg_snapshot.json`
- `research/botxrp_master_audit/snapshots/20261204_0105/bot_log_window.txt`
- `logs/bot.log` (líneas 12390–13061)
- `backups/pre_p0_20261204/postgres_backup.json` y `backups/pre_p0_20261204/settings.json`
- `research/botxrp_master_audit/55_DEMO_DEPLOYMENT_AND_RESTART_REPORT.md`

---

## 1. Identificación Exacta de la Versión del Bot y Causalidad del Cierre

### 1.1 Versión que abrió y gestionó las 8 posiciones
- **Instancia:** **`task-2917` (versión pre-P0)** en modo `demo` (`trading_mode: "demo"`, `strategy_mode: "zone_bos_retest"`, `experiment.enabled: false`).
- **Evidencia en logs y configuración:**
  - En `logs/bot.log` (líneas `12482–12501`), `task-2917` ejecutaba **20 workers simultáneos** (`USDJPYm` hasta `AMDm`) sin tope de `0.04` lotes (`max_trade_volume_lots: 0.04` aún no estaba integrado) y sin bucket `EUR_EXPOSURE`.
  - Todas las **8 aperturas** (`2026-12-03 18:55:22` a `2026-12-04 00:35:27` Lima / `2026-12-03 23:55:22` a `2026-12-04 05:35:27` UTC), los **5 cierres parciales** (`reason=3`, `DEAL_REASON_EXPERT`) y las **6 actualizaciones de Trailing Stop / Break-Even** (`logs/bot.log` líneas `12970, 12973, 12983, 13020, 13022, 13028`) fueron ejecutados por `task-2917` antes de su detención limpia a las `00:59:42` Lima (`05:59:42` UTC).

### 1.2 Hora exacta de cierre y ausencia de relación causal con el reinicio P0 (`task-3473`)
- **Reinicio P0 (`task-3473`):** inició a las **`2026-12-04 01:00:33` Lima (`06:00:33` UTC)** con **6 workers activos** (`EURUSDm`, `EURJPYm`, `XAUUSDm`, `USTECm`, `US30m`, `US500m`, `logs/bot.log` líneas `13038–13043`).
- **Cierre simultáneo de las 8 posiciones:** ocurrió a las **`2026-12-04 06:01:15` UTC (`01:01:15` Lima)** — **42 segundos después** del arranque de `task-3473` — con **`DEAL_REASON=0` (`DEAL_REASON_CLIENT`)** en los 8 deals de salida (`630755811` a `630755818`), registrados en PostgreSQL como `reason="mt5_manual_client_close"`.
- **Conclusión causal:** El reinicio a P0 (`task-3473`) **NO causó** el cierre de las posiciones; las 8 órdenes fueron cerradas manualmente desde cliente (**Exness Web Terminal** / terminal cliente) a las `06:01:15 UTC`, y `task-3473` simplemente las reconcilió en PostgreSQL y RAG Memory (`569..576`) entre `01:01:16` y `01:01:25` Lima.

---

## 2. Reconciliación Contable al Centavo (`$205.19 -> $301.08`)

| Ticket Posición | Símbolo | Lote Inicial | Parciales Previos (`reason=3`) | Cierre Final `06:01:15 UTC` (`reason=0`) | PnL Neto Total (USD) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `791909859` | `EURUSDm` | `0.14` | `$0.00` | `$5.74` (`0.14` @ `1.08095`) | **`+$5.74`** |
| `791935543` | `US30m` | `0.12` | `$7.90` (`0.06` @ `51000.7`) | `$14.20` (`0.06` @ `50895.7`) | **`+$22.10`** |
| `791943842` | `EURJPYm` | `0.12` | `$0.00` | `$15.53` (`0.12` @ `173.691`) | **`+$15.53`** |
| `792273459` | `US30m` | `0.11` | `$6.39` (`0.05` @ `50945.7`) | `$10.66` (`0.06` @ `50895.7`) | **`+$17.05`** |
| `792352301` | `USTECm` | `0.22` | `$7.68` (`0.11` @ `27153.76`) | `$32.05` (`0.11` @ `26932.25`) | **`+$39.73`** |
| `792373436` | `US500m` | `0.85` | `$7.83` (`0.42` @ `7320.3`) | `$9.95` (`0.43` @ `7315.8`) | **`+$17.78`** |
| `792639936` | `USTECm` | `0.10` | `$3.41` (`0.05` @ `26919.25`) | `$2.76` (`0.05` @ `26932.25`) | **`+$6.17`** |
| `792643191` | `EURJPYm` | `0.12` | `$0.00` | `$5.00` (`0.12` @ `173.691`) | **`+$5.00`** |
| **TOTAL (8/8)** | **5 mercados** | — | **`+$33.21`** | **`+$95.89`** | **`+$129.10`** |

- **Balance pre-cierre (`00:58:49` Lima):** `$205.19`  
- **Cierres finales `06:01:15 UTC` (`reason=0`):** `+$95.89`  
- **Balance post-cierre (`mt5_snapshot.json`):** `$205.19 + $95.89 = $301.08` (exacto al centavo; `commission=0.00`, `swap=0.00`).  
- **Nota:** Los `+$33.21` de parciales previos (`reason=3`) ya estaban realizados dentro del balance `$205.19` antes del reinicio; la suma de parciales (`$33.21`) + cierres finales (`$95.89`) totaliza **`+$129.10` netos** atribuidos a estas 8 posiciones.

---

## 3. Reconstrucción Forense Individual (30 Preguntas por Operación)

> **Nota metodológica:** Para MFE/MAE se usaron barras `M5` reales de MT5 (solo lectura). `favorable_peak_pnl_usd` en PostgreSQL registra el pico flotante del **lote remanente** tras parciales; por ello se reportan tanto `MFE_R` (en múltiplos de riesgo inicial `R`) como `Peak PG (remanente)` y `Giveback` sobre dicho remanente. Los campos no persistidos en logs/DB se marcan explícitamente como **"No disponible"**.

### 3.1 `791909859` — `EURUSDm` SHORT (`+$5.74`, `0.24R`)
1. **Oportunidad:** Continuación bajista en zona de resistencia `1.0818` durante sesión `TOKYO_SYDNEY_SESSION`.
2. **Señal:** `SHORT` (`zone_bos_retest_m5_short`).
3. **Entrada (UTC / Lima / Precio):** `2026-12-03 23:55:22 UTC` / `18:55:22 Lima` / `1.08136` (deal `630030152`).
4. **Estrategia:** `zone_bos_retest` (`experiment.enabled=false`).
5. **Timeframes:** Ejecución en `M5` con contexto `M15/H1/H4` (evaluación multi-TF interna).
6. **Estructura / Régimen:** `STRONG_TREND_BEARISH`.
7. **BOS / Retest:** `Zona 1.0818 -> BOS bajista M5 (< 1.0814) -> retroceso + confirmación 1:3`.
8. **Zona:** `1.0818` (resistencia/oferta M5).
9. **Score:** `84.0`.
10. **Filtros técnicos al ingreso:** `RSI=40.91`, `MACD=-0.0000615`, `ATR%=0.00443%`, `volume_ratio=0.532`.
11. **RAG:** `historical_return=0.0`, `historical_positive_ratio=0.5` (sin sesgo histórico activo; trade registrado en RAG post-cierre como #573).
12. **ML:** `ml_probability=0.4324`, `ml_threshold=0.35`, `ml_approved=true`, `ml_veto_overridden=false`.
13. **Macro:** `macro_aligned=1`.
14. **Spread / Slippage:** `spread_pct=0.00555%`, `slippage_pct=0.00185%`.
15. **Lotaje:** `0.14` lotes (`margin_used=$7.57`, `leverage=1999.87x`).
16. **SL inicial / SL final / TP:** `1.08308016` / `1.0830802` / `1.0761396`.
17. **Riesgo inicial (USD / distancia):** `$24.08` (`risk_budget=$25.00`, distancia `0.00172` = `17.2` pips).
18. **Break-Even (BE):** `breakeven_armed=0` (no alcanzó umbral de activación BE).
19. **Parciales:** `0` (`ladder_step=0`, `$0.00`).
20. **Trailing Stop:** No activado.
21. **MFE (precio / R):** `1.08036` (`0.581R`).
22. **MAE (precio / R):** `1.08173` (`0.215R`).
23. **Peak flotante PG:** `$13.02` a las `2026-12-04T00:50:17 UTC`.
24. **Giveback:** `$7.28` (`55.9%` respecto al pico `$13.02`, por rebote antes del cierre manual).
25. **Eficiencia de captura (vs MFE):** `41.0%`.
26. **Duración:** `365.88` min (`6h 05m 53s`).
27. **Cierre (UTC / Precio / Motivo):** `2026-12-04 06:01:15 UTC` / `1.08095` / `DEAL_REASON=0` (`mt5_manual_client_close`).
28. **Resultado neto:** `+$5.74` (`+0.238R`).
29. **Costos (swap/comisión):** `$0.00` / `$0.00`.
30. **Campos no disponibles en logs/DB:** `feature_names` exactos del vector 69D en `context_json` (solo valores numéricos) -> No disponible en `context_json`.

### 3.2 `791935543` — `US30m` SHORT (`+$22.10`, `0.90R`)
1. **Oportunidad:** Rechazo en zona `51135.5` tras apertura de futuros overnight.
2. **Señal:** `SHORT` (`zone_bos_retest_m5_short`).
3. **Entrada:** `2026-12-04 00:10:24 UTC` / `19:10:24 Lima` / `51132.3` (deal `630054080`).
4. **Estrategia:** `zone_bos_retest`.
5. **Timeframes:** `M5` (contexto multi-TF).
6. **Estructura / Régimen:** `tendencia_alcista` (`AFTER_HOURS_FUTURES`) — entrada contraria a la etiqueta de régimen de corto plazo.
7. **BOS / Retest:** `Zona 51135.5000 -> BOS bajista M5 (< 51136.4000) -> retroceso + confirmación 1:3`.
8. **Zona:** `51135.5000`.
9. **Score:** `84.0`.
10. **Filtros técnicos:** `RSI=43.90`, `MACD=-6.177`, `ATR%=0.0185%`, `volume_ratio=0.744`.
11. **RAG:** `historical_return=0.0`, `historical_positive_ratio=0.5`.
12. **ML:** `ml_probability=No disponible (null)` (modelo ML no aplica veto probabilístico en índices), `ml_approved=true`.
13. **Macro:** `macro_aligned=0`.
14. **Spread / Slippage:** `spread_pct=0.00254%`, `slippage_pct=0.01350%`.
15. **Lotaje:** `0.12` lotes (`margin_used=$3.07`, `leverage=1998.66x`).
16. **SL inicial / SL final / TP:** `51336.8292` / `51129.336` (BE armado) / `50511.895`.
17. **Riesgo inicial:** `$24.54` (`risk_budget=$25.00`, distancia `204.53` pts).
18. **Break-Even:** `breakeven_armed=1` (SL movido a `51129.3` a las `02:39:14 UTC` / `21:39:14 Lima`).
19. **Parciales:** `1` (`ladder_step=1`): `0.06` lotes @ `51000.7` a las `02:58:37 UTC` = **`+$7.90`**.
20. **Trailing Stop:** Actualizado a `51129.3` (`logs/bot.log:12970`).
21. **MFE:** `50879.4` (`1.236R`).
22. **MAE:** `51194.3` (`0.303R`).
23. **Peak flotante PG (remanente `0.06`):** `$15.91` (`02:58:37 UTC`).
24. **Giveback:** `$0.00` sobre el cierre total combinado (`$22.10 > $15.91` del remanente; precio final `50895.7` cerca del mínimo `50879.4`).
25. **Eficiencia de captura:** `72.8%`.
26. **Duración:** `350.85` min (`5h 50m 51s`).
27. **Cierre final:** `2026-12-04 06:01:15 UTC` / `50895.7` (`0.06` lotes) / `DEAL_REASON=0`.
28. **Resultado neto:** `+$22.10` (`+$7.90` parcial + `+$14.20` final = `+0.900R`).
29. **Costos:** `$0.00` / `$0.00`.
30. **No disponible:** `ml_probability` (`null` en DB para índices).

### 3.3 `791943842` — `EURJPYm` SHORT (`+$15.53`, `0.69R`)
1. **Oportunidad:** Rechazo en número redondo institucional `174.0000` en `TOKYO_SYDNEY_SESSION`.
2. **Señal:** `SHORT` (`zone_bos_retest_m5_short`).
3. **Entrada:** `2026-12-04 00:15:18 UTC` / `19:15:18 Lima` / `173.899` (deal `630061874`).
4. **Estrategia:** `zone_bos_retest`.
5. **Timeframes:** `M5` (contexto multi-TF).
6. **Estructura / Régimen:** `RANGING_CHOP` (`TOKYO_SYDNEY_SESSION`).
7. **BOS / Retest:** `Zona 174.0000 -> BOS bajista M5 (< 173.9820) -> retroceso + confirmación 1:3`.
8. **Zona:** `174.0000`.
9. **Score:** `84.0`.
10. **Filtros técnicos:** `RSI=28.06`, `MACD=-0.01725`, `ATR%=0.0130%`, `volume_ratio=1.062`.
11. **RAG:** `historical_return=0.0`, `historical_positive_ratio=0.5`.
12. **ML:** `ml_probability=0.5745`, `ml_threshold=0.35`, `ml_approved=true`.
13. **Macro:** `macro_aligned=1`.
14. **Spread / Slippage:** `spread_pct=0.00920%`, `slippage_pct=0.00518%`.
15. **Lotaje:** `0.12` lotes (`margin_used=$6.49`).
16. **SL inicial / SL final / TP:** `174.22604` / `173.87619` (BE armado) / `172.97388`.
17. **Riesgo inicial:** `$22.57` (`risk_budget=$25.00`, distancia `0.327` = `32.7` pips).
18. **Break-Even:** `breakeven_armed=1` (actualizado a `173.876` a las `05:35:19 UTC` / `00:35:19 Lima`, `logs/bot.log:13022`).
19. **Parciales:** `0` (`ladder_step=0`, `$0.00`).
20. **Trailing Stop:** Actualizado a `173.876`.
21. **MFE:** `173.663` (`0.722R`).
22. **MAE:** `174.170` (`0.829R` — estuvo cerca del SL inicial `174.226`).
23. **Peak flotante PG:** `$15.13` (`06:00:59 UTC`).
24. **Giveback:** `$0.00` (cerró en `+$15.53`, por encima del último pico registrado en PG).
25. **Eficiencia de captura:** `88.1%`.
26. **Duración:** `345.95` min (`5h 45m 57s`).
27. **Cierre final:** `2026-12-04 06:01:15 UTC` / `173.691` / `DEAL_REASON=0`.
28. **Resultado neto:** `+$15.53` (`+0.688R`).
29. **Costos:** `$0.00` / `$0.00`.
30. **No disponible:** Tasa USDJPY exacta usada en la conversión del riesgo pre-P0 (pre-P0 usaba fallback fijo `150.0` en algunas rutas; `22.57 / (0.12 * 0.327 * 1000 / 173.9) ≈ 173.9`).

### 3.4 `792273459` — `US30m` SHORT (`+$17.05`, `0.71R`)
1. **Oportunidad:** Segunda pierna bajista (scale-in tras BE de `791935543`) en zona `51105.4`.
2. **Señal:** `SHORT` (`zone_bos_retest_m5_short`).
3. **Entrada:** `2026-12-04 02:41:17 UTC` / `21:41:17 Lima` / `51073.4` (deal `630373186`).
4. **Estrategia:** `zone_bos_retest`.
5. **Timeframes:** `M5` (contexto multi-TF).
6. **Estructura / Régimen:** `STRONG_TREND_BULLISH` (`AFTER_HOURS_FUTURES`).
7. **BOS / Retest:** `Zona 51105.4000 -> BOS bajista M5 (< 51130.4000) -> retroceso + confirmación 1:3`.
8. **Zona:** `51105.4000`.
9. **Score:** `84.0`.
10. **Filtros técnicos:** `RSI=21.82`, `MACD=-20.045`, `ATR%=0.0347%`, `volume_ratio=2.080` (pico de volumen).
11. **RAG:** `historical_return=0.0`, `historical_positive_ratio=0.5`.
12. **ML:** `ml_probability=No disponible (null)`, `ml_approved=true`.
13. **Macro:** `macro_aligned=0`.
14. **Spread / Slippage:** `spread_pct=0.00254%`, `slippage_pct=0.01370%`.
15. **Lotaje:** `0.11` lotes (`margin_used=$2.81`).
16. **SL inicial / SL final / TP:** `51291.6492` / `51070.438` (BE) / `50474.254`.
17. **Riesgo inicial:** `$24.01` (`risk_budget=$25.00`, distancia `218.25` pts).
18. **Break-Even:** `breakeven_armed=1` (actualizado a `51070.4` a las `02:53:19 UTC` / `21:53:19 Lima`, `logs/bot.log:12973`).
19. **Parciales:** `1` (`ladder_step=1`): `0.05` lotes @ `50945.7` a las `05:35:52 UTC` = **`+$6.39`**.
20. **Trailing Stop:** Actualizado a `51070.4`.
21. **MFE:** `50879.4` (`0.889R`).
22. **MAE:** `51095.3` (`0.100R`).
23. **Peak flotante PG (remanente `0.06`):** `$14.05` (`05:35:52 UTC`).
24. **Giveback:** `$0.00` sobre total combinado (`$17.05`).
25. **Eficiencia de captura:** `79.9%`.
26. **Duración:** `199.97` min (`3h 19m 58s`).
27. **Cierre final:** `2026-12-04 06:01:15 UTC` / `50895.7` (`0.06` lotes) / `DEAL_REASON=0`.
28. **Resultado neto:** `+$17.05` (`+$6.39` parcial + `+$10.66` final = `+0.710R`).
29. **Costos:** `$0.00` / `$0.00`.
30. **No disponible:** `ml_probability` (`null`).

### 3.5 `792352301` — `USTECm` SHORT (`+$39.73`, `1.65R`) — Mayor ganadora
1. **Oportunidad:** Quiebre bajista en Nasdaq 100 (`27231.11`) durante venta asiática de futuros tech.
2. **Señal:** `SHORT` (`zone_bos_retest_m5_short`).
3. **Entrada:** `2026-12-04 03:10:28 UTC` / `22:10:28 Lima` / `27223.61` (deal `630446716`).
4. **Estrategia:** `zone_bos_retest`.
5. **Timeframes:** `M5` (contexto multi-TF).
6. **Estructura / Régimen:** `rango_bajista` (`AFTER_HOURS_FUTURES`).
7. **BOS / Retest:** `Zona 27218.6400 -> BOS bajista M5 (< 27231.1100) -> retroceso + confirmación 1:3`.
8. **Zona:** `27218.6400`.
9. **Score:** `84.0`.
10. **Filtros técnicos:** `RSI=55.38`, `MACD=-13.515`, `ATR%=0.1065%` (alta volatilidad relativa), `volume_ratio=0.620`.
11. **RAG:** `historical_return=0.0`, `historical_positive_ratio=0.5`.
12. **ML:** `ml_probability=No disponible (null)`, `ml_approved=true`.
13. **Macro:** `macro_aligned=0`.
14. **Spread / Slippage:** `spread_pct=0.00331%`, `slippage_pct=0.03219%`.
15. **Lotaje:** `0.22` lotes (`margin_used=$2.99`).
16. **SL inicial / SL final / TP:** `27333.0064` / `27221.803` (BE) / `26859.303`.
17. **Riesgo inicial:** `$24.07` (`risk_budget=$25.00`, distancia `109.40` pts).
18. **Break-Even:** `breakeven_armed=1` (actualizado a `27221.80` a las `03:16:44 UTC` / `22:16:44 Lima`, `logs/bot.log:12983`).
19. **Parciales:** `1` (`ladder_step=1`): `0.11` lotes @ `27153.76` a las `03:16:42 UTC` = **`+$7.68`**.
20. **Trailing Stop:** Actualizado a `27221.80`.
21. **MFE:** `26911.85` (`2.850R`).
22. **MAE:** `27234.35` (`0.098R` — entrada casi sin drawdown).
23. **Peak flotante PG (remanente `0.11`):** `$33.95` (`05:57:08 UTC`).
24. **Giveback:** Sobre el remanente de `0.11` lotes: `$33.95 - $32.05 = $1.90` (`5.6%`).
25. **Eficiencia de captura:** `57.9%` (por haber descargado `50%` del lote tempranamente a `+0.64R`).
26. **Duración:** `170.78` min (`2h 50m 47s`).
27. **Cierre final:** `2026-12-04 06:01:15 UTC` / `26932.25` (`0.11` lotes) / `DEAL_REASON=0`.
28. **Resultado neto:** `+$39.73` (`+$7.68` parcial + `+$32.05` final = `+1.651R`).
29. **Costos:** `$0.00` / `$0.00`.
30. **No disponible:** `ml_probability` (`null`).

### 3.6 `792373436` — `US500m` SHORT (`+$17.78`, `0.71R`)
1. **Oportunidad:** Continuación bajista S&P 500 sincronizada con `USTECm` y `US30m`.
2. **Señal:** `SHORT` (`zone_bos_retest_m5_short`).
3. **Entrada:** `2026-12-04 03:20:09 UTC` / `22:20:09 Lima` / `7338.95` (deal `630466028`).
4. **Estrategia:** `zone_bos_retest`.
5. **Timeframes:** `M5` (contexto multi-TF).
6. **Estructura / Régimen:** `rango_bajista` (`AFTER_HOURS_FUTURES`).
7. **BOS / Retest:** `Zona 7389.4800 -> BOS bajista M5 (< 7342.4500) -> retroceso + confirmación 1:3`.
8. **Zona:** `7389.4800`.
9. **Score:** `84.0`.
10. **Filtros técnicos:** `RSI=22.93`, `MACD=-3.235`, `ATR%=0.0534%`, `volume_ratio=0.793`.
11. **RAG:** `historical_return=0.0`, `historical_positive_ratio=0.5`.
12. **ML:** `ml_probability=No disponible (null)`, `ml_approved=true`.
13. **Macro:** `macro_aligned=0`.
14. **Spread / Slippage:** `spread_pct=0.00545%`, `slippage_pct=0.01022%`.
15. **Lotaje:** `0.85` lotes (**lote más alto de la serie**, `21.25x` el tope P0 de `0.04`; `margin_used=$3.12`).
16. **SL inicial / SL final / TP:** `7368.3058` / `7338.29` (BE) / `7247.8037`.
17. **Riesgo inicial:** `$24.95` (`risk_budget=$25.00`, distancia `29.36` pts).
18. **Break-Even:** `breakeven_armed=1` (actualizado a `7338.29` a las `05:34:14 UTC` / `00:34:14 Lima`, `logs/bot.log:13020`).
19. **Parciales:** `1` (`ladder_step=1`): `0.42` lotes @ `7320.30` a las `05:43:48 UTC` = **`+$7.83`**.
20. **Trailing Stop:** Actualizado a `7338.29`.
21. **MFE:** `7313.65` (`0.862R`).
22. **MAE:** `7351.21` (`0.418R`).
23. **Peak flotante PG (remanente `0.43`):** `$15.85` (`05:43:48 UTC`).
24. **Giveback:** `$0.00` sobre total combinado (`$17.78`).
25. **Eficiencia de captura:** `82.7%`.
26. **Duración:** `161.10` min (`2h 41m 06s`).
27. **Cierre final:** `2026-12-04 06:01:15 UTC` / `7315.80` (`0.43` lotes) / `DEAL_REASON=0`.
28. **Resultado neto:** `+$17.78` (`+$7.83` parcial + `+$9.95` final = `+0.713R`).
29. **Costos:** `$0.00` / `$0.00`.
30. **No disponible:** `ml_probability` (`null`).

### 3.7 `792639936` — `USTECm` SHORT (`+$6.17`, `0.26R`)
1. **Oportunidad:** Segunda pierna en `USTECm` tras BE de `792352301`, sobre ruptura `M15`.
2. **Señal:** `SHORT` (`zone_bos_retest_m15_short`).
3. **Entrada:** `2026-12-04 05:34:17 UTC` / `00:34:17 Lima` / `26987.35` (deal `630705150`).
4. **Estrategia:** `zone_bos_retest`.
5. **Timeframes:** `M15` (única de las 8 en `M15`).
6. **Estructura / Régimen:** `rango_bajista` (`AFTER_HOURS_FUTURES`).
7. **BOS / Retest:** `Zona 26992.9400 -> BOS bajista M15 (< 27072.6100) -> retroceso + confirmación 1:3`.
8. **Zona:** `26992.9400`.
9. **Score:** `88.0` (mayor score por ser `M15`).
10. **Filtros técnicos:** `RSI=28.61`, `MACD=-18.506`, `ATR%=0.0593%`, `volume_ratio=1.232`.
11. **RAG:** `historical_return=0.0`, `historical_positive_ratio=0.5`.
12. **ML:** `ml_probability=No disponible (null)`, `ml_approved=true`.
13. **Macro:** `macro_aligned=0`.
14. **Spread / Slippage:** `spread_pct=0.00333%`, `slippage_pct=0.00926%`.
15. **Lotaje:** `0.10` lotes (`margin_used=$1.35`).
16. **SL inicial / SL final / TP:** `27222.4668` / `26985.55` (BE) / `26294.0`.
17. **Riesgo inicial:** `$23.51` (`risk_budget=$25.00`, distancia `235.12` pts).
18. **Break-Even:** `breakeven_armed=1` (actualizado a `26985.55` a las `05:55:52 UTC` / `00:55:52 Lima`, `logs/bot.log:13028`).
19. **Parciales:** `1` (`ladder_step=1`): `0.05` lotes @ `26919.25` a las `05:55:51 UTC` = **`+$3.41`**.
20. **Trailing Stop:** Actualizado a `26985.55`.
21. **MFE:** `26911.85` (`0.321R`).
22. **MAE:** `27039.85` (`0.223R`).
23. **Peak flotante PG (remanente `0.05`):** `$6.86` (`05:55:51 UTC`).
24. **Giveback:** `$0.69` (`10.1%` respecto al pico `$6.86`).
25. **Eficiencia de captura:** `81.6%`.
26. **Duración:** `26.97` min.
27. **Cierre final:** `2026-12-04 06:01:15 UTC` / `26932.25` (`0.05` lotes) / `DEAL_REASON=0`.
28. **Resultado neto:** `+$6.17` (`+$3.41` parcial + `+$2.76` final = `+0.262R`).
29. **Costos:** `$0.00` / `$0.00`.
30. **No disponible:** `ml_probability` (`null`).

### 3.8 `792643191` — `EURJPYm` SHORT (`+$5.00`, `0.22R`)
1. **Oportunidad:** Segunda pierna en `EURJPYm` tras BE de `791943842` a `05:35:19 UTC` (`173.876`).
2. **Señal:** `SHORT` (`zone_bos_retest_m5_short`).
3. **Entrada:** `2026-12-04 05:35:27 UTC` / `00:35:27 Lima` / `173.758` (deal `630708197`).
4. **Estrategia:** `zone_bos_retest`.
5. **Timeframes:** `M5` (contexto multi-TF).
6. **Estructura / Régimen:** `STRONG_TREND_BEARISH` (`TOKYO_SYDNEY_SESSION`).
7. **BOS / Retest:** `Zona 173.8030 -> BOS bajista M5 (< 173.8440) -> retroceso + confirmación 1:3`.
8. **Zona:** `173.8030`.
9. **Score:** `84.0`.
10. **Filtros técnicos:** `RSI=25.66`, `MACD=-0.01876`, `ATR%=0.0111%`, `volume_ratio=1.344`.
11. **RAG:** `historical_return=0.0`, `historical_positive_ratio=0.5`.
12. **ML:** `ml_probability=0.4616`, `ml_threshold=0.35`, `ml_approved=true`.
13. **Macro:** `macro_aligned=1`.
14. **Spread / Slippage:** `spread_pct=0.00921%`, `slippage_pct=0.00863%`.
15. **Lotaje:** `0.12` lotes (`margin_used=$6.49`).
16. **SL inicial / SL final / TP:** `174.08379` / `174.08379` (sin BE) / `172.83264`.
17. **Riesgo inicial:** `$22.50` (`risk_budget=$25.00`, distancia `0.326` = `32.6` pips).
18. **Break-Even:** `breakeven_armed=0`.
19. **Parciales:** `0` (`ladder_step=0`, `$0.00`).
20. **Trailing Stop:** No activado.
21. **MFE:** `173.663` (`0.292R`).
22. **MAE:** `173.780` (`0.068R`).
23. **Peak flotante PG:** `$5.39` (`06:00:59 UTC`).
24. **Giveback:** `$0.39` (`7.2%` respecto a `$5.39`).
25. **Eficiencia de captura:** `70.5%`.
26. **Duración:** `25.80` min.
27. **Cierre final:** `2026-12-04 06:01:15 UTC` / `173.691` / `DEAL_REASON=0`.
28. **Resultado neto:** `+$5.00` (`+0.222R`).
29. **Costos:** `$0.00` / `$0.00`.
30. **No disponible:** `feature_names` explícitos en `context_json`.
