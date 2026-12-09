# 08 — Análisis Especializado de Mercado: `EURUSDm` (Euro / Dólar)

- **Especialista:** `eurusd-specialist` (Senior Major FX Quant)
- **Alcance:** Auditoría cuantitativa y operativa basada exclusivamente en evidencia verificada de `research/botxrp_master_audit/DATA_SNAPSHOT.txt` y `config/settings.json` (solo lectura).
- **Estrategia evaluada:** `zone_bos_retest` (02–03 Dic) vs. ventana agregada de 8 días (`26 Nov – 03 Dic 2026`).
- **Veredicto Ejecutivo:** **MANTENER Y OPTIMIZAR** (candidato principal del portafolio Forex por calidad de riesgo, sujeto a corrección de parámetros de salida y validación en régimen alcista).

---

## 1. Métricas de Desempeño Verificadas

| Métrica | Ventana 8 días (`NOV26_DEC03`) | Estrategia Actual (`DEC02_DEC03_ZBR`) | Lectura Cuantitativa |
| :--- | :---: | :---: | :--- |
| **Operaciones cerradas (`n`)** | `41` | `6` | Muestra moderada en 8d; **muy pequeña (`n=6`) en ZBR** (no concluyente por sí sola). |
| **Rentabilidad neta (`Net PnL`)** | `+$51.85` | `+$25.08` | 2do mejor Net PnL del Top 6 en 8d y positivo en ZBR. |
| **Profit Factor (`PF`)** | `2.11` | `1.77` | **MEJOR PF de todo el Top 6 en la ventana de 8 días**; sólido >1.7 en ZBR. |
| **Expectancy (`Exp`)** | `+$1.26 / trade` | `+$4.18 / trade` | **MEJOR expectancy de todo el Top 6 en 8 días.** |
| **Win Rate (`WR`)** | `80.5%` | `66.7%` | El WR más alto del portafolio en 8 días. |
| **Average Win (`AvgW`)** | `+$2.99` | `+$14.43` | En 8d tomó ganancias pequeñas; en ZBR dejó correr más el beneficio. |
| **Average Loss (`AvgL`)** | `-$5.84` | `-$16.32` | **Punto débil clave:** en 8d la pérdida media fue `1.95x` la ganancia media. En ZBR mejoró la proporción pero subió el tamaño en USD. |
| **Payoff Ratio (`AvgW / |AvgL|`)** | `0.51x` | `0.88x` | En 8d requería `WR > 66.1%` para ser rentable (frágil ante caídas de WR). En ZBR requiere `WR > 53.1%`. |
| **Max Drawdown (`MaxDD`)** | `$23.94` | `$23.94` | **MENOR MaxDD de todo el Top 6.** Ratio `Net/MaxDD = 2.17x` en 8d (el más eficiente). |
| **Máx pérdidas consecutivas (`MaxL`)** | `2` | `1` | **MENOR racha de pérdidas de todo el Top 6.** Alta estabilidad psicológica y de margen. |

---

## 2. Análisis Direccional: LONG vs SHORT

| Dirección | `NOV26_DEC03` (`n` / `WR` / `Net` / `PF`) | `DEC02_DEC03_ZBR` (`n` / `WR` / `Net` / `PF`) | Diagnóstico |
| :--- | :--- | :--- | :--- |
| **LONG** | `n=2` \| `WR=50.0%` \| `Net=-$2.98` \| `PF=0.07` | `n=0` \| `WR=0.0%` \| `Net=$0.00` \| `PF=0.00` | **Sin evidencia estadística.** Prácticamente no se ha probado el lado comprador. |
| **SHORT** | `n=39` \| `WR=82.1%` \| `Net=+$54.83` \| `PF=2.26` | `n=6` \| `WR=66.7%` \| `Net=+$25.08` \| `PF=1.77` | **95.1% de todas las operaciones en 8d y 100% en ZBR.** Rentabilidad excelente pero totalmente dependiente de un único lado. |

