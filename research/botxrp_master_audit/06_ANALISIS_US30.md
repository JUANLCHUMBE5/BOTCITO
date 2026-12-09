# 06 — Análisis Especializado: US30m (Dow Jones 30 CFD)

- **Especialista:** `us30-specialist`
- **Activo:** `US30m` (Exness Demo Standard — `forex_cfd`, `margin_mode: hedging`)
- **Estrategia actual:** `zone_bos_retest` (ZBR) en `timeframe: 1m` con confirmación HTF/LTF
- **Fuentes verificadas:** [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt) y [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L431-L462)
- **Veredicto ejecutivo:** **DESACTIVAR EXPERIMENTALMENTE** *(expectancy negativa en ambos períodos, PF < 0.80 consistente, peor Payoff Ratio en ZBR de todo el Top 6 con 0.28, muestra baja sin edge estadístico y competencia directa de cupo/prioridad contra `USTECm`).*

---

## 1. Resumen de Métricas de Rendimiento

| Métrica | Período NOV26–DEC03 (8 días) | Período DEC02–DEC03 (ZBR actual) | Lectura Técnica |
| :--- | :---: | :---: | :--- |
| **Operaciones (n)** | **33** *(menor del Top 6)* | 11 | Muestra reducida en ambos cortes; sin evidencia de ventaja estadística. |
| **Rentabilidad Neta** | **-$15.10** *(peor en 8d)* | **-$8.17** | Pérdida neta en ambos períodos. |
| **Profit Factor (PF)** | **0.80** | **0.76** | Consistentemente por debajo de 1.0 (empeora ligeramente en ZBR). |
| **Expectancy (Exp)** | **-$0.46 / trade** | **-$0.74 / trade** | Expectativa negativa que se profundiza en ZBR. |
| **Win Rate (WR)** | **45.5%** | **72.7%** | Falsa mejora en ZBR: sube el WR, pero colapsa el tamaño de ganancia vs pérdida. |
| **Avg Win (AvgW)** | +$4.02 | +$3.14 | Se reduce un 22% en ZBR. |
| **Avg Loss (AvgL)** | -$4.19 | **-$11.09** | Se multiplica por **2.65x** en ZBR. |
| **Payoff Ratio (AvgW / \|AvgL\|)** | **0.96** | **0.28** *(peor del Top 6 en ZBR)* | En ZBR, **1 sola pérdida borra 3.53 ganancias promedio**. |
| **WR de Equilibrio** | 51.0% | **77.9%** | Ni siquiera un WR de 72.7% alcanza para cubrir el desequilibrio de payoff. |
| **Max Drawdown (MaxDD)** | **$34.73** | **$31.89** | Drawdown persistente equivalente a >2x su pérdida neta de 8d. |
| **Máx. Pérdidas Consecutivas (MaxL)** | **6** *(2.º peor del Top 6)* | **1** | Racha de 6 pérdidas seguidas en 8d demuestra vulnerabilidad a mercados laterales. |

---

## 2. Desglose Direccional: LONG vs SHORT

| Dirección | NOV26–DEC03 (n / WR / Net / PF) | DEC02–DEC03 ZBR (n / WR / Net / PF) | Diagnóstico |
| :--- | :---: | :---: | :--- |
| **LONG** | n=22 \| WR=40.9% \| **-$22.69** \| **PF=0.59** | n=8 \| WR=75.0% \| **-$9.14** \| **PF=0.65** | **Foco principal de pérdida.** 66.7%–72.7% de los trades y PF < 0.65 en ambos cortes. |
| **SHORT** | n=11 \| WR=54.5% \| +$7.59 \| PF=1.38 | n=3 \| WR=66.7% \| +$0.97 \| PF=1.13 | Ligeramente positivo, pero con muestra diminuta (`n=11` y `n=3`), sin significancia estadística. |

**Conclusión direccional:** `US30m` exhibe un patrón inverso al de `USTECm`: falla sistemáticamente en LONG (`-$22.69`, PF 0.59 en 8d; `-$9.14`, PF 0.65 en ZBR), incluso cuando acierta el 75% de las veces en ZBR (6 ganadoras vs 2 perdedoras, pero las 2 pérdidas superan todas las ganancias). El lado SHORT (`+$7.59` en 11 trades; `+$0.97` en 3 trades) carece de volumen muestral suficiente para sostener una estrategia dedicada.

---

## 3. Análisis de Horarios y Sesiones (America/Lima, UTC-5)

