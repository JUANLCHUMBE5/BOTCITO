# 21. Nuevas Oportunidades, Simplificación y Riesgos Ocultos (BOTXRP)

**Equipo:** `quant-trading` + `backtesting-optimization` + `market-regime-analysis`  
**Objetivo:** Identificar variables predictivas ya disponibles antes de operar, componentes sobredimensionados a simplificar, riesgos ocultos en el sistema actual y alternativas más simples y eficientes.

---

## 1. Variables de Mayor Valor Predictivo Ya Disponibles Antes de Operar

Sin agregar proveedores externos ni modelos complejos, el bot ya tiene acceso en tiempo real (vía MT5 + DataFrames `h1/m15/m5/m1` + `context`) a features con alto poder discriminativo que hoy **no se usan o se usan de forma incompleta**:

1. **Alineación y Pendiente de Tendencia H1 (`H1_EMA20_slope` + `close_vs_EMA20_H1 / ATR_H1`):**
   - *Evidencia:* En `DATA_SNAPSHOT.txt` (02–03 Dic), operar a favor de la tendencia H1 explica casi todo el PnL positivo (`USTECm LONG PF 38.96` vs `SHORT PF 0.13`; `XAUUSDm LONG PF 4.17` vs `SHORT PF 0.00`; `EURUSDm` con filtro H1 `PF 1.77`).
   - *Mejora pre-trade:* Exigir `|close_H1 - EMA20_H1| >= 0.25 * ATR_H1` y pendiente positiva/negativa de `EMA20_H1` (3 velas) para evitar operar en cruces planos.
2. **Régimen de Volatilidad Relativa (`ATR_Ratio = ATR_14_M15 / SMA_50(ATR_14_M15)` y `ADX_H1`):**
   - Permite distinguir expansión tendencial (`ADX_H1 >= 22`, `ATR_Ratio` entre `0.85` y `1.8`) de mercado muerto (`ATR_Ratio < 0.65`) o pánico extremo (`ATR_Ratio > 2.5`).
3. **Relación Costo-Riesgo Pre-Trade (`Spread / Stop_Distance`):**
   - *Variable crítica ignorada en `zone_bos_retest.py`:* Si el spread actual representa `> 12%` de la distancia al Stop Loss (`1R`), el trade nace con desventaja matemática estructural. Bloquear toda entrada donde `spread / risk_price > 0.12`.
4. **Hora Local / Sesión y Liquidez por Símbolo:**
   - *Evidencia (`DATA_SNAPSHOT.txt`, Nov 26–Dic 03):*
     - **Mañana (05:00–11:59 Lima):** `n = 170`, WR `66.5%`, Net **`+$166.10`**, PF `1.48`, Exp `+$0.98`. Especialmente `05–08h` y `11h` (PF `1.34–4.03`).
     - **Madrugada (00–04h):** Net `-$14.28`, PF `0.46`.
     - **Tarde temprana (12–14h):** `n = 22`, Net **`-$59.63`**, WR `0%–40%`.
     - **Noche (18–23h):** `n = 109`, Net `-$21.99`, PF `0.90`, **MaxDD `$134.51`** (2x el drawdown de la mañana con retorno negativo).
5. **Distancia a Liquidez Opuesta (`Room-to-Target`):**
   - Medir si existe un nivel mayor (`PDH/PDL` o swing H1) a menos de `1.5R` en dirección del trade. Entrar en breakout justo frente a un techo H1 es la principal causa de reversiones inmediatas.
6. **Exposición Neta Correlacionada en Cartera:**
   - `USTECm`, `US500m` y `US30m` tienen correlación intradía `> 0.85`. Abrir simultáneamente en los tres multiplica el riesgo real por `3x` bajo la ilusión de diversificación.

---

## 2. Componentes Innecesarios o Sobredimensionados a Simplificar

El repositorio acumula múltiples capas heredadas que aumentan complejidad, latencia y superficie de bugs sin aportar alfa comprobado:

| Componente Actual | Evidencia en Repo | Acción Recomendada |
| :--- | :--- | :--- |
| **Universo de 20 símbolos en `settings.json`** (`NVDAm`, `TSLAm`, `AAPLm`, `AMDm`, `USOILm`, `UKOILm`, `XAGUSDm`, `BTC/ETH/SOL`, etc.) | Solo 6 tienen `execution_enabled: true`, pero los 20 cargan configuración y complejidad. Además `US500m` (PF `0.42`) y `US30m` (PF `0.76`) restan valor. | **Podar a 4 activos core** (`USTECm`, `XAUUSDm`, `EURUSDm`, `EURJPYm`) con baja redundancia entre sí. |
| **Detectores múltiples superpuestos** (`institutional_price_action`, `institutional_volume`, `smc_fvg_fib`, `experiment.py` con 11 setups, `grid`) | En `strategy_mode = "zone_bos_retest"` quedan inactivos, pero `position_evaluator.py` mantiene ~150 líneas de `evaluate_institutional_invalidation` y lógica de `profit_lock` heredada. | **Aislar o archivar** detectores inactivos y limpiar código muerto en `position_evaluator.py:L506-L521`. |
| **`ml_filter` con `fail_open: true` y `min_prob: 0.35`** (`settings.json:L695-L702`) | Un umbral de `0.35` con `fail_open: true` apenas filtra y, entrenado sobre muestras contaminadas (`exchange_desync_closed`, reglas cambiantes), introduce ruido no auditable. | **Deshabilitar en Champion** hasta contar con dataset limpio (`n >= 500` trades homogéneos) validado por Walk-Forward. |
| **`whale_flow` para Crypto** (`settings.json:L109-L126`) | `BTCUSDTm`, `ETHUSDm`, `SOLUSDm` están deshabilitados (`execution_enabled: false`); mantener streams/polling activo consume recursos sin uso. | **Apagar (`enabled: false`)** mientras Crypto no forme parte del portafolio activo. |
| **Ratchets en USD fijos en `_apply_small_profit_protection`** | Escalones `$0.70..$20.00` y `take_profit_ladder` en `%` fijo (`0.0025`). | **Reemplazar completamente** por una máquina de estados de 3 pasos en múltiplos `R` (`0R -> BE@1.2R -> Trail_M5@1.5R+`). |

