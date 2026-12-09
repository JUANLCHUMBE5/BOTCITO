# 04 — Análisis Especializado: USTECm (Nasdaq 100 CFD)

- **Especialista:** `ustec-specialist`
- **Activo:** `USTECm` (Exness Demo Standard — `forex_cfd`, `margin_mode: hedging`)
- **Estrategia actual:** `zone_bos_retest` (ZBR) en `timeframe: 1m` con confirmación HTF/LTF
- **Fuentes verificadas:** [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt) y [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L399-L430)
- **Veredicto ejecutivo:** **OPTIMIZAR Y RESTRINGIR** *(mantener activo únicamente bajo restricción direccional LONG-only temporal, corrección de `breakeven_trigger_pct`, límite duro de pérdida inicial y ajuste de tamaño de posición para capital pequeño).*

---

## 1. Resumen de Métricas de Rendimiento

| Métrica | Período NOV26–DEC03 (8 días) | Período DEC02–DEC03 (ZBR actual) | Lectura Técnica |
| :--- | :---: | :---: | :--- |
| **Operaciones (n)** | 71 | 15 | Muestra moderada en 8d; muestra pequeña en ZBR (no concluyente aún). |
| **Rentabilidad Neta** | **+$59.53** | **+$30.92** | Único índice US rentable en ambos períodos y #1 neto en 8 días. |
| **Profit Factor (PF)** | **1.41** | **1.51** | Edge positivo consistente en agregado, pero altamente sesgado por dirección. |
| **Expectancy (Exp)** | **+$0.84 / trade** | **+$2.06 / trade** | Positiva en ambos cortes; mejora en ZBR a costa de mayor dispersión por trade. |
| **Win Rate (WR)** | **66.2%** | **73.3%** | Alto, indispensable para compensar la asimetría negativa de payoff. |
| **Avg Win (AvgW)** | +$4.38 | +$8.31 | Crece 1.9x en ZBR. |
| **Avg Loss (AvgL)** | -$6.09 | -$15.13 | Crece 2.48x en ZBR — **alerta crítica de riesgo de cola**. |
| **Payoff Ratio (AvgW / \|AvgL\|)** | **0.72** | **0.55** | Asimetría negativa: en ZBR una pérdida borra **1.82** ganancias promedio. |
| **WR de Equilibrio** | 58.2% | 64.5% | Margen de seguridad de +8.0 pp (8d) y +8.8 pp (ZBR). |
| **Max Drawdown (MaxDD)** | **$67.24** | **$48.38** | Supera el beneficio neto en ambos cortes (`Ret/DD = 0.89` en 8d, `0.64` en ZBR). |
| **Máx. Pérdidas Consecutivas (MaxL)** | **4** | **2** | Moderado; con `AvgL` de ZBR (-$15.13), 4 pérdidas seguidas equivalen a -$60.52. |

---

## 2. Desglose Direccional: LONG vs SHORT

| Dirección | NOV26–DEC03 (n / WR / Net / PF) | DEC02–DEC03 ZBR (n / WR / Net / PF) | Diagnóstico |
| :--- | :---: | :---: | :--- |
| **LONG** | n=52 \| WR=78.8% \| **+$135.28** \| **PF=3.60** | n=11 \| WR=90.9% \| **+$81.62** \| **PF=38.96** | **Motor de alfa real.** 73.2% de los trades en 8d y 100% de la rentabilidad neta. |
| **SHORT** | n=19 \| WR=31.6% \| **-$75.75** \| **PF=0.20** | n=4 \| WR=25.0% \| **-$50.70** \| **PF=0.13** | **Fuga estructural de capital.** Destruye el 56% de las ganancias LONG en 8d y el 62% en ZBR. |

**Conclusión direccional:** `USTECm` presenta un sesgo estructural alcista marcado durante la ventana analizada y la lógica actual de entrada corta (`zone_bos_retest` + M1) entra sistemáticamente contra el flujo comprador del Nasdaq 100. Deshabilitar o restringir severamente los SHORT en `USTECm` habría elevado el PnL neto de 8 días de `+$59.53` a `+$135.28` (+127%) y el de ZBR de `+$30.92` a `+$81.62` (+164%).

---

## 3. Análisis de Horarios y Sesiones (America/Lima, UTC-5)

