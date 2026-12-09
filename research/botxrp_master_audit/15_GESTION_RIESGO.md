# 15. Gestión de Riesgo, Correlación, Circuit Breaker y Estrés

> **Evidencia Base:** Auditoría directa de [`backend/risk/risk.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/risk/risk.py), [`backend/execution/execution.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py), [`backend/services/trader.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/trader.py), [`config/settings_real_profile.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings_real_profile.json) y [`DATA_SNAPSHOT.txt`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt). Solo documentación y diagnóstico; sin modificaciones al código operativo.

---

## 1. Auditoría del Position Sizing Dinámico

### 1.1 Cómo funciona hoy en el repositorio
En `backend/execution/execution.py` (líneas 189–290), el cálculo de lote sigue la cadena:
1. `risk_budget = calculate_entry_risk_budget(...)` usando `free_balance * capital_fraction`, topado por `account_trade_cap` (`25.0` USD) y el remanente del límite diario (`circuit_breaker_daily_loss_usd: 15.0`).
2. `loss_per_lot = calculate_potential_loss(entry_price, sl_price, contract_size, 1.0, symbol, tick_value, tick_size)`.
3. `quantity = normalize_amount(symbol, risk_budget / loss_per_lot)` (capado por `trade_volume_lots` salvo en `demo_risk_sized_lots: true`).
4. Validación de mínimo: `minimum = max(spec["volume_min"], min_trade_volume_lots)`. Si `quantity < minimum` y `minimum * loss_per_lot > risk_budget`, la entrada se cancela.

### 1.2 Hallazgos y brechas críticas detectadas en código/config
- **Brecha 1 — Fracción de capital real demasiado alta:** `settings_real_profile.json` fija `default_capital_fraction: 0.03` (**3% por trade**), 3× más agresivo que `settings.json` (`0.01`).
- **Brecha 2 — Piso artificial `min_trade_volume_lots: 0.02`:** Presente en los 6 símbolos activos de `settings_real_profile.json`, duplica el mínimo del bróker (`0.01`) y rompe el sizing proporcional en cuentas <$500.
- **Brecha 3 — Error de conversión JPY en cruces no-USD (`backend/risk/risk.py:185-188` y `260-263`):**
  ```python
  if "JPY" in position.symbol.upper() and current_price > 0:
      unrealized_pnl = unrealized_pnl / current_price
  ```
  Para `USDJPYm`, dividir entre `current_price` convierte correctamente JPY→USD. Pero para **`EURJPYm`** (y `GBPJPYm`), `current_price` es el tipo de cambio **EUR/JPY (~174)** y no **USD/JPY (~150–160)**, subestimando el PnL flotante y el riesgo de fallback en ~8%–15%. Debe usarse siempre la tasa `USDJPY` real (o `tick_value`/`tick_size` nativos de MT5).
- **Brecha 4 — `profit_lock` y `giveback_floor` en USD estáticos:** `$45/$30` y `$50` en `settings_real_profile.json` no escalan con el equity. Deben expresarse en **múltiplos de R** (ej. activar en `+2.0R`, piso en `+1.3R`).
- **Brecha 5 — Falta de reducción automática por Drawdown (*De-leveraging*):** El bot mantiene el mismo `%` de riesgo incluso tras caer -10% o -15%.

### 1.3 Diseño recomendado de Position Sizing Dinámico
$$\text{Lotes} = \text{floor\_step}\!\left(\frac{\text{Equity} \times r_{\text{efectivo}}}{\text{SL\_dist} \times \text{Valor\_Por\_Punto\_USD}}\right)$$
donde $r_{\text{efectivo}} = r_{\text{base}} \times f_{\text{DD}} \times f_{\text{vol}}$:
- **Escalón de Drawdown ($f_{\text{DD}}$):** `1.0` si `DD < 5%`; `0.75` si `5% <= DD < 10%`; `0.50` si `10% <= DD < 15%`; **STOP (`0.0`)** si `DD >= 15%`.
- **Escalón de Volatilidad ($f_{\text{vol}}$):** `1.0` en régimen normal; `0.50` si `ATR_actual / ATR_media >= 2.0` (ya existe `high_vol_atr_ratio_threshold: 2.0` en config, pero hoy solo regula buckets y no el tamaño del lote).

