# 07 — Análisis Especializado de Mercado: `XAUUSDm` (Oro / USD)

- **Especialista:** `xauusd-specialist` (Senior Gold & Precious Metals Quant)
- **Alcance:** Auditoría cuantitativa y operativa basada exclusivamente en evidencia verificada de `research/botxrp_master_audit/DATA_SNAPSHOT.txt` y `config/settings.json` (solo lectura).
- **Estrategia evaluada:** `zone_bos_retest` (activa desde 02–03 Dic) vs. ventana agregada de 8 días (`26 Nov – 03 Dic 2026`).
- **Veredicto Ejecutivo:** **RESTRINGIR Y OPTIMIZAR** (en Demo / Standard Cent; **NO operar en cuentas Standard de $50–$200**).

---

## 1. Métricas de Desempeño Verificadas

| Métrica | Ventana 8 días (`NOV26_DEC03`) | Estrategia Actual (`DEC02_DEC03_ZBR`) | Lectura Cuantitativa |
| :--- | :---: | :---: | :--- |
| **Operaciones cerradas (`n`)** | `51` | `9` | Muestra aceptable en 8d; **insuficiente** (`n=9`) en ZBR para significancia estadística. |
| **Rentabilidad neta (`Net PnL`)** | `+$32.00` | `+$50.31` | Positiva en ambas ventanas; el periodo ZBR rescató un periodo previo negativo (`-$18.31` pre-ZBR). |
| **Profit Factor (`PF`)** | `1.20` | `2.13` | Marginal en 8d (vulnerable a costos/slippage); fuerte en ZBR pero con `n=9`. |
| **Expectancy (`Exp`)** | `+$0.63 / trade` | `+$5.59 / trade` | Mejora fuerte bajo ZBR, impulsada por `WR=77.8%` en racha alcista. |
| **Win Rate (`WR`)** | `49.0%` | `77.8%` | Salto de +28.8 pp en ZBR; riesgo alto de reversión a la media. |
| **Average Win (`AvgW`)** | `+$7.82` | `+$13.53` | Buen recorrido ganador cuando captura impulso en Londres/NY. |
| **Average Loss (`AvgL`)** | `-$6.28` | `-$22.20` | **Alerta crítica en ZBR:** la pérdida media se multiplicó 3.5x (`Payoff` cayó de `1.25x` a `0.61x`). |
| **Payoff Ratio (`AvgW / |AvgL|`)** | `1.25x` | `0.61x` | En ZBR necesita `WR > 62.1%` solo para quedar en breakeven. |
| **Max Drawdown (`MaxDD`)** | `$48.44` | `$44.41` | `Net/MaxDD = 0.66x` en 8d (riesgo supera ganancia). En ZBR, 2 pérdidas seguidas = `$44.41`. |
| **Máx pérdidas consecutivas (`MaxL`)** | `7` | `2` | **Peor `MaxL` de todo el Top 6** en 8 días (alta susceptibilidad a chop/reentradas sin cooldown). |

---

## 2. Análisis Direccional: LONG vs SHORT

| Dirección | `NOV26_DEC03` (`n` / `WR` / `Net` / `PF`) | `DEC02_DEC03_ZBR` (`n` / `WR` / `Net` / `PF`) | Diagnóstico |
| :--- | :--- | :--- | :--- |
| **LONG** | `n=39` \| `WR=46.2%` \| `Net=+$40.93` \| `PF=1.36` | `n=8` \| `WR=87.5%` \| `Net=+$72.02` \| `PF=4.17` | **Motor total de rentabilidad.** Representa el 76.5% de los trades en 8d y 88.9% en ZBR. |
| **SHORT** | `n=12` \| `WR=58.3%` \| `Net=-$8.93` \| `PF=0.82` | `n=1` \| `WR=0.0%` \| `Net=-$21.71` \| `PF=0.00` | **Destructor de valor en ambas ventanas.** En 8d tuvo mayor WR que LONG pero perdió dinero por pérdidas de cola al ir contra impulso alcista del oro. |

**Conclusión direccional:** `XAUUSDm` exhibe asimetría estructural fuerte a favor de **LONG** en el régimen actual. Operar **SHORT** sin confirmación estricta de ruptura bajista HTF (H1/H4) o sobreextensión extrema erosiona la curva de capital.

---