**Alerta cuantitativa crítica (Sesgo de Régimen):** El desempeño sobresaliente de `EURUSDm` (`PF 2.11`, `WR 80.5%`) ocurrió casi exclusivamente en operaciones **SHORT** (`39 de 41`). Esto sugiere una tendencia bajista favorable durante esa semana; **no está demostrado** que la estrategia mantenga ese edge en un mercado lateral o alcista de `EURUSDm`.

---

## 3. Análisis Horario y de Sesiones (`America/Lima`, UTC-5)

Desglose verificado de `EURUSDm` (`NOV26_DEC03`, `n=41`):

| Sesión (Lima) | Equivalente UTC | `n` | `Net PnL` | `PnL / trade` | Diagnóstico |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Madrugada (`00:00–04:59`)** | `05:00–09:59 UTC` | `0` | `$0.00` | N/A | Sin operaciones registradas. |
| **Mañana (`05:00–11:59`)** | `10:00–16:59 UTC` | `25` | `+$30.56` | `+$1.22` | **Núcleo de liquidez y volumen** (Londres + solapamiento NY). Sólido y consistente. |
| **Tarde (`12:00–17:59`)** | `17:00–22:59 UTC` | `5` | `+$18.93` | `+$3.79` | Alta eficiencia por trade, aunque con muestra pequeña (`n=5`); actualmente bloqueada por `blocked_utc_hours: [17..22]`. |
| **Noche (`18:00–23:59`)** | `23:00–04:59 UTC` | `11` | `+$2.36` | `+$0.21` | **Baja eficiencia.** Consume 26.8% de los trades para aportar solo 4.6% del beneficio neto (sesión asiática de bajo rango en EUR/USD). |

- `EURUSDm` es el **único mercado del Top 6 sin ninguna sesión en pérdida** durante la ventana de 8 días.
- Sin embargo, operar `Noche (18:00–23:59 Lima)` aporta apenas `+$0.21/trade` mientras expone la cuenta al rollover de las 22:00 UTC y a falsas rupturas en rangos estrechos de Asia.

---

## 4. Temporalidades y Parámetros Actuales (`config/settings.json`)

- **Temporalidad base:** `timeframe: "1m"`, `poll_interval_seconds: 2`, `strategy_mode: "zone_bos_retest"`.
- **Confluencia MTF:** `require_htf_ltf_confirmation: true`, `exceptional_m1_requires_both_higher_timeframes: true`, `exceptional_m1_body_atr_ratio: 0.85`, `exceptional_m1_volume_ratio: 1.2`.
- **Diagnóstico de temporalidad en EURUSD:** Por su liquidez institucional y spreads ajustados en Londres/NY, `EURUSDm` tolera mejor el gatillo `M1` que `XAUUSDm`, siempre que la estructura de zonas provenga de `M15/H1`. En sesión asiática (Noche Lima), el ruido `M1` domina sobre la señal.
- **Inconsistencias críticas detectadas en los overrides de `EURUSDm`:**
  1. **`breakeven_trigger_pct: 0.0024` vs. `take_profit_pct: 0.0025`:** El gatillo de breakeven (`0.24%` ≈ 26 pips) está **a 1 pip del Take Profit (`0.25%` ≈ 27 pips)**. Esto inutiliza la protección a breakeven en la práctica y contribuye a que trades ganadores retrocedan hasta SL completo (`Payoff 0.51x`).
  2. **`trailing_activation_pct: 0.015` (1.50% ≈ 160 pips):** Es **6 veces mayor** que `take_profit_pct: 0.0025`. El trailing stop jamás puede activarse antes de cerrar por TP.
  3. **`take_profit_ladder` redundante:** El ladder global cierra 50% en `0.0025`, exactamente el mismo nivel donde `take_profit_pct: 0.0025` cierra el 100%.
  4. **`profit_lock_activation_usd: 45.0` / `profit_lock_floor_usd: 30.0`:** Inalcanzables con capitales de $50–$200.
  5. **`max_initial_loss_usd: 0.0`, `reentry_cooldown_minutes: 0.0`, `loss_reentry_cooldown_minutes: 0.0`:** Sin techo monetario ni enfriamiento.