---

## 2. Correlación Real: `US_EQUITY` y Brecha Crítica `EUR_EXPOSURE`

En `backend/risk/risk.py:11-29`, la guardia de correlación actual define:
```python
SYMBOL_EXPOSURE_BUCKETS = {
    "US_EQUITY": ("USTECm", "US30m", "US500m", "NVDAm", "TSLAm", "AAPLm", "AMDm"),
    "USD_EXPOSURE": ("EURUSDm", "GBPUSDm", "AUDUSDm", "XAUUSDm", "XAGUSDm", "USDJPYm"),
    "JPY_CARRY": ("USDJPYm", "EURJPYm", "GBPJPYm"),
    "CRYPTO_BETA": ("BTCUSDTm", "ETHUSDm", "SOLUSDm"),
    "ENERGY": ("USOILm", "UKOILm"),
}
```

### 2.1 Auditoría de `US_EQUITY` (USTECm, US500m, US30m)
1. **Redundancia destructiva comprobada en datos (`DATA_SNAPSHOT.txt`):**
   - `Nov 26–Dic 03`: `USTECm` `+$59.53` (PF 1.41) vs `US500m` `-$13.18` (PF 0.91, MaxDD `$78.99`) y `US30m` `-$15.10` (PF 0.80, MaxDD `$34.73`).
   - `Dic 02–03 ZBR`: `USTECm` `+$30.92` (PF 1.51) vs `US500m` `-$59.90` (PF 0.42) y `US30m` `-$8.17` (PF 0.76).
   Operar los 3 índices estadounidenses a la vez **no diversifica**: los 3 reaccionan al mismo factor macro (tasas US, apertura NYSE, noticias Fed), pero `US500m` y `US30m` destruyen el edge que genera `USTECm`.
2. **Fuga por Break-Even (`is_position_protected`):** En `risk.py:125-134`, el contador `unprotected` excluye posiciones en BE. Si `US30m` arma BE temprano (`breakeven_trigger_pct: 0.001`), el bucket `US_EQUITY` queda libre y permite abrir `USTECm` y `US500m` en la misma ola. Ante un *whipsaw* o gap de apertura, el BE sufre slippage negativo mientras la nueva posición entra en pérdida completa.
3. **Fuga por dirección opuesta:** Las llaves son `(bucket, side)`. El sistema permite simultáneamente `(US_EQUITY, LONG)` en `USTECm` y `(US_EQUITY, SHORT)` en `US500m`, generando riesgo de spread/base y doble costo de transacción.
4. **Configuración relajada:** `second_position_requires_protected: false` y `third_position_requires_protected: false` en `settings_real_profile.json` anulan la exigencia de protección previa en `reserve_portfolio_entry()`.

### 2.2 Brecha Crítica: Ausencia de `EUR_EXPOSURE`
- **`EURUSDm`** pertenece únicamente a `USD_EXPOSURE`.
- **`EURJPYm`** pertenece únicamente a `JPY_CARRY`.
- **Ningún bucket agrupa el factor Euro.** Con `max_unprotected_per_bucket: 1`, el bot puede abrir simultáneamente **`EURUSDm LONG` + `EURJPYm LONG`** (o ambos `SHORT`) sin protección, duplicando la exposición direccional al Euro ante datos de inflación Eurozona, discursos del BCE o flujos de apertura Londres.
- **Remediación recomendada (cuando se autoricen cambios):**
  1. Agregar `"EUR_EXPOSURE": ("EURUSDm", "EURJPYm")` en `SYMBOL_EXPOSURE_BUCKETS`.
  2. Mantener **solo `USTECm`** como representante de `US_EQUITY` (deshabilitando `US500m` y `US30m` hasta demostrar PF > 1.25 OOS).
  3. Activar `second_position_requires_protected: true` y `third_position_requires_protected: true`.
  4. Limitar la exposición agregada máxima simultánea (suma de 1R abiertas sin BE) a **≤ 2.0% del equity total**.