---

## 3. Riesgos Ocultos Críticos

1. **Inviabilidad Matemática de Metas Diarias con Capital Pequeño (`DATA_SNAPSHOT.txt` §8):**
   - Con un bot optimizado (`+0.20R/trade`, 3 trades/sesión = `+0.60R/sesión`) y riesgo sano (`1%–2%`):
     - Ganar **`$10/día` (`$5/sesión`)** exige **`$417–$833`** de capital.
     - Ganar **`$50/día` (`$25/sesión`)** exige **`$2,083–$4,167`**.
     - Ganar **`$100/día` (`$50/sesión`)** exige **`$4,167–$8,333`**.
   - Intentar forzar metas de `$10–$50/día` con cuentas de `$30–$200` obliga a sobre-apalancar (`> 5%–15%` por trade), garantizando ruina estadística.
2. **Desincronización de Órdenes (`exchange_desync_closed`):**
   - `835` eventos históricos (`-$4,488.03`, incluyendo `-$4,433.54` en un solo registro de `XAUUSDm` real). Incluso excluyendo el outlier extremo, persisten 834 desyncs (`-$54.49`) incluyendo casos recientes en Demo (01–02 Dic). Esto invalida la contabilidad automática de riesgo diario si no se reconcilia por `ticket` y `magic_number` directamente contra el historial de deals de MT5.
3. **Circuit Breaker Desactivado en `settings.json`:**
   - `circuit_breaker_daily_loss_pct: 0.0`, `circuit_breaker_daily_loss_usd: 0.0`, `max_daily_entries: 0`, `post_loss_cooldown_minutes: 0` (`settings.json:L177-L196`). En un día de alta volatilidad o bug de señal, el bot puede encadenar pérdidas ilimitadas (`max_simultaneous_positions: 10`).
4. **Riesgo de Correlación Oculta y Apalancamiento Efectivo:**
   - `exchange_leverage: 2000`, `demo_capital_fraction: 0.5` y 3 índices US correlacionados pueden convertir 3 stops normales en un drawdown instantáneo de `-6%` a `-10%` en una sola vela de noticia macro.
5. **Dependencia de Datos Recientes de Solo 2 Días (Sesgo de Recencia):**
   - Tomar decisiones de producción sobre `n = 68` trades de 2 días es estadísticamente equivalente a lanzar una moneda. El edge solo existe si sobrevive un Walk-Forward de 12+ meses.

---

## 4. Alternativas Más Simples y Eficientes (Candidatos Challenger Prioritarios)

En lugar de complejizar `zone_bos_retest` con más patrones de velas o IA opaca, priorizar 3 Challengers minimalistas (<= 5 parámetros cada uno) en el laboratorio Shadow:

1. **Challenger 1 — `ZBR-Clean` (Evolución directa del Champion):**
   - Mismo núcleo BOS+Retest en M15/M5, pero: (a) `H1 EMA20` + pendiente obligatorio en **todos** los símbolos; (b) solo zonas mayores (`PDH/PDL` + swings H1, eliminando ruido M15/redondos); (c) salidas 100% en múltiplos `R` (sin parcial < `1.2R`, trailing en M5); (d) horario estricto 05:00–11:59 Lima; (e) veto `spread / risk > 0.12`.
2. **Challenger 2 — `HTF-Pullback-EMA20` (Trend Following Puro):**
   - Dirección: `H1 close > EMA20_H1` y `ADX_H1 >= 22`.
   - Entrada: Retroceso en M15 tocando `EMA20_M15` + cierre de confirmación a favor de tendencia.
   - SL: detrás del swing M15 (`>= 1.0 * ATR_M15`). TP: `2.5R` o trailing `2.0 * ATR_M15`.
   - *Ventaja:* Menos parámetros, captura tendencias limpias en `XAUUSDm`, `USTECm` y `EURJPYm` sin depender de detectar micro-BOS.
3. **Challenger 3 — `Session-ORB-ATR` (Volatility Breakout de Apertura):**
   - Define el rango de compresión de pre-sesión (03:00–05:00 Lima para Londres/pre-NY o 07:30–08:30 Lima para apertura NY) solo cuando el rango es `< 0.8 * ATR_D1`.
   - Opera la ruptura confirmada con cierre M5/M15 a favor de `H1 EMA20`, máximo 1 trade por símbolo y sesión, RR `1:2.5`.
   - *Ventaja:* Elimina el sobre-trading, reduce costos de spread y concentra exposición únicamente en la ventana de mayor liquidez verificada (`05:00–11:59` Lima).