### Desglose propio de US30m (NOV26–DEC03)
| Sesión (America/Lima) | n | PnL Neto | PnL / Trade | Evaluación |
| :--- | :---: | :---: | :---: | :--- |
| **Madrugada (00:00–04:59)** | 3 | -$3.75 | -$1.25 | Negativa (muestra mínima). |
| **Mañana (05:00–11:59)** | **21** | **-$11.78** | **-$0.56** | **Peor sesión.** Concentra el 63.6% de la operativa y el 78% de la pérdida neta. |
| **Tarde (12:00–17:59)** | 2 | -$4.40 | -$2.20 | Negativa (actualmente bloqueada por `blocked_utc_hours`). |
| **Noche (18:00–23:59)** | 7 | +$4.83 | +$0.69 | Única sesión positiva, pero con muestra muy baja (`n=7`). |

### Lectura operativa de sesiones
- Mientras el Top 6 gana `+$166.10` en **Mañana (05:00–11:59 Lima)**, `US30m` pierde `-$11.78` en esa misma franja (`n=21`).
- En 3 de las 4 sesiones del día (`Madrugada`, `Mañana` y `Tarde`) `US30m` registra pérdida neta. Mantenerlo activo durante la sesión Mañana solo introduce ruido y costo de oportunidad frente a los activos ganadores del portafolio (`XAUUSDm`, `EURJPYm`, `EURUSDm`, `USTECm`).

---

## 4. Temporalidades y Auditoría de Parámetros (`config/settings.json`)

- **Temporalidad base:** `1m` con `zone_bos_retest` y confirmación HTF/LTF (`exceptional_m1_body_atr_ratio: 0.85`, `volume_ratio: 1.2`).
- **Hallazgos críticos en `symbol_overrides.US30m` (líneas 431–462):**
  1. **`breakeven_trigger_pct: 0.001` (0.10%) — ASFIXIA DE GANADORAS:** Sobre un precio de ~50,771, 0.10% equivale a apenas ~50.8 puntos de Dow Jones. Mover el stop a breakeven/cerca de entrada tan rápido explica directamente por qué `US30m` en ZBR logra un WR de 72.7% pero con `AvgW` raquítico de `+$3.14`, mientras las operaciones que no alcanzan ese 0.10% corren hasta el SL completo de `0.40%` (`AvgL: -$11.09`, Payoff `0.28`).
  2. **`fixed_stop_loss_pct: 0.004` (0.40% ≈ 203 puntos) y `take_profit_pct: 0.0`:** Desproporcionado frente al `breakeven_trigger_pct` de 0.10% (relación 4:1 en contra de la gestión de salida).
  3. **`trailing_activation_pct: 0.015` (1.5% ≈ 761 puntos):** Inalcanzable en scalping M1.
  4. **`portfolio_priority_bonus: 5` — CONFLICTO GRAVE DE ASIGNACIÓN:** `US30m` tiene el **mismo bonus de prioridad (`5`) que `USTECm`**. Con `correlation_guard_enabled: true` y `max_unprotected_per_bucket: 1`, cada vez que `US30m` abre una posición (PF 0.76–0.80), **bloquea o compite directamente con `USTECm`** (PF 1.41–1.51), degradando la rentabilidad esperada del portafolio por costo de oportunidad.
  5. **`max_initial_loss_usd: 0.0`, `reentry_cooldown_minutes: 0.0`, `loss_reentry_cooldown_minutes: 0.0`:** Sin límite monetario duro por trade ni pausa tras rachas de pérdidas (`MaxL=6`).

---

## 5. Costos, Fricción y Riesgo Operativo

- **Límites configurados:** `spread_limit_pct: 0.0008` (0.08% ≈ 40.6 puntos a 50,771), `slippage_limit_pct: 0.0012`, `cost_buffer_multiplier: 1.5`, `open_fee_rate: 0.0`, `funding_fee_rate_per_4h: 0.0`.
- **Incidencia `exchange_desync_closed`:** `US30m` aparece en el Top 10 de peores outliers forenses: `2026-12-01 10:14:37 | mode=demo | US30m | CLOSE_LONG | qty=0.07 | price=50771.4 | pnl=-$14.57`. Confirma exposición a cierres desincronizados con impacto significativo en PnL.
- **Bloqueo de datos verificado:** La Sección 6 de `DATA_SNAPSHOT.txt` (`ESPECIFICACIONES REALES MT5`) está **vacía**. No se cuenta con `contract_size`, `tick_value` ni spread efectivo de `US30m` en el snapshot; debe verificarse en MT5 antes de cualquier prueba futura.

---

## 6. Riesgo Efectivo en Cuentas de $50 / $100 / $200

Con los resultados reales observados (`AvgL=-$4.19` en 8d; `AvgL=-$11.09` en ZBR; `MaxDD=$34.73` en 8d / `$31.89` en ZBR; `MaxL=6` en 8d):

