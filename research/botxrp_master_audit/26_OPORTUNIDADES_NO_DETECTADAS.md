# 26_OPORTUNIDADES_NO_DETECTADAS.md — Auditoría de Oportunidades Perdidas y Movimientos Cortados

## 1. Especialista responsable
- **Equipo principal:** `trade-forensics`
- **Especialistas de mercado:** `ustec-specialist`, `us500-specialist`, `us30-specialist`, `xauusd-specialist`, `eurjpy-specialist`

## 2. Objetivo
Diagnosticar con evidencia verificable de código, configuración y PostgreSQL por qué BOTXRP pierde el inicio de impulsos largos o trunca prematuramente movimientos extendidos en `US500m`, `USTECm`, `XAUUSDm` y `EURJPYm`, clasificando cada mecanismo y escenario como **detectable**, **no detectable causalmente**, **rechazo correcto**, **posible falso negativo** o **datos insuficientes**.

## 3. Fuentes
- [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt)
- [BIG_MOVES_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/BIG_MOVES_SNAPSHOT.txt)
- [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json)
- [zone_bos_retest.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L130-L260)
- [setup_circuit_breaker.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/risk/setup_circuit_breaker.py#L27-L120)
- [execution.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py#L26-L50) y [execution.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py#L258-L290)
- [position_evaluator.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/position_evaluator.py#L432-L502)

## 4. Evidencia

### 4.1 `SetupCircuitBreaker`: vetos cortos tras rachas de ruido (`US500m`, `XAUUSDm`, `EURJPYm`)
- **Código verificado ([setup_circuit_breaker.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/risk/setup_circuit_breaker.py#L40-L56)):**
  - Bloquea la tupla `(symbol, setup, direction)` por **5 minutos** al acumular `consecutive_losses >= 3`.
  - Bloquea por **8 minutos** si en los últimos 4–5 trades `win_rate <= 0.25` y `recent_pnl < -1.0`.
- **Evidencia empírica (`DATA_SNAPSHOT.txt`, Nov 26 – Dic 03):** `XAUUSDm` alcanzó `MaxL = 7`, `US30m` `MaxL = 6`, `US500m` `MaxL = 5` y `EURJPYm` `MaxL = 5`. En ZBR (02–03 Dic), `US500m` alcanzó `MaxL = 4`.
- **Impacto:** Aunque el cooldown es breve (5–8 min), en M5/M15 una ventana de 5–8 minutos coincide con el cierre de la única vela de confirmación (`confirm = tail.iloc[-1]`). Si la racha provino de `m5_short` contratendencia, el veto protege capital (**rechazo correcto**); si bloqueó una re-entrada válida en tendencia tras 3 micro-stops por ruido, genera un **posible falso negativo**.

### 4.2 `blocked_utc_hours`: bloqueo horario uniforme `17–22 UTC` (`12:00–17:59` Lima)
- **Configuración verificada ([settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L256-L675)):** Todos los activos Top 6 (`USTECm`, `US500m`, `US30m`, `XAUUSDm`, `EURUSDm`, `EURJPYm`) tienen `blocked_utc_hours = [17, 18, 19, 20, 21, 22]` (12:00–17:59 America/Lima).
- **Evidencia empírica por hora Lima (`DATA_SNAPSHOT.txt`, Nov 26 – Dic 03, Top 6):**
  - `12:00–12:59`: `n=10`, `WR=40.0%`, `Net=-$30.11`, `PF=0.32` -> **rechazo correcto**.
  - `13:00–13:59`: `n=7`, `WR=0.0%`, `Net=-$21.81`, `PF=0.00` -> **rechazo correcto**.
  - `14:00–14:59`: `n=5`, `WR=0.0%`, `Net=-$7.71`, `PF=0.00` -> **rechazo correcto**.
  - `16:00–16:59`: `n=8`, `WR=87.5%`, `Net=+$64.59`, `PF=16.75` -> **posible falso negativo** (bloqueo uniforme impide capturar el cierre de sesión NY/rebalanceo cuando el filtro está activo).

### 4.3 `breakeven_trigger_pct` y parcial fijo `0.25%`: corte prematuro de recorridos largos
- **Configuración verificada ([settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L272-L660)):**
  - `USTECm` y `XAUUSDm`: `breakeven_trigger_pct = 0.05` (5%, prácticamente desactivado en entrada, pero aún sujetos a `take_profit_ladder: target_pct = 0.0025, close_ratio = 0.5`).
  - `US500m`: `breakeven_trigger_pct = 0.0015` (**0.15%**).
  - `US30m`: `breakeven_trigger_pct = 0.001` (**0.10%**).
  - `EURJPYm`: `breakeven_trigger_pct = 0.0007` (**0.07%**).
- **Evidencia empírica (`DATA_SNAPSHOT.txt`, 02–03 Dic ZBR):**
  - `US500m`: `AvgW = +$7.34` vs `AvgL = -$20.79` (`ratio = 0.35`, `Net = -$59.90`, `PF = 0.42`).
  - `US30m`: `AvgW = +$3.14` vs `AvgL = -$11.09` (`ratio = 0.28`, `WR = 72.7%` pero `Net = -$8.17`).
  - `USTECm`: `AvgW = +$8.31` vs `AvgL = -$15.13` (`ratio = 0.55`), cortado en parte por parcial fijo a `0.25%` (`~0.625R` del SL `0.40%`).
  - `EURJPYm`: `breakeven_trigger_pct = 0.0007` (~12 pips a 175.00) expulsa runners en retrocesos menores antes de capturar caídas de 80–100+ pips.
  - **Clasificación:** **Detectable** (fallo determinista de parametrización salida vs. escala de entrada).

### 4.4 `max_late_distance` y ausencia de BOS/Retest en impulsos rápidos (V-shape / noticias / aperturas)
- **Código verificado ([zone_bos_retest.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L139-L228)):**
  - Exige en exactamente `tail = 14` velas: `prior` (9 velas) -> `bos_window` (4 velas con cierre rompiendo `prior_high/low`) -> `confirm = tail.iloc[-1]` (retest dentro de `retest_tol = max(atr*0.55, entry*0.0005)` con cuerpo `>= 40%` o mecha `>= 45%`).
  - Exige además `(entry_price - prior_high) <= max_late_distance` (LONG) o `(prior_low - entry_price) <= max_late_distance` (SHORT), donde `max_late_distance = max(atr * 1.5, retest_tol * 2.0)`.
- **Consecuencia estructural en `USTECm`, `US500m`, `XAUUSDm`, `EURJPYm`:**
  - **Impulsos direccionales sin retroceso (expansión vertical en apertura NY o rally de XAU):** nunca cumplen `retest_long/short` ni `<= max_late_distance`. El bot queda fuera de todo el tramo inicial.
  - **Clasificación:**
    - Velas expansivas súbitas por noticia sin estructura previa: **no detectable causalmente** (sin anticipación no-causal o breakout engine dedicado).
    - Continuaciones limpias tras ruptura con pullback superficial (> `retest_tol` o en vela `t+2` en lugar de `iloc[-1]`): **posible falso negativo** (limitación de la regla estricta de 1 sola vela de confirmación).

### 4.5 `risk_budget` en `XAUUSDm` y bloqueo por lote mínimo (`0.02` configurado vs `0.01` broker)
- **Código y config verificados ([execution.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py#L271-L281), [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L268-L300), [BIG_MOVES_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/BIG_MOVES_SNAPSHOT.txt#L32)):**
  - En Exness Standard, `XAUUSDm` con SL técnico típico implica un riesgo de **`$11.45` a `0.01` lotes** y **`$22.90` a `0.02` lotes** (`min_trade_volume_lots = 0.02` en `settings.json`).
  - `execution.py:L273` rechaza la entrada si `minimum_risk > risk_budget` (`"riesgo mínimo X USD supera presupuesto Y USD"`).
  - En cuentas de `$50`, `$100` o `$200` con riesgo sano (`1%–2%`, i.e., `$0.50–$4.00/trade`), **el 100% de las señales de `XAUUSDm` son rechazadas** (incluso a `0.01` lotes, `$11.45` es `22.9%` de `$50`, `11.4%` de `$100` y `5.7%` de `$200`).
  - **Clasificación:** **Rechazo correcto** para protección de capital (el problema no es el rechazo, sino intentar operar `XAUUSDm` Standard en cuentas `< $600–$1,000` sin cuenta Cent/Micro).

## 5. Archivos afectados
- [zone_bos_retest.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L130-L260)
- [setup_circuit_breaker.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/risk/setup_circuit_breaker.py#L27-L120)
- [execution.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py#L26-L50) y [L258-L290](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py#L258-L290)
- [position_evaluator.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/services/position_evaluator.py#L432-L502)
- [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L235-L675)

## 6. Consultas realizadas
- Lectura de `DATA_SNAPSHOT.txt` (métricas por mercado Nov 26 – Dic 03 y 02–03 Dic ZBR; desglose horario 00–23 Lima).
- Lectura de `BIG_MOVES_SNAPSHOT.txt` (simulación de riesgo por lote mínimo en Exness Standard y parámetros de `settings.json`).
- Inspección directa de `zone_bos_retest.py`, `setup_circuit_breaker.py` y `execution.py`.

## 7. Métricas y Matriz de Clasificación Forense

| Mercado | Mecanismo / Causa | Parámetro / Evidencia Verificada | Efecto Observado | Clasificación Forense |
| :--- | :--- | :--- | :--- | :--- |
| **US500m** | `breakeven_trigger_pct` + parcial `0.25%` | `be = 0.0015`, `SL = 0.004`; `AvgW $7.34` vs `AvgL -$20.79` (`PF 0.42`) | Corta recorridos largos antes de `1R` | **Detectable** |
| **EURJPYm** | `breakeven_trigger_pct` estrecho | `be = 0.0007` (~12 pips) + `ATR_M1 * 1.2` | Saca runners en pullback normal durante tendencias de 100+ pips | **Detectable** |
| **USTECm** | Parcial fijo `0.25%` + ausencia de breakout engine | `AvgW $8.31` vs `AvgL -$15.13`; `max_late_distance = max(1.5*ATR, 2*retest_tol)` | Recorta cola derecha en LONGs (`PF 38.96`) y pierde expansiones sin retest | **Detectable** (salida) / **Posible falso negativo** (entrada) |
| **XAUUSDm** | `risk_budget` vs `min_trade_volume_lots` | `0.01 = $11.45` (`22.9%/$50`), `0.02 = $22.90` (`45.8%/$50`) | Bloquea entradas cuando `minimum_risk > risk_budget` | **Rechazo correcto** (en cuenta pequeña Standard) |
| **Top 6 (12–14h Lima)** | `blocked_utc_hours = [17..22]` | `12–14h Lima`: `n=22`, `Net=-$59.63`, `WR 0%–40%` | Evita zona de pérdida estructural | **Rechazo correcto** |
| **Top 6 (16h Lima)** | `blocked_utc_hours = [17..22]` | `16:00–16:59 Lima`: `n=8`, `WR=87.5%`, `Net=+$64.59`, `PF=16.75` | Bloquea hora histórica rentable por ventana gruesa | **Posible falso negativo** |
| **US500m / XAU / EURJPY** | `SetupCircuitBreaker` | `>=3` pérdidas -> 5 min; `WR<=25%` -> 8 min (`MaxL` 4–7) | Enfría tras rachas; puede vetar re-entrada válida en vela única | **Rechazo correcto** (contratendencia) / **Posible falso negativo** (tendencia) |
| **Todos** | Impulsos verticales sin BOS/Retest (noticias/V-shape) | `tail=14`, exige `retest` en `iloc[-1]` y `<= max_late_distance` | No dispara en velas verticales sin retroceso | **No detectable causalmente** (bajo ZBR puro) |
| **Todos** | Distribución de duración de posiciones (02–03 Dic) | `BIG_MOVES_SNAPSHOT.txt` sección 3 devuelve `n=0` en todos los buckets | No se puede cuantificar duración exacta desde el snapshot | **Datos insuficientes** |

## 8. Hallazgos

### Resultados verificados
1. **El truncamiento de movimientos largos es principalmente un problema de gestión de salida (detectable), no solo de entrada:** `breakeven_trigger_pct` en `US500m` (`0.15%`), `US30m` (`0.10%`) y `EURJPYm` (`0.07%`), junto con `take_profit_ladder` fijo al `0.25%`, destruyen la asimetría `AvgW/AvgL` (`0.28–0.61`).
2. **`blocked_utc_hours = [17..22]` acierta en `12:00–14:59` Lima (`-$59.63`), pero castiga `16:00–16:59` Lima (`+$64.59`, `PF=16.75`).**
3. **El veto de `risk_budget` en `XAUUSDm` es un rechazo correcto en cuentas `< $600`** debido al tamaño mínimo de contrato en Exness Standard (`$11.45` por `0.01` lote).
4. **La arquitectura de `zone_bos_retest.py` (ventana rígida de 14 velas + confirmación en `iloc[-1]` + `max_late_distance`)** es estructuralmente ciega a impulsos de continuación sin retroceso.

### Hipótesis
- **H1 (Falsos negativos por `SetupCircuitBreaker`):** Cuantificar cuántos bloqueos exactos del `SetupCircuitBreaker` ocurrieron justo antes de un tramo rentable requiere cruzar logs `"SetupCircuitBreaker vetando"` en `logs/bot.log` con series OHLCV M5/M15 posteriores (no disponibles en los snapshots actuales).
- **H2 (Motor complementario de impulso):** Añadir una familia de *Session/Momentum Breakout* solo en sesión Mañana Lima (`05:00–11:59`, `+$166.10`, `PF 1.48`) podría capturar impulsos verticales que ZBR pierde, pero requiere backtest OOS antes de activarse.

## 9. Severidad
- **ALTA (P1):** Descalibración de `breakeven_trigger_pct` y `take_profit_ladder` fijo al `0.25%` (causa verificada de truncamiento de cola derecha).
- **MEDIA (P2):** Rigidez de `confirm = iloc[-1]` y `max_late_distance` en `zone_bos_retest.py`, y granularidad gruesa de `blocked_utc_hours`.
- **BAJA (P3):** `SetupCircuitBreaker` (cooldown corto de 5–8 min; efecto neto defensivo mientras no se corrijan los filtros direccionales).

## 10. Limitaciones
- `BIG_MOVES_SNAPSHOT.txt` reporta `n=0` en la sección de duración de posiciones (`02–03 Dic`), impidiendo medir tiempos exactos de permanencia en el runner sin una consulta SQL directa adicional.
- No se dispone en los snapshots de velas históricas M1/M5/M15 OHLCV completas ni del conteo de vetos en `logs/bot.log` para calcular la tasa exacta de falsos negativos de `max_late_distance` y `SetupCircuitBreaker`.