### Desglose propio de USTECm (NOV26–DEC03)
| Sesión (America/Lima) | n | PnL Neto | PnL / Trade | Evaluación |
| :--- | :---: | :---: | :---: | :--- |
| **Madrugada (00:00–04:59)** | 3 | +$3.26 | +$1.09 | Muestra insuficiente (`n=3`). Baja liquidez y mayor riesgo de ensanchamiento de spread. |
| **Mañana (05:00–11:59)** | 28 | +$17.35 | +$0.62 | **Positiva y estable.** Cubre apertura europea tardía y apertura cash NY (08:30–11:59 Lima). |
| **Tarde (12:00–17:59)** | 4 | **-$13.25** | **-$3.31** | **Peor sesión.** Coincide con `blocked_utc_hours: [17..22]` (12:00–17:59 Lima). |
| **Noche (18:00–23:59)** | 36 | **+$52.17** | **+$1.45** | **Mejor sesión individual de USTECm** (87.6% del PnL neto), en contraste con el Top 6 agregado que pierde -$21.99 en Noche. |

### Cruce con el comportamiento horario del Top 6 y `blocked_utc_hours`
- **Configuración actual:** `blocked_utc_hours: [17, 18, 19, 20, 21, 22]` bloquea exactamente **12:00–17:59 Lima** (la sesión Tarde donde `USTECm` perdió `-$13.25`). La presencia de `n=4` en Tarde dentro de NOV26–DEC03 corresponde a operativas previas a la activación del bloqueo o cierres diferidos de posiciones abiertas antes de las 12:00 Lima.
- **Horarios pico del portafolio Top 6 en Mañana:** 05:00–08:59 Lima (`+$151.27` combinados, PF 1.34–4.03) y 11:00–11:59 Lima (`+$64.59`, PF 2.41).
- **Franjas de peligro en el portafolio Top 6:** 09:00–10:59 Lima (`-$49.76` combinados; 10:00–10:59 tiene PF 0.48), 12:00–14:59 Lima (`-$59.63`), y 22:00–23:59 Lima (`-$27.78`). Aunque `USTECm` fue rentable en Noche (`+$52.17`), se requiere desglose hora por hora específico de `USTECm` para validar si el alfa nocturno ocurre en 18:00–21:59 Lima (futuros Globex/Asia) y evitar 22:00–00:59 Lima.

---

## 4. Temporalidades y Auditoría de Parámetros (`config/settings.json`)

- **Temporalidad base:** `1m` (`poll_interval_seconds: 2`) con `strategy_mode: "zone_bos_retest"`, `confluence_enabled: true`, `require_htf_ltf_confirmation: true`.
- **Confirmación M1 excepcional:** `exceptional_m1_body_atr_ratio: 0.85`, `exceptional_m1_volume_ratio: 1.2`, `exceptional_m1_requires_both_higher_timeframes: true`.
- **Hallazgos críticos en `symbol_overrides.USTECm` (líneas 399–430):**
  1. **`breakeven_trigger_pct: 0.05` (5.0%) — ERROR DE CALIBRACIÓN CRÍTICO:** Un movimiento del 5% en Nasdaq 100 (~1,360 puntos sobre ~27,210) es prácticamente inalcanzable en operativa intradía M1. El breakeven está **funcionalmente desactivado**, dejando operaciones ganadoras sin protección hasta revertirse al SL.
  2. **`trailing_activation_pct: 0.015` (1.5%) y `trailing_distance_pct: 0.004` (0.40%):** Activar trailing recién tras +1.5% (~408 puntos) es irreal para M1; nunca protege beneficios intermedios.
  3. **`take_profit_pct: 0.0`:** Sin objetivo fijo; depende del `take_profit_ladder` global (cierra 50% en `+0.25%`) y del `profit_lock_activation_usd: 45.0` / `floor: 30.0`, umbrales desproporcionados para cuentas pequeñas.
  4. **`fixed_stop_loss_pct: 0.004` (0.40%) con `max_initial_loss_usd: 0.0`:** Un SL de 0.40% (~108.8 puntos a 27,210) sin tope monetario duro explica por qué `AvgL` saltó a `-$15.13` en ZBR.
  5. **Cooldowns en cero:** `reentry_cooldown_minutes: 0.0` y `loss_reentry_cooldown_minutes: 0.0`, permitiendo reentradas inmediatas tras pérdidas.

---