| Capital | Riesgo Sano (1%–2%) | `AvgL` ZBR ($11.09) como % Cuenta | `MaxDD` 8d ($34.73) como % Cuenta | Viabilidad |
| :---: | :---: | :---: | :---: | :--- |
| **$50** | $0.50 – $1.00 / trade | **22.2%** | **69.5% (Crítico)** | **INVIABLE.** Una racha `MaxL=6` o el `MaxDD` observado destruye la cuenta. |
| **$100** | $1.00 – $2.00 / trade | **11.1%** | **34.7% (Alto)** | **INVIABLE.** Riesgo por pérdida 5.5x por encima del límite sano del 2%. |
| **$200** | $2.00 – $4.00 / trade | **5.5%** | **17.4% (Elevado)** | **NO APTO.** Expectativa negativa + riesgo por trade 2.75x sobre el techo sano. |

Incluso si se lograra escalar el lote al mínimo (`0.02`) para encajar en el 1%–2% de riesgo, **escalar hacia abajo una estrategia con Expectancy negativa (`-$0.46` / `-$0.74`) solo hace más lenta la pérdida**, nunca la vuelve rentable.

---

## 7. Condiciones de Abstención (Cuándo NO Operar US30m)

1. **Abstención total en demo principal y real** mientras no exista evidencia OOS de `PF > 1.25` y `Payoff Ratio >= 1.0`.
2. **Prohibición de competir en el bucket de índices US con `USTECm`** (no compartir `portfolio_priority_bonus: 5` con un activo de expectativa positiva probada).
3. **No operar con `breakeven_trigger_pct: 0.001` en M1** (estrangula ganadoras y destruye el payoff).
4. **No operar en sesión Mañana (05:00–11:59 Lima)** bajo ZBR actual (`-$11.78`, `n=21`).
5. **No operar en cuentas de $50–$200** por exceso de riesgo efectivo y ausencia de borde estadístico.

---

## 8. Hipótesis de Mejora (Solo para Investigación Offline / Sandbox)

Si se decide investigar `US30m` en el futuro (prioridad baja frente a optimizar `USTECm`):
1. **H1 — Desestrangular el breakeven y definir TP explícito:** Subir `breakeven_trigger_pct` de `0.001` a `0.0022–0.0025`, ajustar `fixed_stop_loss_pct` a `0.0025–0.0030` y establecer `take_profit_pct: 0.0040–0.0050` para corregir el Payoff de `0.28` hacia `>= 1.2`.
2. **H2 — Elevar temporalidad de entrada a M5/M15:** El Dow Jones responde mejor a niveles estructurales M15/H1 (rotaciones de sectores industriales/financieros) que a micro-impulsos M1.
3. **H3 — Reducir `portfolio_priority_bonus` a `0` o negativo:** En caso de reactivación futura, `US30m` nunca debe desplazar a `USTECm` en el `correlation_guard`.
4. **H4 — Validar si existe edge real en SHORT o si es ruido muestral:** Evaluar en histórico amplio si la divergencia LONG (`PF 0.59–0.65`) vs SHORT (`PF 1.13–1.38`) se sostiene o fue solo un régimen puntual de 8 días.

---

## 9. Backtesting Requerido (Previo a Cualquier Reactivación)

- **Dataset:** ≥ 6 meses de histórico M1/M5/M15 en Exness `US30m` (mínimo **150–200 trades OOS**), incluyendo spread real y slippage de apertura NY.
- **Pruebas obligatorias:**
  1. Sensibilidad de `breakeven_trigger_pct` (0.10% vs 0.20% vs 0.25% vs desactivado) sobre `AvgW`, `AvgL` y `PF`.
  2. Análisis separado LONG vs SHORT en regímenes alcistas, bajistas y laterales.
  3. Test de portafolio combinado (`USTECm` solo vs `USTECm + US30m`) midiendo si `US30m` aporta valor marginal o simplemente resta capital y bloquea cupos de correlación.
- **Criterios de reactivación (Go/No-Go):** `PF OOS >= 1.30`, `Payoff Ratio >= 1.0`, `Expectancy >= +0.15R/trade`, `MaxL <= 5`, y mejora demostrable en el ratio Retorno/MaxDD del portafolio.

---

## 10. Recomendación Explícita

> **DECISIÓN: DESACTIVAR EXPERIMENTALMENTE (`execution_enabled: false`).**
>
> `US30m` presenta expectativa negativa en ambos cortes (`-$15.10`, PF `0.80` en 8 días; `-$8.17`, PF `0.76` en ZBR), registra el peor Payoff Ratio de todo el Top 6 en ZBR (`0.28`, requiriendo 77.9% WR para empatar), sufre un `breakeven_trigger_pct` mal calibrado (`0.001`) y además compite con igual prioridad (`portfolio_priority_bonus: 5`) contra `USTECm` dentro del `correlation_guard`. Desactivarlo reduce el drawdown, elimina el costo de oportunidad en índices US y simplifica la gestión de capital pequeño.