---

## 5. Costos, Microestructura y Riesgo Técnico

- **Bloqueo de evidencia MT5:** La sección 6 de `DATA_SNAPSHOT.txt` (`ESPECIFICACIONES REALES MT5`) está vacía en el snapshot actual; **no hay lectura en vivo verificada de spread medio, comisión ni swap** para `EURUSDm`. Debe verificarse directamente en la terminal MT5 antes de pasar a real.
- **Modelado en config:** `open_fee_rate: 0.0`, `spread_limit_pct: 0.0008` (0.08% ≈ **8.6 pips** en EURUSD a 1.08 — excesivamente permisivo para el par más líquido del mundo, donde el spread normal en Exness Standard ronda 0.6–1.2 pips en Londres/NY).
- **Ejecución limpia (`exchange_desync_closed`):** A diferencia de `XAUUSDm` y `EURJPYm`, **`EURUSDm` no registra ningún evento en el Top 10 de outliers de `exchange_desync_closed`**, evidenciando mejor comportamiento de ejecución y menor riesgo de gaps/slippage extremo.

---

## 6. Riesgo Efectivo en $50 / $100 / $200: Standard vs Standard Cent

**Base de cálculo verificada:**
- `fixed_stop_loss_pct = 0.0016` (0.16%). A un tipo de cambio de referencia estándar de `~1.0800` (rango `1.05–1.10`), `0.16%` equivale a **~17.3 pips** (`16.8–17.6 pips`).
- Contrato Exness Standard: `1 lote = 100,000 EUR` (`0.01 lot = $0.10/pip`; `0.02 lot = $0.20/pip`).
- Contrato Exness Standard Cent: `1/100` de Standard (`0.01 lot cent = $0.001/pip`).
- Config actual: `min_trade_volume_lots = 0.02`, `trade_volume_lots = 0.04`, `demo_risk_sized_lots = true` (nota: en ZBR el `AvgL` fue `-$16.32` debido al escalado dinámico del balance demo).

| Capital | Standard `0.02 lot` (Actual) SL ≈ `$3.46` | Standard `0.01 lot` (Mín. broker) SL ≈ `$1.73` | Standard Cent (Riesgo objetivo `1.5%`–`2.0%`) | Veredicto de Viabilidad |
| :--- | :---: | :---: | :---: | :--- |
| **$50** | `6.9%` / trade | `3.46%` / trade | `$0.75–$1.00` (`0.43–0.58 lots cent`) | **Standard: NO recomendado** (>3%). **Standard Cent: ÓPTIMO.** |
| **$100** | `3.46%` / trade | `1.73%` / trade | `$1.50–$2.00` (`0.87–1.16 lots cent`) | **Standard a `0.01` fijo: VIABLE** (1.73%). **Standard Cent: ÓPTIMO.** |
| **$200** | `1.73%` / trade | `0.87%` / trade | `$3.00–$4.00` (`1.73–2.31 lots cent`) | **Standard a `0.01`–`0.02`: VIABLE.** **Standard Cent: ÓPTIMO.** |

- **Ventaja clave frente a `XAUUSDm`:** `EURUSDm` es el **único par de los tres que ya es viable en cuenta Standard desde $100** si se corrige `min_trade_volume_lots` a `0.01` y se impone un tope monetario `max_initial_loss_usd` (≤ $2.00 en $100; ≤ $4.00 en $200). Para **$50**, sigue siendo obligatorio usar **Standard Cent**.

---

## 7. Condiciones de Abstención (No-Trade Rules)

1. **Sesión Asiática / Rollover (`18:00–02:59` Lima / `23:00–07:59` UTC):** Abstenerse por baja eficiencia demostrada (`+$0.21/trade` en Noche Lima) y ampliación de spread en rollover.
2. **Noticias macro USD y EUR de alto impacto:** ±15 min antes y después de FOMC, NFP, CPI US, tasas BCE y CPI Eurozona.
3. **Spread elevado:** Rechazar entradas si el spread supera **2.0 pips** (`~0.00018–0.00020`, mucho más estricto que el `0.0008` actual).
4. **Rango muerto / compresión extrema:** Si el ATR M5 cae por debajo del percentil 20 de la sesión (evita ser barrido por spread en mercados planos).
5. **Exposición correlacionada duplicada:** Si ya existe una posición desprotegida en `EURJPYm` en la misma dirección del EUR, evitar duplicar riesgo sobre la misma divisa base (`correlation_guard_enabled` debe agrupar correctamente `EURUSDm` y `EURJPYm`).

