# 14_ANALISIS_SESIONES.md — Optimización por Sesiones y Régimen Horario (America/Lima)

## 1. Especialista responsable
- **Perfil temporal:** `session-trading-optimization` *(perfil temporal complementario — NO es skill nativa en Notion)*
- **Skill nativa en Notion:** `market-regime-analysis`

## 2. Objetivo
Evaluar el rendimiento intradía de BOTXRP por bloques horarios (`Madrugada`, `Mañana`, `Tarde`, `Noche`), por hora exacta (`00:00`–`23:59` `America/Lima`, UTC-5) y por combinación `Mercado × Sesión` sobre los Top 6 (`2026-11-26` a `2026-12-03`), resolviendo tres anomalías críticas:
1. Por qué **`16:00–16:59` Lima** aparece con `+$64.59` (`WR=87.5%`, `PF=16.75`).
2. Por qué **`12:00–14:59` Lima** pierde `-$59.63` (`PF <= 0.32`).
3. Por qué de **Noche (`18:00–23:59` Lima)** solo **`USTECm`** gana (`+$52.17`) mientras **`XAUUSDm`** pierde `-$52.66`.

## 3. Fuentes
- [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt) (sección 5: Análisis de sesiones, desglose por mercado y desglose horario `00..23` Lima).
- Consultas SQL solo-lectura sobre PostgreSQL (`trades`, `mode='demo'`, `2026-11-26` – `2026-12-03`, timezone servidor `America/Bogota` = `America/Lima` = UTC-5).
- Configuración de ventanas bloqueadas: [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L256-L675) (`blocked_utc_hours: [17, 18, 19, 20, 21, 22]` = `12:00–17:59` America/Lima).

## 4. Evidencia

### 4.1 Rendimiento por Bloque de Sesión (`America/Lima`, Nov 26 – Dec 03, Top 6, `n=328`) — Verificado

| Bloque (America/Lima) | Equivalente UTC | Trades (`n`) | Win Rate | Net PnL (USD) | Profit Factor | Expectancy/trade | Max DD (USD) | Veredicto |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Madrugada (00:00–04:59)** | 05:00–09:59 UTC | 16 | 43.8% | `-$14.28` | 0.46 | `-$0.89` | `$15.99` | Negativa (baja liquidez pre-Londres) |
| **Mañana (05:00–11:59)** | 10:00–16:59 UTC | 170 | 66.5% | **`+$166.10`** | **1.48** | **`+$0.98`** | `$64.65` | **Único motor estructural de rentabilidad** |
| **Tarde (12:00–17:59)** | 17:00–22:59 UTC | 33 | 39.4% | `+$4.46` | 1.06 | `+$0.14` | `$55.67` | **Ilusión contable:** pierde `-$59.63` en 12–14h y cobra `+$64.59` en 16h por cierres de rollover |
| **Noche (18:00–23:59)** | 23:00–04:59 UTC | 109 | 68.8% | `-$21.99` | 0.90 | `-$0.20` | **`$134.51`** | **Mayor DD del día**; alta WR con payoff invertido salvo `USTECm` |

### 4.2 Desglose Horario Completo `00:00–23:59` (`America/Lima`, Top 6) — Verificado

