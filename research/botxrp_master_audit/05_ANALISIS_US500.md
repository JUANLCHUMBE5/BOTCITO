# 05 — Análisis Especializado: US500m (S&P 500 CFD)

- **Especialista:** `us500-specialist`
- **Activo:** `US500m` (Exness Demo Standard — `forex_cfd`, `margin_mode: hedging`)
- **Estrategia actual:** `zone_bos_retest` (ZBR) en `timeframe: 1m` con confirmación HTF/LTF
- **Fuentes verificadas:** [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt) y [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L620-L651)
- **Veredicto ejecutivo:** **DESACTIVAR EXPERIMENTALMENTE** *(expectancy negativa en ambos períodos, peor MaxDD y peor PnL ZBR de todo el Top 6, asimetría de payoff destructiva 0.32–0.35, sobreoperación crónica y redundancia correlacionada con `USTECm`).*

---

## 1. Resumen de Métricas de Rendimiento

| Métrica | Período NOV26–DEC03 (8 días) | Período DEC02–DEC03 (ZBR actual) | Lectura Técnica |
| :--- | :---: | :---: | :--- |
| **Operaciones (n)** | **89** *(máximo del Top 6)* | 11 | Sobreoperación severa en 8d (27.1% de todos los trades del Top 6). |
| **Rentabilidad Neta** | **-$13.18** | **-$59.90** *(peor del Top 6)* | Destructor neto de capital; en ZBR anula casi todo el alfa de XAU/USTEC. |
| **Profit Factor (PF)** | **0.91** | **0.42** | Por debajo de 1.0 en ambos cortes; colapso severo bajo ZBR. |
| **Expectancy (Exp)** | **-$0.15 / trade** | **-$5.45 / trade** | Expectativa negativa persistente y acelerada en ZBR. |
| **Win Rate (WR)** | **74.2%** | **54.5%** | Ilusión de acierto en 8d: incluso ganando 3 de cada 4 trades, pierde dinero. |
| **Avg Win (AvgW)** | +$2.10 | +$7.34 | Ganancias recortadas prematuramente. |
| **Avg Loss (AvgL)** | -$6.60 | **-$20.79** | Pérdidas descontroladas; en ZBR casi triplica al `AvgW`. |
| **Payoff Ratio (AvgW / \|AvgL\|)** | **0.32** | **0.35** | **Asimetría fatal:** 1 pérdida borra **2.83 a 3.14** ganancias promedio. |
| **WR de Equilibrio** | **75.9%** | **73.9%** | Umbral estadísticamente insostenible en trading intradía real. |
| **Max Drawdown (MaxDD)** | **$78.99** *(peor del Top 6)* | **$78.99** *(peor del Top 6)* | El drawdown más profundo de toda la cartera. |
| **Máx. Pérdidas Consecutivas (MaxL)** | **5** | **4** | En ZBR, 4 pérdidas seguidas al `AvgL` equivalen a -$83.16. |

---

## 2. Desglose Direccional: LONG vs SHORT

| Dirección | NOV26–DEC03 (n / WR / Net / PF) | DEC02–DEC03 ZBR (n / WR / Net / PF) | Diagnóstico |
| :--- | :---: | :---: | :--- |
| **LONG** | n=70 \| WR=77.1% \| +$8.43 \| PF=1.07 | n=8 \| WR=62.5% \| **-$31.60** \| **PF=0.58** | Marginal en 8d (solo +$0.12/trade); **negativo en ZBR**. |
| **SHORT** | n=19 \| WR=63.2% \| **-$21.61** \| **PF=0.46** | n=3 \| WR=33.3% \| **-$28.30** \| **PF=0.02** | **Destructivo en ambos cortes.** En ZBR prácticamente pérdida total por trade. |

**Conclusión direccional:** A diferencia de `USTECm` (donde LONG compensa holgadamente), `US500m` **no tiene edge en ninguna dirección bajo ZBR**: pierde `-$31.60` en LONG y `-$28.30` en SHORT. Incluso en la ventana de 8 días, 70 trades LONG apenas produjeron `+$8.43` (PF 1.07), insuficiente para justificar el riesgo asumido (`MaxDD=$78.99`).

---

## 3. Análisis de Horarios y Sesiones (America/Lima, UTC-5)

### Desglose propio de US500m (NOV26–DEC03)
| Sesión (America/Lima) | n | PnL Neto | PnL / Trade | Evaluación |
| :--- | :---: | :---: | :---: | :--- |
| **Madrugada (00:00–04:59)** | 5 | +$2.36 | +$0.47 | Muestra mínima, no significativa. |
| **Mañana (05:00–11:59)** | **42** | **-$11.02** | -$0.26 | Sobreoperación masiva con resultado negativo (en contraste con el Top 6 que gana `+$166.10` en Mañana). |
| **Tarde (12:00–17:59)** | 10 | **+$14.60** | +$1.46 | Única sesión con rendimiento positivo claro — **actualmente bloqueada por `blocked_utc_hours`**. |
| **Noche (18:00–23:59)** | 32 | **-$19.12** | -$0.60 | **Peor sesión.** Alta frecuencia en liquidez nocturna con drenaje constante. |

