# 33. Strategy Router — Enrutamiento Inteligente de los 5 Motores

> **Alcance:** Diseño del `StrategyRouter` determinístico para coordinar los 5 motores especializados de BOTXRP (`Scalping`, `Intraday / Zone-BOS-Retest`, `Trend Following`, `Momentum Breakout`, `Trend Reversal`) según mercado, régimen, volatilidad, liquidez, sesión, costos y control estricto de exposición/señales duplicadas.
> **Evidencia base:** [`DATA_SNAPSHOT.txt`](DATA_SNAPSHOT.txt), [`BIG_MOVES_SNAPSHOT.txt`](BIG_MOVES_SNAPSHOT.txt), [`zone_bos_retest.py`](../../backend/signals/zone_bos_retest.py), [`timeframes.py`](../../backend/signals/timeframes.py) y [`confluence.py`](../../backend/signals/confluence.py).

---

## 1. Principio Rector: Un Solo Cerebro Decisor (No 5 Bots Compitiendo)

El mayor error al introducir múltiples motores de estrategia es ejecutarlos en paralelo como si fueran independientes: eso multiplica el overtrading, dispara señales contradictorias (`LONG` en Trend Following y `SHORT` en Reversal sobre el mismo símbolo) y duplica riesgo correlacionado (e.g., `USTECm + US500m + US30m` abiertos al mismo tiempo, que ya causó drawdowns simultáneos de `$67–$79` por índice en 26 Nov – 03 Dic).

El `StrategyRouter` opera como una **máquina de estados determinística** que, en cada cierre de vela evaluado por símbolo, ejecuta un pipeline de **5 compuertas secuenciales**:
1. **Gate 0 — Pre-flight Operativo & Costos** (spread, noticias, sesión, salud de feed/sync).
2. **Gate 1 — Clasificador de Régimen de Mercado** (`H4 + H1 + M30`).
3. **Gate 2 — Selección Exclusiva de Motores Elegibles** (matriz Régimen × Mercado × Sesión).
4. **Gate 3 — Resolución de Conflictos y Prioridad** (arbitraje si >1 motor dispara).
5. **Gate 4 — Control de Exposición, Correlación y Anti-Duplicación** (nivel símbolo + clúster + portafolio).

---

## 2. Clasificador de Régimen (Gate 1 — Basado en `H1` + `M30`)

Cada mercado se clasifica en uno de **5 regímenes mutuamente excluyentes** al cierre de vela `H1/M30`:

| Régimen | Condición Cuantitativa (`H1` / `M30`) | Motores Habilitados (Orden de Prioridad) | Motores Vetados |
| :--- | :--- | :--- | :--- |
| **`TREND_STRONG`** | `ADX(14)_H1 >= 25`, `EMA20/50` alineadas y con pendiente, `ATR_ratio` en `[0.85, 2.20]` | 1. **Trend Following**<br>2. **Intraday (ZBR solo a favor de H1)** | Trend Reversal, Scalping contratendencia |
| **`TREND_MODERATE`** | `ADX(14)_H1` en `[18, 25)`, estructura `H1` clara (`HH/HL` o `LH/LL`) | 1. **Intraday (ZBR alineado H1)**<br>2. **Trend Following** (si `ADX` creciente) | Trend Reversal (salvo extremo D1/H4) |
| **`COMPRESSION_SQUEEZE`** | `ATR(7)/ATR(50)_M15 <= 0.72` o `BB_width_M15 <= P20`, en ventana pre-Londres / pre-NY | 1. **Momentum Breakout** (en estado `ARMED`) | Trend Following, Intraday (bloqueado por acumulación) |
| **`RANGE_MEAN_REVERT`** | `ADX(14)_H1 < 18`, `EMA20/50` planas, `ATR_ratio < 1.10`, liquidez normal | 1. **Scalping** (extremos de rango `M5/M3/M1` solo si spread bajo)<br>2. **Trend Reversal** (solo si barre `PDH/PDL/H4`) | Trend Following, Momentum Breakout |
| **`EXHAUSTION_EXTREME`** | Distancia a `EMA20_H1 >= 2.5 * ATR_H1` o `>= 85% ADR(14)` tocando `PDH/PDL/H4` + divergencia | 1. **Trend Reversal** (exige `Sweep + CHoCH`, riesgo `0.5x`) | Momentum Breakout, nuevas entradas Trend Following |
| **`NO_TRADE_TOXIC`** | Spread `> 1.8x` mediana, `spread/SL > 0.12`, noticia `±30m`, `ATR_ratio > 2.5` (shock) o sesión muerta | **NINGUNO (`FLAT`)** | **Todos los motores** |

---

## 3. Matriz de Enrutamiento por Mercado, Sesión y Costos (Gate 0 & Gate 2)