| Hora Lima | UTC | `n` | WR | Net PnL | PF | Régimen / Diagnóstico |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `00:00–00:59` | 05 | 5 | 40.0% | `-$15.05` | 0.18 | Liquidez asiática residual / spreads amplios |
| `01:00–01:59` | 06 | 0 | — | `$0.00` | — | Sin cierres |
| `02:00–02:59` | 07 | 2 | 50.0% | `-$0.03` | 0.86 | Pre-Londres plano |
| `03:00–03:59` | 08 | 6 | 33.3% | `-$1.72` | 0.75 | Apertura Londres (barridos iniciales) |
| `04:00–04:59` | 09 | 3 | 66.7% | `+$2.52` | 3.08 | Continuación Londres temprana (muestra pequeña) |
| **`05:00–05:59`** | 10 | 10 | 60.0% | **`+$10.81`** | **3.57** | **Ventana prime Londres** |
| **`06:00–06:59`** | 11 | 20 | 60.0% | **`+$94.69`** | **4.03** | **Mejor hora del bot** (expansión Londres / pre-NY) |
| **`07:00–07:59`** | 12 | 17 | 52.9% | **`+$10.90`** | **1.34** | Solapamiento temprano Londres–NY |
| **`08:00–08:59`** | 13 | 29 | 75.9% | **`+$34.87`** | **1.58** | Apertura macro US / pre-cash NY |
| `09:00–09:59` | 14 | 28 | 60.7% | `-$8.35` | 0.91 | Apertura NY cash (whipsaw inicial) |
| `10:00–10:59` | 15 | 33 | 69.7% | `-$41.41` | 0.48 | **Trampa de reversión NY 10:00–11:00** (stop hunts / re-entradas EUR) |
| **`11:00–11:59`** | 16 | 33 | 72.7% | **`+$64.59`** | **2.41** | **Segunda mejor hora** (tendencia establecida post-fix Londres) |
| `12:00–12:59` | 17 | 10 | 40.0% | **`-$30.11`** | 0.32 | **NY Lunch (bloqueada para nuevas entradas)** — solo saltan SLs de entradas tardías |
| `13:00–13:59` | 18 | 7 | 0.0% | **`-$21.81`** | 0.00 | **0% WR** — chop de mediodía NY |
| `14:00–14:59` | 19 | 5 | 0.0% | **`-$7.71`** | 0.00 | **0% WR** — sin impulso limpio |
| `15:00–15:59` | 20 | 1 | 100.0% | `+$0.19` | 99.90 | Marginal |
| **`16:00–16:59`** | 21 | 8 | 87.5% | **`+$64.59`** | **16.75** | **NO son entradas de tarde:** 100% cierres automáticos de runners matutinos (`16:57`) |
| `17:00–17:59` | 22 | 2 | 50.0% | `-$0.69` | 0.30 | Rollover / spread spike |
| `18:00–18:59` | 23 | 8 | 100.0% | `+$19.02` | 99.90 | Reapertura Asia / futuros US (muestra pequeña) |
| `19:00–19:59` | 00 | 13 | 61.5% | `-$1.66` | 0.89 | Sesión asiática temprana |
| `20:00–20:59` | 01 | 26 | 76.9% | `-$4.61` | 0.93 | Alta WR, payoff negativo (SL > ganancias pequeñas) |
| `21:00–21:59` | 02 | 26 | 76.9% | `-$6.96` | 0.89 | Mismo patrón asiático de chop |
| `22:00–22:59` | 03 | 17 | 52.9% | `-$20.68` | 0.47 | Peor hora nocturna (barridos en oro y S&P) |
| `23:00–23:59` | 04 | 19 | 52.6% | `-$7.10` | 0.85 | Fin de sesión asiática |

### 4.3 Desglose por Mercado × Sesión (`America/Lima`, Nov 26 – Dec 03) — Verificado

| Mercado | Madrugada (00–04) | Mañana (05–11) | Tarde (12–17) | Noche (18–23) | Total Top 6 | Lectura de régimen |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **`USTECm`** | `n=3` `+$3.26` | `n=28` `+$17.35` | `n=4` `-$13.25` | **`n=36` `+$52.17`** | **`+$59.53`** | **Único ganador nocturno sólido** (futuros Nasdaq liquidos en Asia) |
| **`US500m`** | `n=5` `+$2.36` | `n=42` `-$11.02` | `n=10` `+$14.60` | `n=32` `-$19.12` | `-$13.18` | Tarde positiva solo por cierres `16:57` de longs de mañana (`+$28.66`) |
| **`US30m`** | `n=3` `-$3.75` | `n=21` `-$11.78` | `n=2` `-$4.40` | `n=7` `+$4.83` | `-$15.10` | Penalizado por BE prematuro en Mañana |
| **`XAUUSDm`** | `n=3` `-$17.65` | **`n=28` `+$99.94`** | `n=5` `+$2.37` | **`n=15` `-$52.66`** | **`+$32.00`** | **Extremadamente dependiente de Mañana**; en Noche+Madrugada pierde `-$70.31` |
| **`EURUSDm`** | `n=0` `$0.00` | **`n=25` `+$30.56`** | `n=5` `+$18.93` | `n=11` `+$2.36` | **`+$51.85`** | Gana en Mañana + rollover `16:57` (`+$21.56` de runners matutinos) |
| **`EURJPYm`** | `n=2` `+$1.50` | **`n=26` `+$41.05`** | `n=7` `-$13.79` | `n=8` `-$9.57` | **`+$19.19`** | Rentable **solo en Mañana**; pierde en Tarde y Noche (`-$23.36`) |