## 5. Costos, Fricción y Riesgo Operativo

- **Límites configurados:** `spread_limit_pct: 0.0008` (0.08% ≈ 21.8 pts a 27,210), `slippage_limit_pct: 0.0012` (0.12%), `cost_buffer_multiplier: 1.5`, `open_fee_rate: 0.0`, `funding_fee_rate_per_4h: 0.0`.
- **Incidencia `exchange_desync_closed`:** `USTECm` figura en el Top 10 de peores outliers forenses: `2026-12-01 08:16:09 | mode=demo | USTECm | CLOSE_LONG | qty=0.13 | price=27210.01 | pnl=-$14.48`. Confirma vulnerabilidad a desincronización de cierres con MT5 y slippage/cierre tardío.
- **Bloqueo de datos verificado:** La Sección 6 de `DATA_SNAPSHOT.txt` (`ESPECIFICACIONES REALES MT5 — EXNESS DEMO STANDARD`) está **vacía**. No se dispone del `contract_size`, `tick_value`, `spread` promedio real ni `swap` de `USTECm` en el snapshot; cualquier cálculo exacto de riesgo por lote mínimo debe validarse directamente contra `mt5.symbol_info("USTECm")` antes de operar capital real.

---

## 6. Riesgo Efectivo en Cuentas de $50 / $100 / $200

Con `demo_risk_sized_lots: true`, `trade_volume_lots: 0.18` (referencia), `min_trade_volume_lots: 0.02`, y resultados observados en demo (`AvgL=-$6.09` en 8d; `AvgL=-$15.13` en ZBR; `MaxDD=$67.24` en 8d / `$48.38` en ZBR):

| Capital | Riesgo Sano (1%–2%) | `AvgL` ZBR ($15.13) como % Cuenta | `MaxDD` 8d ($67.24) como % Cuenta | Viabilidad con Config Actual |
| :---: | :---: | :---: | :---: | :--- |
| **$50** | $0.50 – $1.00 / trade | **30.3%** | **134.5% (Ruina)** | **INVIABLE.** Un solo SL promedio de ZBR destruye un tercio de la cuenta. |
| **$100** | $1.00 – $2.00 / trade | **15.1%** | **67.2% (Crítico)** | **INVIABLE.** Requiere +205% de retorno para recuperar el MaxDD observado. |
| **$200** | $2.00 – $4.00 / trade | **7.6%** | **33.6% (Alto)** | **NO APTO sin recorte de riesgo.** Supera el umbral sano de 2% por operación. |

**Referencia Monte Carlo (`DATA_SNAPSHOT.txt`, 2,000 simulaciones, 100 trades):**
- Con la expectativa actual del portafolio ZBR (`+0.023R/trade`), arriesgar 2% genera `P95_DD ≈ 25.4%–26.0%` y `Prob(DD>=30%) ≈ 1.2%–1.4%`.
- Con la expectativa filtrada tipo `POST_FILTRO_LONG_LIKE` (`+0.214R/trade`, representativa del perfil LONG de `USTECm`), arriesgar **1.0%–2.0%** en $50/$100/$200 produce `P95_DD` de **5.8%–11.8%** y **`Prob(DD>=30%) = 0.0%`**.
- **Condición crítica de lote mínimo:** Debe verificarse en MT5 cuánto USD representa `fixed_stop_loss_pct: 0.004` al lote mínimo de `0.02` (y si Exness permite `0.01`). Si el riesgo en USD al lote mínimo excede el 2% del capital ($1 en $50, $2 en $100, $4 en $200), `USTECm` **no puede operarse en ese tramo de capital** sin reducir SL o migrar a cuenta Cent / mayor capital.

---

## 7. Condiciones de Abstención (Cuándo NO Operar USTECm)

1. **Señales SHORT sin filtro macro bajista confirmado** (mientras PF SHORT sea 0.13–0.20).
2. **Sesión Tarde (12:00–17:59 Lima / 17:00–22:59 UTC)** — mantener `blocked_utc_hours: [17..22]`.
3. **Madrugada (00:00–04:59 Lima)** y cierre tardío (22:00–23:59 Lima) si el spread excede 1.5x su mediana o falta liquidez.
4. **Ventanas macroeconómicas US** (`macro_shield_enabled: true`, ±15 min en CPI, NFP, FOMC, PCE, GDP) y los primeros 5–10 minutos de la apertura cash de Wall Street (08:30–08:40 Lima / 09:30–09:40 NY) si hay picos de volatilidad/spread.
5. **Cuando el riesgo monetario efectivo al lote mínimo supere el 2% del balance** o cuando `circuit_breaker_daily_loss_pct` (actualmente en 0.0) alcance un límite sano de 4%–5% diario.
6. **Si ya existe otra posición abierta en índices US** (aunque se recomienda desactivar `US500m` y `US30m`, dejando a `USTECm` como único representante del bucket).