Basado directamente en el rendimiento verificado por sesión (America/Lima, `DATA_SNAPSHOT.txt`) y en la economía de lotaje Exness Standard (`BIG_MOVES_SNAPSHOT.txt`):

| Mercado | Sesiones Permitidas (Lima) | Sesiones Bloqueadas (Veto Duro) | Motores Autorizados (Fase 1) | Riesgo Mínimo `0.01` lot | Umbral Máx. `Spread / SL` |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **USTECm** | `08:00–11:59`, `18:00–21:59` | `00:00–04:59`, `12:00–14:59` | **Trend Following**, **Momentum Breakout**, **Intraday (ZBR+H1)** | `$1.67` | `<= 10%` |
| **XAUUSDm** | `05:00–11:59` | `12:00–04:59` (Noche `$-52.66`, Mad `$-17.65`) | **Trend Following**, **Momentum Breakout**, **Trend Reversal** (`0.5x`), **Intraday (ZBR+H1)** | `$11.45` *(solo cuentas `>= $500` o Cent)* | `<= 10%` |
| **EURJPYm** | `05:00–11:59` | `12:00–04:59` (Tar `$-13.79`, Noc `$-9.57`) | **Trend Following**, **Momentum Breakout**, **Intraday (ZBR+H1)** | `$2.07` | `<= 12%` |
| **EURUSDm** | `05:00–11:59`, `16:00–16:59` | `00:00–04:59`, `12:00–14:59`, `20:00–23:59` | **Intraday (ZBR+H1)**, **Trend Following**, **Scalping** (solo en rango con spread `< 1.2 pips`) | `$1.77` | `<= 12%` |
| **US500m** | `08:30–11:59` | Resto del día | **Subordinado a `USTECm`** (solo activo si `USTECm` no tiene posición ni señal; **Intraday/Trend** únicamente) | `$0.32` | `<= 10%` |
| **US30m** | `08:30–11:59` | Resto del día | **Restringido / En cuarentena** (`PF=0.76–0.80`); solo **Trend Reversal** post-`09:30` o **Trend Following** si `ADX_H1 >= 28` | `$2.31` | `<= 10%` |

> **Regla de Cuenta Pequeña (`$50 / $100 / $200` en Exness Standard):** El `StrategyRouter` lee el equity real antes de enrutar. Si `min_lot_risk_usd / equity > max_risk_pct_per_trade` (e.g., `XAUUSDm 0.01 lot = $11.45` equivale a `22.9%` en `$50` y `11.4%` en `$100`), el símbolo queda **automáticamente deshabilitado** para evitar ruina matemática por tamaño de contrato mínimo.

---

## 4. Prevención de Señales Duplicadas, Conflictos y Exposición Múltiple (Gate 3 & Gate 4)

### 4.1 Jerarquía de Arbitraje (Si >1 Motor Dispara en el Mismo Símbolo)
Si dos motores producen señal válida en el mismo cierre de vela para el mismo símbolo:
1. **Conflicto direccional (`LONG` vs `SHORT`):** **ABSTENCIÓN INMEDIATA (`NO_TRADE`)**. Nunca promediar ni votar cuando dos motores se contradicen en dirección.
2. **Misma dirección (`LONG` + `LONG`):** Se ejecuta **una sola orden** correspondiente al motor de mayor prioridad según el régimen activo:
   - En `COMPRESSION_SQUEEZE`: `Momentum Breakout > Intraday > Trend Following`.
   - En `TREND_STRONG`: `Trend Following > Intraday > Momentum Breakout`.
   - En `RANGE_MEAN_REVERT`: `Trend Reversal (en D1/H4) > Scalping`.
   - **Nota:** La coincidencia de un segundo motor en la misma dirección se registra como `confluence_tag` en telemetría (para análisis OOS), pero **NO aumenta el tamaño de posición** ni abre una segunda orden.

### 4.2 Reglas Duras Anti-Duplicación y Clústeres de Correlación
1. **Regla `1 posición por símbolo`:** Máximo `1` posición abierta simultánea por símbolo (sin piramidación hasta validar OOS y solo si la 1ra posición ya está asegurada en `>= +1.0R`).
2. **Cooldown determinístico por símbolo y dirección:**
   - Tras cierre en `SL`: cooldown mínimo de **3 velas del TF de entrada** (`15m` en M5, `45m` en M15) antes de re-evaluar la misma dirección, y bloqueo total de re-entrada sobre la misma zona/nivel roto (`zone_id` deduplication).
   - Tras `2` pérdidas consecutivas en el mismo símbolo dentro de la misma sesión: **símbolo pausado** por el resto de la sesión.