---

## 3. Límites Diario / Semanal / Mensual y Circuit Breaker

### 3.1 Estado actual verificado
- `backend/risk/risk.py:227-240` (`circuit_breaker_reached`): activa el límite menor entre `circuit_breaker_daily_loss_pct` (`0.06` = 6%) y `circuit_breaker_daily_loss_usd` (`15.0` USD).
- `backend/services/trader.py:828-837`: persiste el estado diario en `circuit_breaker_state`, y `roll_daily_context()` lo reinicia automáticamente a las 00:00 del día siguiente.
- **Brechas operativas:**
  1. **Sin límite semanal ni mensual:** Un bot puede perder 6% el lunes, 6% el martes y 6% el miércoles (-17% en 72 horas) porque el circuit breaker se reinicia cada medianoche.
  2. **Sin freno de racha intradía:** `post_loss_cooldown_minutes: 0`, `loss_reentry_cooldown_minutes: 0.0`, `max_daily_entries: 0`.
  3. **Techo de posiciones incoherente:** `settings_real_profile.json` declara `max_simultaneous_positions: 10`, pero `risk.py:108` lo recorta a `8` (aún excesivo para cuentas <$2,000).
  4. **Vulnerabilidad ante desincronización (`exchange_desync_closed`):** El análisis forense (`DATA_SNAPSHOT.txt`, Sección 3) registró **835 cierres por desync** por `-$4,488.03` (incluyendo un outlier catastrófico de `-$4,433.54` en `XAUUSDm` modo real el `2026-09-01`, y `-$54.49` en los otros 834 eventos). Si el circuit breaker calcula el equity desde `state` local sin validar contra `mt5.account_info().equity`, puede seguir abriendo operaciones tras una pérdida no sincronizada.

### 3.2 Arquitectura de Límites Recomendada

| Nivel de Protección | Umbral Recomendado | Acción Automática | Condición de Desbloqueo |
| :--- | :---: | :--- | :--- |
| **Riesgo por trade (1R)** | `0.5% – 1.5%` (techo `2.0%`) | Rechazo de orden si `min_lot_risk > budget` | Automática por trade |
| **Exposición abierta sin BE** | `<= 2.0%` total | Bloqueo de nuevas entradas hasta armar BE | Cuando posición previa arma BE |
| **Racha consecutiva intradía** | `3` pérdidas seguidas | Cooldown obligatorio de `60 min` (o fin de sesión) | Expiración de cooldown |
| **Circuit Breaker Diario** | `-3.0%` (máx `-4.0%`) | Cierre/bloqueo de nuevas entradas hasta fin de día | Nuevo día operativo (`roll_daily_context`) |
| **Circuit Breaker Semanal** | `-6.0%` (máx `-8.0%`) | Pausa total hasta apertura semanal siguiente | Lunes 00:00 + revisión de logs |
| **Circuit Breaker Mensual / Peak DD** | `-12.0%` (reducción 50% en `-8%`) | Suspensión de modo real → paso a demo/auditoría | Revisión humana explícita |
| **Kill-Switch de Desync** | `>= 2` eventos `exchange_desync_closed` en 24h o desfase equity > 1% | Detener bot y enviar alerta crítica Telegram | Reconciliación manual con MT5 |

---

## 4. Escenarios de Estrés (Stress Testing)

### Escenario A: Racha de Pérdidas Empírica (Sin Correlación)
En `DATA_SNAPSHOT.txt` (Nov 26–Dic 03), las rachas máximas observadas fueron: `XAUUSDm = 7`, `US30m = 6`, `US500m = 5`, `EURJPYm = 5`, `USTECm = 4`, `EURUSDm = 2`.

| Racha Consecutiva | Impacto @0.5%/t | Impacto @1.0%/t | Impacto @1.5%/t | Impacto @2.0%/t | Impacto @3.0%/t (actual) |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **5 pérdidas** | -2.5% | -4.9% | -7.3% | -9.6% | -14.1% |
| **7 pérdidas (MaxL XAU)** | -3.4% | -6.8% | -10.0% | -13.2% | **-19.2%** |
| **10 pérdidas (cola P99)** | -4.9% | -9.6% | -14.0% | -18.3% | **-26.3%** |