### 4.4 Prueba forense de las 3 anomalías horarias — Verificado

#### A. Por qué `16:00–16:59` Lima muestra `+$64.59` (`n=8`, `WR=87.5%`, `PF=16.75`)
Al cruzar cada uno de los **8 cierres exactos** de `16:00–16:59` en PostgreSQL con su orden de apertura previa, **100% fueron abiertos entre `08:51` y `12:00` Lima** (Mañana / inicio de mediodía) y cerrados automáticamente al final de sesión/rollover (`16:57`):
1. `id=3232` (`EURUSDm`, `+$1.75`, `16:10`) <- abierta `11:31`
2. `id=3233` (`US500m`, `+$9.05`, `16:57`, `indices_market_close_exit`) <- abierta `10:56`
3. `id=3345` (`EURJPYm`, `+$1.72`, `16:40`, `mt5_stop_loss` en profit) <- abierta `12:00`
4. `id=3346` (`EURUSDm`, `+$8.68`, `16:57`, `forex_rollover_close`) <- abierta `11:25`
5. `id=3347` (`US500m`, `-$4.10`, `16:57`, `indices_market_close_exit`) <- abierta `10:30`
6. `id=3387` (`USTECm`, `+$15.00`, `16:57`, `indices_market_close_exit`) <- abierta `09:37`
7. `id=3388` (`US500m`, `+$19.61`, `16:57`, `indices_market_close_exit`) <- abierta `08:51`
8. `id=3389` (`EURUSDm`, `+$12.88`, `16:57`, `forex_rollover_close`) <- abierta `09:55`

**Conclusión verificada:** `blocked_utc_hours: [17..22]` (`12:00–17:59` Lima) ya impedía abrir trades nuevos a las 16h. Ese `+$64.59` es **ganancia generada por entradas de la Mañana (`08:51–11:31`)** cosechada a las `16:57` por `indices_market_close_exit` (`+$39.56`) y `forex_rollover_close` (`+$21.56`).

#### B. Por qué `12:00–14:59` Lima pierde `-$59.63` (`n=22`, `WR=18.2%`)
- `12:00–12:59`: `n=10`, `WR=40.0%`, `-$30.11`, `PF=0.32`.
- `13:00–13:59`: `n=7`, `WR=0.0%`, `-$21.81`, `PF=0.00`.
- `14:00–14:59`: `n=5`, `WR=0.0%`, `-$7.71`, `PF=0.00`.
- **Explicación verificada + régimen:** Aunque `blocked_utc_hours` bloquea nuevas entradas desde las `12:00` Lima (`17:00` UTC), las posiciones abiertas tarde en la mañana (`10:30–11:59` Lima) quedan expuestas al **NY Lunch / cierre de Londres (`12:00–14:59` Lima)**, donde cae el volumen direccional y los barridos de liquidez o invalidaciones HTF (`forex_htf_trend_invalidation_long` en `EURJPYm` `12:45` `-$11.46`) liquidan las posiciones débiles que no alcanzaron BE. Las posiciones fuertes sobreviven hasta el cierre de `16:57` (`+$64.59`), creando una bifurcación extrema (*survivorship bias* intradía: las malas mueren en `12–14h`, las buenas cobran en `16h`).