3. **Clústeres de Correlación (Exposición Máxima Agregada):**
   - **Clúster A — Índices US (`USTECm, US500m, US30m`):** Correlación intradía `> 0.85`. **Máximo 1 posición abierta en todo el clúster** (prioridad: `USTECm > US500m > US30m`). Esto elimina de raíz la pérdida triplicada en reversiones de apertura NY.
   - **Clúster B — USD / Euro (`EURUSDm, XAUUSDm`):** Correlación moderada-alta frente al DXY. Si ambos abren en la misma apuesta direccional contra el USD (`EURUSDm LONG` + `XAUUSDm LONG`), el riesgo combinado del clúster se limita a **`1.5R`** (`0.75R` cada uno o prioridad al de mayor score).
   - **Clúster C — Cruces EUR/JPY (`EURJPYm`):** Si ya hay posición abierta en `EURUSDm` en la misma dirección del EUR, reducir tamaño de la segunda entrada al `50%` o limitar exposición agregada EUR a `1.5R`.
4. **Techo Global de Portafolio:**
   - Máximo **`2` posiciones abiertas simultáneas** en cuentas `< $500` (`3` en cuentas `>= $500`).
   - **Riesgo abierto total (Open Risk):** `<= 2.5%` del equity (`<= 2.0R` en cuentas pequeñas).
   - **Daily Loss Limit (Circuit Breaker):** `-3.0R` (o `-3%` equity) detiene el `StrategyRouter` hasta la siguiente jornada operativa.

---

## 5. Integración de Gestión de Salida por Motor (Fin del Conflicto de `settings.json`)

Uno de los hallazgos críticos de la auditoría (`BIG_MOVES_SNAPSHOT.txt` + `DATA_SNAPSHOT.txt`) es que un único `be` y `trail_act=0.015` global en `config/settings.json` destruye la expectativa de estrategias con horizontes distintos. El `StrategyRouter` debe etiquetar cada orden con su `engine_id` para que el gestor de posiciones aplique el **perfil de salida propio del motor**:

| Motor (`engine_id`) | Horizonte Típico | Activación BE | Perfil de Trailing / TP | Riesgo Base (`R`) |
| :--- | :--- | :--- | :--- | :---: |
| `scalping` | 5–20 min | `+0.8R` | TP fijo `1.5R`, sin trailing amplio | `0.5x` |
| `intraday_zbr` | 20–90 min | `+1.0R` | TP1 `1.5R` (50%) + TP2 `2.5R–3.0R` | `1.0x` |
| `momentum_breakout` | 15–60 min | `+1.0R` | Time-stop 2 velas M5 si re-entra en caja (`V6`) + Trailing `1.5*ATR_M5` | `1.0x` |
| `trend_following` | 1h–6h+ | **`+1.2R`** | TP1 `1.5R` (30%) + Chandelier `2.5*ATR_M15` / `HL-LH M15` hasta `4R–5R+` | `1.0x` |
| `trend_reversal` | 30–120 min | `+1.0R` | TP1 `1.5R` / `EMA20_H1`, TP2 `2.5R` | `0.5x` |

---

## 6. Protocolo de Validación Out-of-Sample (OOS) del `StrategyRouter`

Antes de activar el enrutamiento multi-motor en producción, el `StrategyRouter` debe validarse en **simulación de portafolio completo** (no por separado) bajo estas reglas:

1. **Benchmark Obligatorio (Champion actual):** Comparar el `StrategyRouter` completo contra el baseline `ZBR + sesgo H1 en todos los símbolos` (`POST_FILTRO_LONG_LIKE`: `+0.214R/trade` en muestra corta) sobre **6–12 meses de Walk-Forward OOS**.
2. **Despliegue Escalonado (Canary por Motor):**
   - **Fase 1 (Core):** Solo `Trend Following` + `Intraday (ZBR+H1)` en `USTECm, XAUUSDm, EURJPYm, EURUSDm`.
   - **Fase 2:** Incorporar `Momentum Breakout` tras superar su gate OOS (`PF >= 1.40`, `Exp >= +0.18R`).
   - **Fase 3:** Incorporar `Trend Reversal` y `Scalping` solo si demuestran **valor marginal positivo en el portafolio** (`Delta Sharpe OOS > +0.15` y `Delta MaxDD <= 0%`).
3. **Criterios de Aprobación Final del Portafolio OOS:**
   - `Expectancy consolidada OOS >= +0.20R/trade` (con `n >= 200` trades OOS).
   - `Profit Factor OOS >= 1.45` y `Max Drawdown <= 10R` (`P95_DD <= 15%` en Monte Carlo de 2,000 iteraciones con riesgo `1%–1.5%/trade`).
   - `0` violaciones de correlación de clúster, `0` señales duplicadas en logs de auditoría y `100%` de trazabilidad de `engine_id`, `regime_id`, `open_time`, `close_time` y `realized_R` en PostgreSQL (cerrando el hueco de telemetría detectado en `BIG_MOVES_SNAPSHOT.txt`).