## 3. Análisis Horario y de Sesiones (`America/Lima`, UTC-5)

Desglose verificado de `XAUUSDm` (`NOV26_DEC03`, `n=51`):

| Sesión (Lima) | Equivalente UTC | `n` | `Net PnL` | `PnL / trade` | Diagnóstico |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Madrugada (`00:00–04:59`)** | `05:00–09:59 UTC` | `3` | `-$17.65` | `-$5.88` | **PEOR eficiencia.** Pre-Londres / barridos de liquidez falsos. |
| **Mañana (`05:00–11:59`)** | `10:00–16:59 UTC` | `28` | `+$99.94` | `+$3.57` | **MEJOR sesión absoluta.** Genera el **312%** del beneficio neto total (Londres + solapamiento NY). |
| **Tarde (`12:00–17:59`)** | `17:00–22:59 UTC` | `5` | `+$2.37` | `+$0.47` | Marginal; actualmente bloqueada por `blocked_utc_hours: [17..22]`. |
| **Noche (`18:00–23:59`)** | `23:00–04:59 UTC` | `15` | `-$52.66` | `-$3.51` | **PEOR sesión en USD.** Rollover de Exness (ampliación de spread) + sesión asiática en rango/chop. |

- **Hallazgo crítico de configuración:** `config/settings.json` bloquea `[17, 18, 19, 20, 21, 22]` UTC (Tarde Lima, donde `XAUUSDm` fue ligeramente positivo `+$2.37`), pero **deja abierta la Noche y Madrugada Lima (`23:00–09:59` UTC), donde `XAUUSDm` perdió `-$70.31` en 18 trades**.
- A nivel agregado Top 6, los picos de edge horario están en `06:00–06:59` (`+$94.69`, `PF=4.03`), `08:00–08:59` (`+$34.87`, `PF=1.58`) y `11:00–11:59` (`+$64.59`, `PF=2.41`), mientras `09:00–10:59` (`-$49.76` combinados) y `19:00–23:59` (`-$41.01` combinados) son zonas tóxicas.

---

## 4. Temporalidades y Parámetros Actuales (`config/settings.json`)

- **Temporalidad base:** `timeframe: "1m"`, `poll_interval_seconds: 2`, `strategy_mode: "zone_bos_retest"`.
- **Confluencia MTF:** `require_htf_ltf_confirmation: true`, `exceptional_m1_requires_both_higher_timeframes: true`, `exceptional_m1_body_atr_ratio: 0.85`, `exceptional_m1_volume_ratio: 1.2`.
- **Diagnóstico de temporalidad en Oro:** Ejecutar `zone_bos_retest` sobre `M1` en `XAUUSDm` expone al bot al ruido microestructural de barridos de stops (wicks de $3–$6 en 1 minuto), lo que explica el `MaxL=7` en 8 días. Para oro, `M1` solo es viable como gatillo de entrada si la zona/BOS proviene de `M15/H1` y existe cooldown post-pérdida.
- **Defectos críticos detectados en los overrides de `XAUUSDm`:**
  1. **`breakeven_trigger_pct: 0.05` (5.0%):** A precio observado de oro (`$3,634–$4,433/oz`), un 5% equivale a **$182–$222 de recorrido**. En la práctica, **el breakeven está completamente desactivado** (probable error de decimal frente a `0.005` o `0.0015`).
  2. **`trailing_activation_pct: 0.015` (1.5%):** Equivale a **$55–$66/oz**; prácticamente inalcanzable en scalping intradía M1.
  3. **`take_profit_pct: 0.0`:** Depende 100% de `structure_exit_enabled: true`, `take_profit_ladder` (`0.25%` cierra 50%) y `profit_lock` (`$45` activación / `$30` piso).
  4. **`max_initial_loss_usd: 0.0`:** Sin techo monetario por operación.
  5. **`second_position_requires_protected: false` + `portfolio_priority_bonus: 10`:** Permite abrir una segunda posición en oro (score ≥ 70) sin proteger la primera, multiplicando el riesgo de cola.
  6. **`reentry_cooldown_minutes: 0.0` y `loss_reentry_cooldown_minutes: 0.0`:** Sin enfriamiento tras SL, facilitando rachas de hasta 7 pérdidas seguidas.

---

## 5. Costos, Microestructura y Riesgo Técnico (`exchange_desync_closed`)