#### C. Por qué de Noche (`18:00–23:59` Lima) solo `USTECm` gana (`+$52.17`) mientras `XAUUSDm` pierde (`-$52.66`)
- **Evidencia verificada:** En `18:00–23:59` Lima (`n=109`), el bloque entero pierde `-$21.99` con un **MaxDD de `$134.51`** (el doble que la Mañana).
  - `USTECm`: `n=36`, **`+$52.17`** (captura continuidad alcista limpia en futuros Nasdaq tras la reapertura de CME `18:00` Lima y sesión asiática).
  - `XAUUSDm`: `n=15`, **`-$52.66`** (y `-$17.65` más en Madrugada = **`-$70.31` fuera de Mañana**), mientras en Mañana gana `+$99.94`.
  - `US500m`: `n=32`, **`-$19.12`**; `EURJPYm`: `n=8`, **`-$9.57`**.
- **Explicación de microestructura / régimen (verificada en datos + hipótesis de microestructura):**
  - El oro (`XAUUSDm`) en sesión asiática/rollover (`18:00–04:59` Lima) presenta rangos estrechos con mechas bruscas (*stop runs* de liquidez en Tokio/Sídney) y spreads más altos que rompen setups M5/M15 de continuación; su expansión tendencial genuina ocurre en Londres + NY (`05:00–11:59` Lima, `+$99.94`).
  - `USTECm` mantiene book profundo y deriva tendencial nocturna más ordenada en el régimen alcista reciente (`78.8%` WR en LONG).

## 5. Archivos afectados
- [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L256-L675) (`blocked_utc_hours` por símbolo y global)
- [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt) (sección 5)

## 6. Consultas realizadas
- Extracción de `EXTRACT(HOUR FROM created_at)` sobre `trades` (`mode='demo'`, `2026-11-26`–`2026-12-03`, Top 6) verificando timezone `America/Bogota` (UTC-5).
- Cruce de los 8 cierres en hora `16` con su fila `OPEN` inmediatamente anterior por símbolo.

## 7. Métricas

| Resumen Operativo de Sesiones (Nov 26 – Dec 03, Top 6) | Valor |
| :--- | :--- |
| Rentabilidad total Top 6 (`n=328`) | `+$134.29` (`Mañana +$166.10` + `Tarde +$4.46` + `Madrugada -$14.28` + `Noche -$21.99`) |
| Contribución de la Mañana (`05:00–11:59` Lima) | **`+$166.10` (`123.7%` del beneficio neto total)** |
| Pérdida combinada `12:00–14:59` Lima | **`-$59.63`** (`WR 0%` en `13:00–14:59`) |
| Cosecha real de runners matutinos en `16:00–16:59` | **`+$64.59`** (`8/8` abiertos entre `08:51` y `12:00`) |
| Contribución de `XAUUSDm` fuera de Mañana (`18:00–04:59`) | **`-$70.31`** (vs `+$99.94` en Mañana) |
| Contribución de `USTECm` en Noche (`18:00–23:59`) | **`+$52.17`** (`87.6%` de su beneficio total `+$59.53`) |

## 8. Hallazgos

### Resultados verificados
1. **Sesgo de atribución por hora de cierre (Exit-Time Bias):** Reportar PnL por `created_at` del cierre hace parecer a `16:00–16:59` como una "hora dorada de trading" (`PF=16.75`), cuando en realidad **0 de sus 8 trades se abrieron en la tarde**; todos son cierres de rollover/fin de sesión de runners abiertos en la mañana.
2. **La Mañana (`05:00–11:59` Lima) genera más del 100% del PnL neto (`+$166.10`)**, con picos de eficiencia en `05:00–08:59` (`+$151.27` combinados) y `11:00–11:59` (`+$64.59`), y un bache claro en `10:00–10:59` (`-$41.41`).
3. **La Noche (`18:00–23:59` Lima) es destructora de capital a nivel portafolio (`-$21.99`, `MaxDD $134.51`)**, excepto en `USTECm` (`+$52.17`). Mantener `XAUUSDm`, `US500m` y `EURJPYm` activos de noche erosionó `-$81.35` en una sola semana.