---

## 8. Hipótesis de Mejora

1. **H1 — Restricción direccional (LONG-only o filtro HTF estricto para SHORT):** Exigir tendencia bajista alineada en H1 + M15 (estructura LH/LL + precio bajo EMA) y `min_entry_score >= 70` para habilitar cualquier SHORT; en el corto plazo, probar LONG-only.
2. **H2 — Reparación de gestión de salida (BE + Trailing + TP):**
   - Corregir `breakeven_trigger_pct` de `0.05` (5.0%) a un rango realista de `0.0018–0.0022` (0.18%–0.22%).
   - Reducir `trailing_activation_pct` de `0.015` a `0.0030–0.0040` con `trailing_distance_pct: 0.0015–0.0020`.
   - Evaluar `take_profit_pct` explícito (`0.0050–0.0060`, R:R ≥ 1.25–1.50 respecto al SL) para mejorar el Payoff Ratio desde `0.55` hacia `>= 1.0`.
3. **H3 — Control estricto de riesgo por trade y cooldowns:**
   - Activar `max_initial_loss_usd` proporcional al capital (1%–2%) y `circuit_breaker_daily_loss_pct` (4%–5%).
   - Establecer `loss_reentry_cooldown_minutes: 10–15` para evitar reentradas emocionales/algorítmicas en barridas de liquidez.
4. **H4 — Concentración del bucket de Índices US:** Designar a `USTECm` como el único índice US activo del portafolio (eliminando la competencia de `US500m` y `US30m` en el `correlation_guard`).

---

## 9. Backtesting Requerido

Antes de promover cambios a demo extendido o real:
- **Muestra mínima:** ≥ 150–200 trades en `USTECm` cubriendo al menos 3 meses de datos M1 + M15 + H1 (incluyendo semanas alcistas, laterales y correcciones bajistas del Nasdaq 100).
- **Validación Walk-Forward / Out-of-Sample (OOS):** División 70% In-Sample / 30% OOS, incorporando spread variable real de Exness, slippage conservador (≥ 2–4 puntos) y auditoría de cierres por vela.
- **Pruebas A/B obligatorias:**
  1. Baseline ZBR actual vs LONG-only vs SHORT con filtro HTF estricto.
  2. `breakeven_trigger_pct` (0.05 actual vs 0.0018 / 0.0022 / 0.0025) y impacto sobre `AvgW`, `AvgL` y `PF`.
  3. Desglose horario 00–23 Lima exclusivo de `USTECm` para confirmar si Noche (18–23 Lima) mantiene alfa OOS.
- **Criterios de aprobación (Go/No-Go):** `PF OOS >= 1.35`, `Payoff Ratio >= 0.90`, `Expectancy >= +0.15R/trade`, `MaxDD <= 15%` con riesgo del 1.5%/trade, y verificación previa de especificaciones MT5 (`contract_size`, `volume_min`, `tick_value`).

---

## 10. Recomendación Explícita

> **DECISIÓN: OPTIMIZAR Y RESTRINGIR (MANTENER ACTIVO COMO ÚNICO ÍNDICE US TRAS AJUSTES).**
>
> `USTECm` es el único índice estadounidense con ventaja estadística positiva demostrada en ambos períodos (`+$59.53`, PF 1.41 en 8d; `+$30.92`, PF 1.51 en ZBR), sostenida por un desempeño sobresaliente en LONG (PF 3.60 y 38.96). No obstante, **no debe operarse en cuenta real ni en capital de $50–$200 con la configuración actual** debido al `breakeven_trigger_pct` roto (`0.05`), la fuga masiva en SHORT (`-$75.75`), la ausencia de `max_initial_loss_usd` y el `AvgL` desproporcionado (`-$15.13` en ZBR). Prioridad alta para optimización y backtesting.