- **Bloqueo de evidencia MT5:** La sección 6 de `DATA_SNAPSHOT.txt` (`ESPECIFICACIONES REALES MT5`) está vacía en el snapshot actual; por tanto, **no existen mediciones verificadas de spread medio, swap nocturno ni tick value en vivo** de la cuenta Exness Demo. Este dato debe verificarse directamente contra MT5 antes de pasar a real.
- **Modelado en config:** `open_fee_rate: 0.0`, `funding_fee_rate_per_4h: 0.0`, `spread_limit_pct: 0.0008` (0.08% ≈ `$2.90–$3.55` de spread permitido en oro — **demasiado laxo**, permite entrar con spreads de ~300 points durante rollover/noticias), `slippage_limit_pct: 0.0012`.
- **Riesgo operativo forense:** `XAUUSDm` protagoniza **5 de los 10 peores outliers de `exchange_desync_closed`** en el histórico, incluyendo el evento catastrófico en `mode=real` del `2026-09-01` (`qty=0.01`, `price=4432.982`, `pnl=-$4,433.54`) y eventos recurrentes de `-$13.15` a `-$29.03` (el más reciente en demo: `2026-12-01`, `-$14.98`). Esto exige auditar la reconciliación de cierres MT5 antes de operar oro en cuenta real.

---

## 6. Riesgo Efectivo en $50 / $100 / $200: Standard vs Standard Cent

**Base de cálculo verificada:**
- `fixed_stop_loss_pct = 0.002` (0.20%).
- Precio de referencia observado en `DATA_SNAPSHOT.txt`: `$3,633.95/oz` (Dic 01; en Sep alcanzó `$4,432.98/oz`, lo que incrementa el riesgo nominal en +22%).
- Distancia de SL teórico: `$7.27/oz` (a `$3,634`) hasta `$8.87/oz` (a `$4,433`).
- Contrato estándar Exness `XAUUSDm`: `1 lote = 100 oz` (`0.01 lot = $1 por $1 mov`). `Standard Cent`: `1/100` del contrato Standard (`0.01 lot cent = $0.01 por $1 mov`, sujeto a verificación del símbolo `XAUUSDc` en MT5).
- Config actual: `min_trade_volume_lots = 0.02`, `trade_volume_lots = 0.04`, `demo_risk_sized_lots = true`.

| Capital | Standard `0.02 lot` (Actual) SL ≈ `$14.54` (`AvgL ZBR -$22.20`) | Standard `0.01 lot` (Mín. broker) SL ≈ `$7.27` | Standard Cent (Riesgo objetivo `1.5%`–`2.0%`) | Veredicto de Viabilidad |
| :--- | :---: | :---: | :---: | :--- |
| **$50** | `29.1%` / trade (`44.4%` con AvgL ZBR) | `14.5%` / trade | `$0.75–$1.00` (`0.10–0.14 lots cent`) | **Standard: INVIABLE.** Solo **Standard Cent**. |
| **$100** | `14.5%` / trade (`22.2%` con AvgL ZBR) | `7.3%` / trade | `$1.50–$2.00` (`0.21–0.28 lots cent`) | **Standard: INVIABLE.** Solo **Standard Cent**. |
| **$200** | `7.3%` / trade (`11.1%` con AvgL ZBR) | `3.6%` / trade | `$3.00–$4.00` (`0.41–0.55 lots cent`) | **Standard: INVIABLE** (excede 2% incluso a 0.01). Solo **Standard Cent**. |

*Referencia Monte Carlo (`DATA_SNAPSHOT.txt`):* En la serie `ACTUAL_68_ZBR`, arriesgar `3%` ya produce `P95_DD = 35.6%` y `13.7%` de probabilidad de DD ≥ 30%. Operar `XAUUSDm` en Standard con $50–$200 implica arriesgar entre **3.6% y 44.4% por trade**, garantizando ruina estadística ante una racha como `MaxL=7`.

---

## 7. Condiciones de Abstención (No-Trade Rules)