---

## 8. Hipótesis de Mejora (Para Validación Experimental)

1. **H1 — Reparar la geometría de salida (BE + TP + Trailing):** Ajustar `breakeven_trigger_pct` de `0.0024` a `0.0012–0.0014` (~0.8R) y `trailing_activation_pct` de `0.015` a `0.0020` (o ampliar `take_profit_pct` a `0.0032` dejando el ladder cerrar 50% en `0.0020` y el resto correr por estructura/trailing) para elevar el `Payoff Ratio` desde `0.51x` hacia `>= 1.0x`.
2. **H2 — Recorte de sesión nocturna:** Bloquear `18:00–03:59` Lima (`23:00–08:59` UTC) y evaluar reapertura parcial de `12:00–13:59` Lima (cierre de Londres) si el backtest confirma el edge visto en Tarde (`+$3.79/trade`, `n=5`).
3. **H3 — Ajuste de lote mínimo y tope monetario:** Reducir `min_trade_volume_lots` de `0.02` a `0.01` y fijar `max_initial_loss_usd` al 1.5%–2.0% del capital, además de `loss_reentry_cooldown_minutes: 10–15`.
4. **H4 — Endurecer filtro de spread:** Bajar `spread_limit_pct` en `EURUSDm` de `0.0008` a `0.0002` (~2 pips) para proteger la expectativa.

---

## 9. Backtesting Requerido Antes de Capital Real

1. **Validación bidireccional obligatoria (LONG vs SHORT):** Dado que el 95% de los trades actuales fueron `SHORT`, es **indispensable** probar `zone_bos_retest` sobre al menos 12–18 meses históricos de `EURUSDm` que incluyan tramos claramente alcistas, bajistas y laterales (≥ 300 trades totales, ≥ 100 LONG y ≥ 100 SHORT).
2. **Prueba de sensibilidad al Payoff:** Verificar que la estrategia siga siendo rentable si el `WR` cae de `80.5%` a un escenario conservador de `55%–60%` tras reparar `breakeven_trigger_pct` y `trailing_activation_pct`.
3. **Análisis horario fino (Londres 03:00–07:00 Lima vs. Solapamiento 07:00–11:59 Lima vs. Tarde NY 12:00–15:59 Lima):** Confirmar si el bloqueo actual `17:00–22:59 UTC` está recortando horas buenas en `EURUSDm`.
4. **Costos reales:** Simular con spread real por hora de Exness Standard + slippage de 0.3–0.5 pips.
5. **Criterios de aprobación (Go/No-Go):** `PF >= 1.40` en ambos lados (`LONG` y `SHORT` ≥ 1.15 por separado), `Payoff >= 0.90x`, `MaxDD <= 12%`, `Expectancy >= +0.15R`.

---

## 10. Recomendación Explícita

> **DECISIÓN: MANTENER Y OPTIMIZAR** (Activo principal de Forex en Demo / Standard Cent, y viable en Standard desde $100 con `0.01` lot tras corregir parámetros).

- **Justificación:** `EURUSDm` lidera el portafolio en `PF (2.11)`, `WR (80.5%)`, `Expectancy (+$1.26)`, menor `MaxDD ($23.94)`, menor `MaxL (2)`, ejecución limpia sin desyncs críticos y única curva sin sesiones en pérdida.
- **Condición obligatoria antes de escalar a real:** Corregir el bug `breakeven_trigger_pct (0.0024)` / `trailing_activation_pct (0.015)`, recortar sesión nocturna y comprobar en backtest que el edge **no es un artefacto exclusivo de una semana bajista (95% SHORT)**.