### Contradicción operativa con `blocked_utc_hours`
- `US500m` tiene configurado `blocked_utc_hours: [17, 18, 19, 20, 21, 22]` (12:00–17:59 Lima), bloqueando precisamente **Tarde** (`+$14.60`) mientras deja abiertas **Mañana** (`-$11.02`) y **Noche** (`-$19.12`), donde acumula 74 trades y `-$30.14` de pérdida combinada.
- Este desacople confirma que aplicar un filtro horario genérico de portafolio a `US500m` agrava su desempeño en lugar de mejorarlo.

---

## 4. Temporalidades y Auditoría de Parámetros (`config/settings.json`)

- **Temporalidad base:** `1m` con `zone_bos_retest` y confirmación HTF/LTF. El S&P 500 es estructuralmente más ruidoso y *mean-reverting* en M1 que el Nasdaq 100, generando frecuentes barridas de zonas (*stop hunts*) antes de continuar tendencia.
- **Hallazgos críticos en `symbol_overrides.US500m` (líneas 620–651):**
  1. **`trade_volume_lots: 0.5` — SOBREDIMENSIONAMIENTO EXTREMO:** Es **2.78x** el lote configurado en `USTECm`/`US30m` (`0.18`) y **12.5x** el de FX/Oro (`0.04`). Aunque `demo_fixed_lot_enabled: false` y `demo_risk_sized_lots: true`, el parámetro refleja un sesgo de tamaño agresivo y representa un riesgo severo ante cualquier fallback.
  2. **Trampa de Payoff (0.32–0.35):** `fixed_stop_loss_pct: 0.004` (0.40%) combinado con `breakeven_trigger_pct: 0.0015` (0.15%) y `take_profit_ladder` (50% en `0.25%`) corta las ganadoras con micro-beneficios (`AvgW: +$2.10` en 8d) mientras las perdedoras recorren todo el 0.40% (`AvgL: -$6.60` en 8d; `-$20.79` en ZBR).
  3. **`trailing_activation_pct: 0.015` (1.5%):** Un desplazamiento de 1.5% intradía en S&P 500 es un evento de cola; el trailing nunca actúa en operativa normal.
  4. **`max_initial_loss_usd: 0.0` y cooldowns en `0.0`:** Sin freno monetario por operación ni enfriamiento tras pérdida (`loss_reentry_cooldown_minutes: 0.0`), permitiendo 89 entradas en 8 días.
  5. **`portfolio_priority_bonus: 4`:** Otorga prioridad positiva en el motor de portafolio a un activo con expectativa negativa, compitiendo por cupo con `USTECm` bajo `correlation_guard_enabled: true` (`max_unprotected_per_bucket: 1`).

---

## 5. Costos, Fricción y Riesgo Operativo

- **Límites configurados:** `spread_limit_pct: 0.0008`, `slippage_limit_pct: 0.0012`, `cost_buffer_multiplier: 1.5`, `open_fee_rate: 0.0`, `funding_fee_rate_per_4h: 0.0`.
- **Impacto implícito de costos:** En un activo donde `AvgW` en 8 días fue apenas `+$2.10` sobre 89 trades, cualquier fricción de spread y slippage en M1 (especialmente en Noche, `n=32`) erosiona directamente la expectativa y empuja el PF por debajo de 1.0.
- **Incidencia `exchange_desync_closed`:** `US500m` no aparece en el Top 10 de peores outliers de desincronización, lo que demuestra que sus pérdidas (`-$59.90` en ZBR) **no son un artefacto técnico sino una pérdida genuina de estrategia**.
- **Bloqueo de datos verificado:** La Sección 6 de `DATA_SNAPSHOT.txt` (`ESPECIFICACIONES REALES MT5`) está **vacía**. No constan `contract_size`, `tick_value` ni spread real de `US500m` en el snapshot; deben consultarse en MT5 si alguna vez se reevalúa el símbolo.

---

## 6. Riesgo Efectivo en Cuentas de $50 / $100 / $200

Con los resultados reales observados (`AvgL=-$6.60` en 8d; `AvgL=-$20.79` en ZBR; `MaxDD=$78.99` en ambos períodos; `MaxL=5` en 8d / `4` en ZBR):

| Capital | Riesgo Sano (1%–2%) | `AvgL` ZBR ($20.79) como % Cuenta | `MaxDD` ($78.99) como % Cuenta | Viabilidad |
| :---: | :---: | :---: | :---: | :--- |
| **$50** | $0.50 – $1.00 / trade | **41.6%** | **158.0% (Quiebra total)** | **INVIABLE.** 2 pérdidas de ZBR liquidan la cuenta. |
| **$100** | $1.00 – $2.00 / trade | **20.8%** | **79.0% (Crítico)** | **INVIABLE.** Drawdown casi terminal; requiere +376% para recuperar. |
| **$200** | $2.00 – $4.00 / trade | **10.4%** | **39.5% (Inaceptable)** | **INVIABLE.** Supera en 5x el riesgo sano por operación. |