El bot **DEBE abstenerse** de operar `XAUUSDm` cuando concurra cualquiera de estas condiciones:
1. **Horario fuera de ventana óptima:** Todo horario fuera de `05:00–11:59` Lima (`10:00–16:59` UTC), especialmente Noche (`18:00–23:59` Lima) y Madrugada (`00:00–04:59` Lima).
2. **Ventana macro de alto impacto:** ±15–30 min alrededor de CPI, NFP, FOMC, PCE, decisiones de tasas Fed (el `macro_shield_enabled` debe cubrir calendario económico estructurado, no solo RSS).
3. **Spread anormal:** Spread > `$0.40–$0.50` (~40–50 points en Exness Standard) o > `0.015%` del precio (actualmente `spread_limit_pct: 0.0008` permite hasta `$2.90+`).
4. **Racha de pérdidas / régimen chop:** Tras 2 pérdidas consecutivas en `XAUUSDm` en el mismo día (cooldown obligatorio ≥ 30–60 min) o si el ATR M1/M5 está en compresión extrema o spike > 2.5x ATR normal.
5. **Cuenta Standard con capital < $400:** Abstención total por imposibilidad física de respetar riesgo ≤ 2% con lote mínimo `0.01`.

---

## 8. Hipótesis de Mejora (Para Validación Experimental)

1. **H1 — Filtro horario estricto (Solo Mañana Lima):** Restringir `XAUUSDm` exclusivamente a `05:00–11:59` Lima (`10:00–16:59` UTC). En el histórico 8d esto habría eliminado `-$70.31` de pérdidas nocturnas/madrugada, elevando el Net PnL de `+$32.00` a `~$100+` y reduciendo drásticamente el MaxDD.
2. **H2 — Reparación de gestión de salida:** Corregir `breakeven_trigger_pct` de `0.05` a un rango realista (`0.0015–0.0020`, ~1R) y `trailing_activation_pct` de `0.015` a `0.0025–0.0035`, eliminando el `profit_lock_activation_usd: 45.0` fijo en favor de protección basada en `R`.
3. **H3 — Filtro direccional asimétrico:** Exigir confluencia HTF (H1 + M15 alineados) más estricta para `SHORT` (o habilitar `LONG-only` mientras H4 esté sobre EMA50) y prohibir 2da posición sin protección (`second_position_requires_protected: true`).
4. **H4 — Cooldown y tope de riesgo monetario:** Activar `loss_reentry_cooldown_minutes: 15–30` y `max_initial_loss_usd` proporcional al 1–1.5% del capital para cortar `MaxL=7` y prevenir pérdidas de `-$22.20` por trade.

---

## 9. Backtesting Requerido Antes de Capital Real

1. **Muestra mínima:** ≥ 200 trades out-of-sample (mínimo 6–12 meses de datos M1/M5/M15/H1 de Exness para `XAUUSDm`), cubriendo regímenes alcista, bajista y lateral.
2. **Sensibilidad a costos reales:** Incorporar spread variable real por hora (especialmente rollover 22:00 UTC y apertura NY 13:30 UTC), slippage de 0.3–1.0 USD/oz y swap overnight.
3. **Ablation study:** Comparar (a) configuración actual vs. (b) solo Mañana Lima vs. (c) BE/Trailing corregidos vs. (d) filtro SHORT estricto.
4. **Validación técnica:** Prueba de estrés de reconciliación MT5 para garantizar `0` eventos de `exchange_desync_closed` con PnL anómalo.
5. **Criterios de aprobación (Go/No-Go):** `PF >= 1.35`, `Expectancy >= +0.15R`, `MaxDD <= 15%`, `MaxL <= 5`, y `Net/MaxDD >= 1.5x` en walk-forward.

---

## 10. Recomendación Explícita

> **DECISIÓN: RESTRINGIR Y OPTIMIZAR** (en Demo / Standard Cent) — **DESACTIVAR en cuentas Standard de $50, $100 y $200.**

- **Por qué no desactivar totalmente:** En la sesión Mañana Lima (`05:00–11:59`), `XAUUSDm` generó `+$99.94` (`+$3.57/trade`) y mostró fuerte potencial en `LONG` (`PF 1.36` en 8d, `PF 4.17` en ZBR).
- **Por qué restringir y optimizar antes de real:** Tiene bugs críticos de configuración (`breakeven_trigger_pct: 0.05`, `trailing_activation_pct: 0.015`, `max_initial_loss_usd: 0.0`, sin cooldown), pierde dinero consistentemente en Noche/Madrugada (`-$70.31`) y en `SHORT`, tiene `MaxL=7`, historial severo de `exchange_desync_closed`, y es **matemáticamente inviable en cuenta Standard con capital ≤ $200**.