### Escenario B: Shock Correlacionado + Slippage (CPI / FOMC / NFP)
- **Supuesto:** 3 posiciones simultáneas sin BE (`USTECm LONG` + `EURUSDm LONG` + `EURJPYm LONG` aprovechando la brecha `EUR_EXPOSURE`) + slippage de 2× sobre SL por noticia de alto impacto.
- **Resultado con config actual (3% por trade):** $3 \times 3\% \times 2 = \mathbf{-18\%}$ del equity en segundos, saltando por encima del `circuit_breaker_daily_loss_pct` (6%) porque las órdenes ya estaban abiertas.
- **Resultado con controles propuestos (1% por trade, 1 por bucket incluyendo `EUR_EXPOSURE`, `macro_shield` estricto 15m antes/después, máx 2% abierto):** Peor caso con 2× slippage = **-4.0%**, completamente absorbible.

### Escenario C: Desconexión / Desync de Bróker (`exchange_desync_closed`)
- **Antecedente real:** `2026-09-01 01:17:07 | mode=real | XAUUSDm | pnl=$-4433.54`.
- **Mitigación obligatoria:** SL duro enviado siempre **en el servidor de MT5** en el mismo `order_send` (nunca depender solo de SL lógico en Python), reconciliación de equity contra `mt5.account_info().equity` antes de cada entrada y kill-switch ante 2 desyncs consecutivos.

### Escenario D: Concentración en Sesiones Tóxicas
- **Antecedente real (`DATA_SNAPSHOT.txt`, Sección 5):** `Noche (18-23 Lima)` registró `MaxDD = $134.51` y `Net = -$21.99` (PF 0.90); la franja `12:00–14:59 Lima` acumuló `-$59.63` con **0% WR entre 13:00 y 14:59**.
- **Mitigación:** Bloquear ejecución en `12:00–14:59` y `19:00–23:59` Lima (concentrando el presupuesto de riesgo en `05:00–08:59`, `11:00–11:59` y `16:00–16:59`, donde `Mañana 05-11` generó `+$166.10`, PF 1.48).

---

## 5. Prohibición Absoluta de Martingala y Recuperación Progresiva

Queda **estrictamente prohibido** implementar o activar en BOTXRP cualquier mecanismo de:
- **Martingala** (duplicar o multiplicar lote tras pérdida),
- **Promedio a la baja / Grid en contra de tendencia** (el bloque `grid` en `settings_real_profile.json` no debe utilizarse como sistema de recuperación direccional),
- **Revenge trading** (reentrada inmediata tras stop loss con `loss_reentry_cooldown_minutes: 0.0`).

### Demostración matemática de ruina bajo rachas empíricas del bot
Si el lote base es $L_0$ (riesgo $1\%$):
$$\text{Riesgo en trade } k = L_0 \cdot 2^{k-1}, \qquad \text{Pérdida acumulada tras } n \text{ pérdidas} = r \cdot (2^n - 1)$$
Con la racha máxima ya observada en `XAUUSDm` ($n = 7$) a solo $r = 0.5\%$ inicial:
- Pérdida acumulada $= 0.5\% \times (2^7 - 1) = 0.5\% \times 127 = \mathbf{63.5\%}$ del capital (y con $r = 1\%$, **$127\%$ → ruina total en el trade 7**).
- En un sistema con `WR = 65%`, la probabilidad de sufrir una racha de 7 pérdidas en 500 trades supera el **25%**. Por tanto, la Martingala convierte una varianza estadística normal en **quiebra matemáticamente garantizada**.

**Regla positiva (Anti-Martingala / De-leveraging):** El tamaño de posición solo crece de forma proporcional al nuevo equity tras marcar máximos históricos cerrados, y **se reduce un 50%** automáticamente al cruzar `-10%` de drawdown.