**Impacto en portafolio y capital pequeño:** En el análisis Monte Carlo de `DATA_SNAPSHOT.txt`, mantener activos con expectativa negativa (como `US500m` en ZBR) degrada la serie global a `+0.023R/trade` (`P95_DD ≈ 25.4%–26.0%` al 2% de riesgo), mientras que depurar el portafolio eleva la serie a `+0.214R/trade` (`P95_DD ≈ 11.4%–11.8%`, `Prob(DD>=30%) = 0.0%`). Operar `US500m` en cuentas de $50–$200 destruye la viabilidad matemática del sistema.

---

## 7. Condiciones de Abstención (Cuándo NO Operar US500m)

1. **Abstención total en producción y demo principal** mientras `PF < 1.0` y `Payoff Ratio < 0.80`.
2. **Prohibición absoluta de operar simultáneamente con `USTECm`** (alta correlación intra-índice; duplica riesgo sistemático US sin diversificación real).
3. **No operar en M1 con `fixed_stop_loss_pct: 0.004` y `breakeven_trigger_pct: 0.0015`** (combinación asimétrica comprobada).
4. **No operar en Noche (18:00–23:59 Lima) ni Mañana (05:00–11:59 Lima)** bajo la lógica ZBR actual (`-$30.14` combinados en 74 trades).
5. **No operar en cuentas de $50–$200** dado el tamaño de `AvgL` (`-$20.79`) y `MaxDD` (`$78.99`).

---

## 8. Hipótesis de Mejora (Solo para Investigación Offline / Sandbox)

Si en el futuro se quisiera rescatar `US500m` fuera de producción:
1. **H1 — Cambio de temporalidad de ejecución a M5/M15:** Filtrar el ruido M1 del S&P 500 reduciendo drásticamente la frecuencia (de ~11 trades/día a 1–2 setups A+ por día).
2. **H2 — Rebalanceo de R:R (SL ajustado + TP fijo ≥ 1.5R):** Reducir `fixed_stop_loss_pct` a `0.0020–0.0025` (acorde a la volatilidad real del S&P 500 vs Nasdaq), retrasar el breakeven (`>= 0.0020`) y fijar `take_profit_pct >= 0.0035` para llevar el Payoff Ratio de `0.35` a `>= 1.20`.
3. **H3 — Eliminar el sobredimensionamiento y añadir cooldowns:** Bajar `trade_volume_lots` de `0.5` a `0.02–0.05`, establecer `max_initial_loss_usd` estricto y `loss_reentry_cooldown_minutes: 20–30`.
4. **H4 — Enfoque por sesión NY Cash (08:30–11:30 / 12:00–15:00 Lima):** Investigar por qué Tarde (`12:00–17:59 Lima`) fue la única sesión rentable (`+$14.60`) y validar si el edge real de `US500m` vive en la segunda mitad de la sesión de Nueva York.

---

## 9. Backtesting Requerido (Previo a Cualquier Reactivación)

`US500m` **no debe reactivarse** hasta superar un protocolo completo:
- **Dataset:** ≥ 6 meses de histórico M1/M5/M15 en Exness `US500m`, con mínimo **200 trades** en validación Out-of-Sample.
- **Pruebas obligatorias:**
  1. Comparativa de correlación de retornos diarios/por trade vs `USTECm` (verificar si añade *Sharpe incremental* al portafolio o solo duplica drawdown).
  2. Grid de R:R (`SL` 0.20%–0.30%, `TP` 0.35%–0.60%, sin corte prematuro de BE).
  3. Segmentación horaria completa 00–23 Lima (incluyendo desbloqueo experimental de 12:00–15:00 Lima).
- **Criterios de reactivación (Go/No-Go):** `PF OOS >= 1.30`, `Payoff Ratio >= 1.0`, `Expectancy >= +0.15R/trade`, `MaxDD <= 12%` al 1.5% de riesgo, y contribución positiva al ratio Retorno/Drawdown combinado con `USTECm`.

---

## 10. Recomendación Explícita

> **DECISIÓN: DESACTIVAR EXPERIMENTALMENTE (`execution_enabled: false`).**
>
> `US500m` es el mayor foco de destrucción de capital del portafolio en la estrategia ZBR actual (`-$59.90`, PF `0.42`, `Exp=-$5.45/trade`, `MaxDD=$78.99`), presenta expectativa negativa también en la ventana de 8 días (`-$13.18`, PF `0.91`), sufre una asimetría de payoff insostenible (`0.32–0.35`), sobreopera (`n=89`) y duplica la exposición de índices US ya cubierta de forma rentable por `USTECm`. Debe quedar desactivado hasta demostrar edge positivo en backtesting OOS independiente.