### Hipótesis
- **Hipótesis H1 (ventana óptima `05:00–11:30` Lima):** Cortar nuevas entradas 30–45 minutos antes del bloqueo de las `12:00` (`11:15`–`11:30` Lima) debería reducir significativamente las pérdidas de `12:00–14:59` (`-$59.63`) sin sacrificar los runners matutinos que cobran a las `16:57`.
- **Hipótesis H2 (estabilidad nocturna de `USTECm`):** El `+$52.17` nocturno de `USTECm` en una semana alcista debe validarse en una muestra más larga (60–90 días) para confirmar que no depende únicamente de un drift alcista de futuros Nasdaq de esa semana.

## 9. Severidad
- **ALTA (P1):** Operar `XAUUSDm`, `US500m` y `EURJPYm` en horario nocturno (`18:00–04:59` Lima) duplica el MaxDD (`$134.51`) y destruye `-$81+`/semana.
- **MEDIA (P2):** Analizar sesiones por hora de cierre en lugar de hora de apertura induce decisiones erróneas sobre ventanas operativas.

## 10. Limitaciones
- La ventana analizada (`Nov 26 – Dec 03`, 8 días calendario, `n=328` cierres) incluye transición de estrategias (antes y después del `02 Dic` con `zone_bos_retest`).
- Los bloques horarios de `DATA_SNAPSHOT.txt` están indexados por timestamp de **cierre**; el análisis de **hora de apertura** se verificó de forma exacta para `16:00–16:59`, y debe extenderse a las 24 horas en el próximo experimento.

## 11. Recomendaciones
1. **Especializar `blocked_utc_hours` por mercado (no uniforme):**
   - **`XAUUSDm`, `EURJPYm`, `US500m`, `US30m`:** Restringir nuevas entradas a la ventana **Mañana (`05:00–11:30` Lima = `10:00–16:30` UTC)**; bloquear Noche y Madrugada (`18:00–04:59` Lima).
   - **`EURUSDm`:** Mantener **Mañana (`05:00–11:30` Lima)** como ventana principal; Noche en modo observación/desactivado (`+$2.36` marginales).
   - **`USTECm`:** Único candidato a mantener habilitado en **Mañana + Noche (`18:00–21:59` Lima)**, bloqueando `22:00–04:59` Lima (donde `22:00–22:59` pierde `-$20.68`).
2. **Evaluar bloqueo o filtro estricto en `10:00–10:59` Lima (`15:00–15:59` UTC):** Con `-$41.41` y `PF=0.48` (`n=33`), coincide con la primera hora post-apertura NY cash y el cierre del fix de Londres; aplicar filtro H1 EMA20 + prohibir re-entradas tras parcial en esa hora.
3. **Migrar la analítica de sesiones a `entry_hour_lima`:** Indexar todos los futuros reportes de sesiones por la hora de **apertura** de la posición, manteniendo `exit_hour_lima` solo como métrica de gestión de salidas.

## 12. Experimentos pendientes
- **EXP-SES-01:** Recalcular la tabla `00..23` Lima por **hora de apertura (`entry_hour_lima`)** sobre 60 días de backtest/histórico para separar completamente el edge de entrada del efecto de rollover `16:57`.
- **EXP-SES-02:** A/B test en backtest: `Top 6 24h (con bloqueo 12–17h)` vs `Mañana-only (05:00–11:30) + USTECm Noche (18:00–21:59)` midiendo `NetPnL`, `PF` y reducción de `MaxDD`.

## 13. Criterios de aceptación
- Reducción de `MaxDD` nocturno en `>= 50%` (de `$134.51` a `< $65`) sin pérdida de `NetPnL` total.
- `XAUUSDm` y `EURJPYm` registran `0` nuevas entradas en `18:00–04:59` Lima.
- Todo dashboard/reporte futuro de sesiones distingue explícitamente `Hora de Apertura` vs `Hora de Cierre`.
