# INFORME TÉCNICO DE ARQUITECTURA Y ESPECIFICACIÓN MATEMÁTICA: SETUPS INSTITUCIONALES (R1, R2, R3, R4)
**Autor:** Explorer 2 — Institutional Setups Domain Explorer  
**Fecha:** 2026-09-08 (UTC)  
**Destinatario:** Orchestrator (`parent`), Sentinel 1, Implementadores  
**Entorno Operativo:** Nexus Quantum XRP Trading Bot (MetaTrader 5 / Exness / Multi-Asset)  
**Alineación:** Estructura modular de 5 Módulos de Entrega Paralela solicitada por el usuario  

---

## 1. RESUMEN EJECUTIVO Y OBJETIVO DE LA INVESTIGACIÓN

El presente informe establece la especificación matemática, algorítmica, de estados finitos y arquitectónica para incorporar cuatro configuraciones operativas de dinero inteligente (Institutional / Smart Money Setups: R1, R2, R3 y R4) en el motor de trading algorítmico existente.

Tras la auditoría integral de la base de código (`backend/signals/`, `backend/services/trader.py`, `backend/services/position_evaluator.py`, `backend/modules/`, `frontend/src/`), se identificó que el sistema actual maneja series temporales multi-temporalidad (M1, M5, M15, H1, H4, D1) de forma estática en memoria con cálculos basados en pandas y numpy, pero carece de un **motor de ciclo de vida de setups asíncrono y persistente** capaz de rastrear zonas proyectadas que requieren retesteos posteriores (estados: *"Esperando Retesteo"*, *"Gatillo Confirmado"*, *"Idea Muerta/Invalidada"*).

Para dar cumplimiento estricto a `ORIGINAL_REQUEST.md` y a la directiva de partición en **5 Módulos Paralelos**, este informe formula:
1. Las fórmulas matemáticas rigurosas y sin ambigüedad para cada setup.
2. La máquina de estados determinista (FSM) de ciclo de vida de setups.
3. El cálculo milimétrico de Stop Loss estructural y Take Profit proyectado (Risk-to-Reward $\ge 2:1$).
4. Las interfaces de integración con el pipeline de ejecución (`trader.py`, `position_evaluator.py`, `trader_reporting.py`).
5. El contrato de datos JSON para la visualización gráfica en tiempo real en React/Vite (`CandleChart.tsx`).
6. La suite completa de especificaciones de pruebas unitarias automatizadas con series sintéticas y reales.

---

## 2. AUDITORÍA DEL ESTADO ACTUAL DEL REPOSITORIO Y ESTRUCTURAS DE DATOS

### 2.1 Representación de Velas (OHLCV) y Multi-Timeframe
En `backend/signals/indicators.py`, las velas se consolidan mediante:
```python
def build_dataframe(ohlcv: list[list[float]]) -> pd.DataFrame:
    columns = ["timestamp", "open", "high", "low", "close", "volume"]
    frame = pd.DataFrame(ohlcv, columns=columns)
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], unit="ms", utc=True)
    return frame
```
La función `add_indicators(frame)` calcula de forma vectorizada:
- `candle_body_pct`: $\frac{|\text{Close} - \text{Open}|}{\text{Open}}$
- `upper_wick_pct`: $\frac{\text{High} - \max(\text{Open}, \text{Close})}{\text{Open}}$
- `lower_wick_pct`: $\frac{\min(\text{Open}, \text{Close}) - \text{Low}}{\text{Open}}$
- `range_pct`: $\frac{\text{High} - \text{Low}}{\text{Open}}$
- `atr_14`, `volume_ratio`, `volume_zscore`, `rsi_14`, `macd`, `macd_signal`, `rolling_vwap_20`.

En `backend/services/trader.py` (método `_get_market_context`, líneas 574-620):
- Cada ciclo de iteración consulta velas cerradas (`include_current=False`, `limit=120`) para `"5m"`, `"15m"`, `"1h"`, `"4h"`.
- `build_closed_timeframe_context(df, prefix)` extrae banderas booleanas escalares instantáneas (`trend_1h_aligned`, `sfp_1h_bullish`, `m5_bos_long`, `m5_fvg_long`).
- **Limitación crítica identificada:** Los contextos calculados se destruyen o sobreescriben en cada ciclo de 20 segundos; no existe un repositorio en memoria ni en base de datos que guarde una zona HTF (por ejemplo, una vela martillo H1 o un nivel del 50% de H1) y la mantenga abierta esperando ser retesteada por velas M5 en los siguientes 60 a 180 minutos.

### 2.2 Pipeline de Decisión y Ejecución
En `backend/services/trader.py` (líneas 818-879):
1. **Prioridad 1:** Detección de `smc_fvg_fib_setup` (en `backend/signals/smc_fvg_fib.py`). Si es válido, genera `SignalDecision(approved=True, score=92.0)` con `stop_loss_price` y `take_profit_price`.
2. **Prioridad 2:** `MarketStrategyRegistry.get_strategy(symbol).analyze_market(...)` (estrategias modulares especializadas: Gold, Forex, Crypto, Indices, Energy).
3. **Prioridad 3:** Fallback a Momentum / Scalping.

**Punto de inyección arquitectónico:** Los 4 Setups Institucionales deben coordinarse a través de un `InstitutionalSetupManager` que tome precedencia inmediata en el pipeline de evaluación, o integrarse en las estrategias de mercado preservando órdenes milimétricas con SL y TP explícitos.

### 2.3 Frontend Canvas Rendering
En `frontend/src/components/Chart/CandleChart.tsx`:
- Renderizado de velas y líneas EMA20 / EMA50 mediante HTML5 2D Canvas sobre `canvasRef`.
- `MarketSnapshot` (en `frontend/src/types/market.types.ts`) se recibe periódicamente mediante `/api/market`.
- El canvas ya cuenta con cálculo de coordenadas de píxeles para `minPrice` y `maxPrice`, mapeo de tiempo $X$ y precio $Y$, lo que permite inyectar el dibujado de franjas semitransparentes (FVG, Volume Imbalance), líneas continuas/discontinuas (50% Equilibrium, POC) y un histograma de perfil de volumen sin dependencias externas pesadas.

---

## 3. ESPECIFICACIÓN MATEMÁTICA Y ALGORÍTMICA DE LOS 4 SETUPS

---

### 3.1 SETUP 1 (R1): MARTILLO H1 / MECHA LARGA CON MICROESTRUCTURA M5
*(MÓDULO 1: Estructuras Price Action)*

#### A. Detección Algorítmica en H1 (Vela Ancla HTF)
Sea $C_{H1} = \{O, H, L, C, V\}$ una vela cerrada de 1 hora.
1. **Rango Total:**
   $$R_{H1} = H - L$$
   Filtro de volatilidad mínima: $R_{H1} \ge 0.70 \times \text{ATR}_{14, H1}$.
2. **Rango del Cuerpo:**
   $$B_{H1} = |C - O|$$
3. **Mecha Superior e Inferior:**
   $$W_{\text{upper}} = H - \max(O, C)$$
   $$W_{\text{lower}} = \min(O, C) - L$$

- **Condición Martillo Alcista (Búsqueda de LONG):**
  $$\frac{W_{\text{lower}}}{R_{H1}} \ge 0.60 \quad \land \quad \frac{B_{H1}}{R_{H1}} \le 0.30 \quad \land \quad \frac{W_{\text{upper}}}{R_{H1}} \le 0.20$$
  *Condición de liquidez estructural:* $L < \min_{k=1..20}(L_{-k})$ (el mínimo barre el mínimo de las 20 velas H1 anteriores o realiza un SFP sobre un soporte diario/semanal).
- **Condición Estrella Fugaz / Martillo Invertido Bajista (Búsqueda de SHORT):**
  $$\frac{W_{\text{upper}}}{R_{H1}} \ge 0.60 \quad \land \quad \frac{B_{H1}}{R_{H1}} \le 0.30 \quad \land \quad \frac{W_{\text{lower}}}{R_{H1}} \le 0.20$$
  *Condición de liquidez estructural:* $H > \max_{k=1..20}(H_{-k})$ (barrido de máximos previos).

#### B. Microestructura M5 dentro o consecutiva a la Vela H1
Para una vela H1 detectada en el intervalo de tiempo $[T_{\text{start}}, T_{\text{end}}]$, se analiza la serie de velas de 5 minutos $\{m_1, m_2, \dots, m_{12}, \dots, m_{12+N}\}$ (hasta $N=6$ velas posteriores, 30 minutos de gracia):

1. **Sub-regla 1: Barrido de Liquidez M5 (Sweep / SFP):**
   - Para LONG:
     Existe una vela $m_{\text{sweep}}$ tal que:
     $$L(m_{\text{sweep}}) = \min_{t} L(m_t) \approx L_{H1}$$
     Y existe un mínimo swing previo en M5, $P_{\text{prior\_low}} = \min_{\tau < \text{sweep}} L(m_\tau)$, con:
     $$L(m_{\text{sweep}}) < P_{\text{prior\_low}} \quad \land \quad C(m_{\text{sweep}}) \ge P_{\text{prior\_low}} - 0.15 \cdot \text{ATR}_{M5}$$
     (Penetración del nivel y rechazo inmediato, dejando mecha inferior en M5 $\ge 40\%$ de su rango).
   - Para SHORT:
     $$H(m_{\text{sweep}}) > P_{\text{prior\_high}} \quad \land \quad C(m_{\text{sweep}}) \le P_{\text{prior\_high}} + 0.15 \cdot \text{ATR}_{M5}$$

2. **Sub-regla 2: Impulso y Ruptura de Estructura Interna (BOS con Cuerpo):**
   - Para LONG:
     Sea $P_{\text{int\_high}} = \max_{\tau \in [\text{prior\_low}, \text{sweep}]} H(m_\tau)$ el máximo intermedio entre el mínimo anterior y el punto del barrido.
     Debe existir una vela posterior $m_{\text{bos}}$ ($t_{\text{bos}} > t_{\text{sweep}}$) que cierre con cuerpo por encima:
     $$C(m_{\text{bos}}) > P_{\text{int\_high}} \quad \land \quad C(m_{\text{bos}}) > O(m_{\text{bos}})$$
     Con desplazamiento: $C(m_{\text{bos}}) - O(m_{\text{bos}}) \ge 0.50 \cdot \text{ATR}_{14, M5}$.
   - Para SHORT:
     Sea $P_{\text{int\_low}} = \min_{\tau \in [\text{prior\_high}, \text{sweep}]} L(m_\tau)$.
     $$C(m_{\text{bos}}) < P_{\text{int\_low}} \quad \land \quad C(m_{\text{bos}}) < O(m_{\text{bos}})$$

3. **Sub-regla 3: Hueco / Desbalance (Fair Value Gap - FVG):**
   - En el tramo de desplazamiento entre $m_{\text{sweep}}$ y $m_{\text{bos}}$ (o inmediatamente tras el BOS), se evalúa el patrón clásico de 3 velas consecutivas $\{m_{i-2}, m_{i-1}, m_i\}$:
     - **Bullish FVG:**
       $$L(m_i) > H(m_{i-2})$$
       Límites del FVG:
       $$\text{FVG}_{\text{bottom}} = H(m_{i-2}), \quad \text{FVG}_{\text{top}} = L(m_i)$$
       Espacio del FVG: $\Delta_{\text{FVG}} = \text{FVG}_{\text{top}} - \text{FVG}_{\text{bottom}} \ge 0.20 \cdot \text{ATR}_{M5}$.
     - **Bearish FVG:**
       $$H(m_i) < L(m_{i-2})$$
       Límites del FVG:
       $$\text{FVG}_{\text{top}} = L(m_{i-2}), \quad \text{FVG}_{\text{bottom}} = H(m_i)$$
       Espacio del FVG: $\Delta_{\text{FVG}} = \text{FVG}_{\text{top}} - \text{FVG}_{\text{bottom}} \ge 0.20 \cdot \text{ATR}_{M5}$.

#### C. Gatillo de Entrada, Stop Loss, Take Profit e Invalidación
- **Estado Inicial:** *"Esperando Retesteo"* (Zona activa: $[\text{FVG}_{\text{bottom}}, \text{FVG}_{\text{top}}]$).
- **Gatillo Confirmado:**
  - Para LONG: Una vela M5 subsecuente $m_k$ penetra la zona ($L(m_k) \le \text{FVG}_{\text{top}}$) y el precio ejecuta orden Limit o Market al tocar $\text{FVG}_{\text{top}}$ (borde proximal). Alternativamente, confirmación con cierre de cuerpo dentro o sobre el FVG sin violar el fondo.
  - Para SHORT: Penetración hasta $\text{FVG}_{\text{bottom}}$ ($H(m_k) \ge \text{FVG}_{\text{bottom}}$).
- **Stop Loss:**
  - Para LONG: Debajo de la mecha del barrido:
    $$\text{SL} = L(m_{\text{sweep}}) - \delta_{\text{buffer}}, \quad \text{donde } \delta_{\text{buffer}} = \max(\text{Spread}, 0.10 \cdot \text{ATR}_{M5})$$
  - Para SHORT: Encima de la mecha del barrido:
    $$\text{SL} = H(m_{\text{sweep}}) + \delta_{\text{buffer}}$$
- **Take Profit:**
  - Objetivo 1: Máximo reciente del impulso BOS ($H_{\text{impulse}}$ para LONG, $L_{\text{impulse}}$ para SHORT).
  - Objetivo 2 (Mínimo 2:1):
    $$\text{TP} = \text{Entry} \pm 2.0 \times |\text{Entry} - \text{SL}|$$
- **Condiciones de Invalidación ("Idea Muerta/Invalidada"):**
  1. Si una vela M5 cierra con cuerpo más allá del borde distal del FVG antes de la activación:
     - LONG: $C(m_k) < \text{FVG}_{\text{bottom}}$
     - SHORT: $C(m_k) > \text{FVG}_{\text{top}}$
  2. Si el precio rompe el extremo del barrido ($L < L(m_{\text{sweep}})$ en LONG o $H > H(m_{\text{sweep}})$ en SHORT) antes de mitigar el FVG.
  3. Tiempo de vida (TTL): Si transcurren más de 24 velas M5 (2 horas) sin retesteo del FVG.

---

### 3.2 SETUP 2 (R2): MITAD DE VELA INSTITUCIONAL H1 (50% EQUILIBRIUM) CON DISPARADOR M5
*(MÓDULO 1: Estructuras Price Action)*

#### A. Detección de la Vela Institucional H1
Una vela institucional representa una inyección masiva de liquidez profesional con mínimo retroceso intradía:
1. **Rango:**
   $$R_{H1} = H_{H1} - L_{H1} \ge 1.75 \times \text{ATR}_{14, H1}$$
2. **Dominio del Cuerpo:**
   $$\frac{|C_{H1} - O_{H1}|}{R_{H1}} \ge 0.70$$
   (Al menos el 70% del rango de la vela debe ser cuerpo sólido).
3. **Ruptura de Nivel Anterior (Displacement):**
   - **Institucional Alcista:**
     $$C_{H1} > \max_{k=1..15}(H_{-k}) \quad \land \quad C_{H1} > O_{H1}$$
     (Cierre por encima del máximo más alto de las últimas 15 velas H1).
   - **Institucional Bajista:**
     $$C_{H1} < \min_{k=1..15}(L_{-k}) \quad \land \quad C_{H1} < O_{H1}$$
     (Cierre por debajo del mínimo más bajo de las últimas 15 velas H1).

#### B. Cálculo Exacto del Nivel 50% Equilibrium
Conforme a la especificación de `ORIGINAL_REQUEST.md`:
$$\text{Equilibrium}_{50\%} = L_{H1} + 0.50 \times (H_{H1} - L_{H1}) = \frac{H_{H1} + L_{H1}}{2}$$
El nivel se proyecta hacia adelante en el tiempo como soporte institucional (en setup alcista) o resistencia institucional (en setup bajista).
- Estado asignado: *"Esperando Retesteo"*.

#### C. Disparador M5 y Regla de Invalidación Estricta
A medida que se generan las velas de 5 minutos subsecuentes $m_t$:
1. **Contacto con el 50%:**
   - Para LONG: La mecha de la vela M5 toca o penetra el nivel:
     $$L(m_t) \le \text{Equilibrium}_{50\%}$$
   - Para SHORT:
     $$H(m_t) \ge \text{Equilibrium}_{50\%}$$

2. **Gatillo Confirmado:**
   - Para LONG: La vela M5 que tocó el 50% **cierra con cuerpo por encima**:
     $$C(m_t) > \text{Equilibrium}_{50\%} \quad \land \quad C(m_t) > O(m_t)$$
     *(Se exige vela verde M5 confirmando el rechazo alcista)*.
   - Para SHORT: La vela M5 que tocó el 50% **cierra con cuerpo por debajo**:
     $$C(m_t) < \text{Equilibrium}_{50\%} \quad \land \quad C(m_t) < O(m_t)$$
     *(Se exige vela roja M5 confirmando el rechazo bajista)*.
   - Al cumplirse, el setup pasa de inmediato a *"Gatillo Confirmado"* y emite orden de entrada a mercado o límite en el cierre de la vela gatillo.

3. **Invalidador Inmediato ("Idea Muerta/Invalidada"):**
   - La regla impuesta es binaria e intransigente:
     - Para LONG: Si en cualquier vela M5 el cierre con cuerpo queda por debajo del 50%:
       $$C(m_t) < \text{Equilibrium}_{50\%} \implies \text{STATUS} = \text{"Idea Muerta/Invalidada"}$$
     - Para SHORT: Si en cualquier vela M5 el cierre con cuerpo queda por encima del 50%:
       $$C(m_t) > \text{Equilibrium}_{50\%} \implies \text{STATUS} = \text{"Idea Muerta/Invalidada"}$$
   - Al invalidarse, se descarta el setup, se cancelan las órdenes condicionadas y se notifica al dashboard web.

#### D. Gestión de Riesgo (Stop Loss y Take Profit)
- **Stop Loss:**
  - Asignado milimétricamente detrás del extremo de la vela institucional H1:
    - LONG: $\text{SL} = L_{H1} - \delta_{\text{buffer}}$
    - SHORT: $\text{SL} = H_{H1} + \delta_{\text{buffer}}$
    donde $\delta_{\text{buffer}} = \max(\text{Spread}, 0.05 \cdot \text{ATR}_{H1})$.
- **Take Profit:**
  - Objetivo primario: Último swing extremo antes del retroceso ($H_{\text{swing}}$ en LONG, $L_{\text{swing}}$ en SHORT).
  - Condición mínima de ratio 2:1:
    $$\text{TP} = \text{Entry} \pm \max\left(2.0 \times |\text{Entry} - \text{SL}|, |\text{SwingExtremo} - \text{Entry}|\right)$$

---

### 3.3 SETUP 3 (R3): PERFIL DE VOLUMEN DE RANGO FIJO Y PUNTO DE CONTROL (POC)
*(MÓDULO 2: Volumen y Desbalances)*

#### A. Algoritmo de Detección del Tramo Activo (Fixed Range)
El tramo activo de mercado se determina a partir del último swing fractal relevante en temporalidad base (M5/M15):
1. Se localiza el mínimo swing $S_{\min}$ y el máximo swing $S_{\max}$ más recientes que definan el impulso dominante:
   - Para impulso alcista: Desde $t(S_{\min})$ hasta $t(S_{\max})$.
   - Para impulso bajista: Desde $t(S_{\max})$ hasta $t(S_{\min})$.
2. Rango de precios: $[P_{\text{low}}, P_{\text{high}}]$, donde:
   $$P_{\text{low}} = \min_{t \in [t_{\text{start}}, t_{\text{end}}]} L_t, \quad P_{\text{high}} = \max_{t \in [t_{\text{start}}, t_{\text{end}}]} H_t$$

#### B. Algoritmo Matemático de Discretización y Cálculo del POC
1. **Partición del Espacio de Precios en Bins:**
   Se discretiza el intervalo $[P_{\text{low}}, P_{\text{high}}]$ en $K$ niveles equidistantes (por defecto $K = 50$ bins para granularidad óptima sin overhead computacional):
   $$\Delta P = \frac{P_{\text{high}} - P_{\text{low}}}{K}$$
   Cada bin $j \in \{0, 1, \dots, K-1\}$ abarca el rango $[P_j, P_{j+1})$ con precio central:
   $$M_j = P_{\text{low}} + (j + 0.5) \cdot \Delta P$$

2. **Distribución del Volumen de Cada Vela en los Bins:**
   Para cada vela $c$ en el tramo con volumen total $V_c$, mínimo $L_c$ y máximo $H_c$:
   - Si $H_c == L_c$ (vela doji plana sin rango): Se asigna la totalidad de $V_c$ al bin que contenga $C_c$.
   - Si $H_c > L_c$: La vela interseca una serie de bins. La altura de superposición en el bin $j$ es:
     $$h_j(c) = \max\left(0, \min(H_c, P_{j+1}) - \max(L_c, P_j)\right)$$
     La fracción de volumen asignada al bin $j$ es proporcional a la altura relativa recorrida:
     $$\Delta V_j(c) = V_c \cdot \frac{h_j(c)}{H_c - L_c}$$

3. **Volumen Acumulado y Detección del POC:**
   $$\text{VolTotal}_j = \sum_{c \in \text{Tramo}} \Delta V_j(c)$$
   El Punto de Control (POC) es el punto medio del bin con el mayor volumen acumulado:
   $$j_{\text{POC}} = \arg\max_{j \in \{0..K-1\}} \text{VolTotal}_j$$
   $$\text{POC} = M_{j_{\text{POC}}} = P_{\text{low}} + (j_{\text{POC}} + 0.5) \cdot \Delta P$$

4. **Value Area (VAH / VAL - Opcional para Overlay):**
   A partir de $j_{\text{POC}}$, se expande bilateralmente acumulando los bins adyacentes de mayor volumen hasta alcanzar el 70% del volumen total del tramo ($\sum \text{Vol} \ge 0.70 \cdot \sum \text{VolTotal}_j$), delimitando el Value Area High ($\text{VAH}$) y Value Area Low ($\text{VAL}$).

#### C. Disparador de Rebote en POC y Reglas de Invalidación
El setup entra en *"Esperando Retesteo"* tan pronto se consolida el POC del tramo.
- **Prohibición de Entrada Pasiva:** No se permite colocar órdenes Limit pasivas al toque ciego del POC.
- **Retesteo y Contacto:**
  - LONG: La vela M5 penetra o toca el POC: $L(m_t) \le \text{POC} + 0.25 \cdot \Delta P$.
  - SHORT: La vela M5 penetra o toca el POC: $H(m_t) \ge \text{POC} - 0.25 \cdot \Delta P$.
- **Gatillo Confirmado:**
  - Para LONG: La vela M5 que testea el POC **rebota y cierra con cuerpo por encima**:
    $$C(m_t) > \text{POC} \quad \land \quad C(m_t) > O(m_t)$$
  - Para SHORT: La vela M5 que testea el POC **rebota y cierra con cuerpo por debajo**:
    $$C(m_t) < \text{POC} \quad \land \quad C(m_t) < O(m_t)$$
- **Invalidador Estricto ("Idea Muerta/Invalidada"):**
  - Si una vela de confirmación cierra con cuerpo al otro lado del POC, la hipótesis de soporte/resistencia ha fallado:
    - Para LONG: $C(m_t) < \text{POC} \land C(m_t) < O(m_t) \implies \text{STATUS} = \text{"Idea Muerta/Invalidada"}$.
    - Para SHORT: $C(m_t) > \text{POC} \land C(m_t) > O(m_t) \implies \text{STATUS} = \text{"Idea Muerta/Invalidada"}$.

#### D. Gestión de Riesgo (Stop Loss y Take Profit)
- **Stop Loss:** Ceñido milimétricamente detrás de la mecha de la vela gatillo:
  - LONG: $\text{SL} = L(m_{\text{trigger}}) - \delta_{\text{buffer}}$
  - SHORT: $\text{SL} = H(m_{\text{trigger}}) + \delta_{\text{buffer}}$
- **Take Profit:**
  - Asignado exactamente en el extremo del tramo activo:
    - LONG: $\text{TP} = P_{\text{high}}$
    - SHORT: $\text{TP} = P_{\text{low}}$

---

### 3.4 SETUP 4 (R4): VOLUME IMBALANCE M15 (DESBALANCE DE CUERPOS)
*(MÓDULO 2: Volumen y Desbalances)*

#### A. Detección Algorítmica en M15
Sean dos velas cerradas consecutivas de 15 minutos: $c_1 = m15_{t-1}$ y $c_2 = m15_t$.
Un *Volume Imbalance* se produce cuando existe una discontinuidad neta entre los precios de cierre y apertura de dos cuerpos adyacentes, aun cuando las mechas se entrecrucen:

1. **Volume Imbalance Alcista (Bullish Body Gap):**
   $$O(c_2) > C(c_1)$$
   Límites de la franja:
   $$\text{Band}_{\text{bottom}} = C(c_1)$$
   $$\text{Band}_{\text{top}} = O(c_2)$$
   Ancho del desbalance: $\Delta_{\text{VI}} = \text{Band}_{\text{top}} - \text{Band}_{\text{bottom}}$.  
   *Filtro de significancia:* $\Delta_{\text{VI}} \ge 0.10 \times \text{ATR}_{14, M15}$ (evita registrar gaps insignificantes por redondeo de milésimas).
2. **Volume Imbalance Bajista (Bearish Body Gap):**
   $$O(c_2) < C(c_1)$$
   Límites de la franja:
   $$\text{Band}_{\text{top}} = C(c_1)$$
   $$\text{Band}_{\text{bottom}} = O(c_2)$$
   Ancho del desbalance: $\Delta_{\text{VI}} = \text{Band}_{\text{top}} - \text{Band}_{\text{bottom}} \ge 0.10 \times \text{ATR}_{14, M15}$.

#### B. Disparador de Retesteo y Confirmación
- **Estado Inicial:** *"Esperando Retesteo"*.
- **Retesteo (Mitigación Parcial):**
  - Para LONG: Una vela posterior ingresa a la franja ($L \le \text{Band}_{\text{top}}$).
  - Para SHORT: Una vela posterior ingresa a la franja ($H \ge \text{Band}_{\text{bottom}}$).
- **Gatillo Confirmado:**
  - El precio no se desploma a través del hueco, sino que reacciona y una vela cierra fuera del espacio a favor de la tendencia original:
    - Para LONG: La vela cierra con cuerpo por encima del borde superior:
      $$C > \text{Band}_{\text{top}} \quad \land \quad C > O$$
    - Para SHORT: La vela cierra con cuerpo por debajo del borde inferior:
      $$C < \text{Band}_{\text{bottom}} \quad \land \quad C < O$$
- **Invalidador ("Idea Muerta/Invalidada"):**
  - Si una vela de 15 minutos (o M5 en evaluación estricta) cierra con cuerpo atravesando el lado opuesto de la franja:
    - LONG: $C < \text{Band}_{\text{bottom}} \implies$ INVALIDADO.
    - SHORT: $C > \text{Band}_{\text{top}} \implies$ INVALIDADO.

#### C. Gestión de Riesgo (Stop Loss y Take Profit)
- **Stop Loss:** Ubicado detrás del cuerpo que abrió el espacio (origen del desbalance):
  - LONG: $\text{SL} = \text{Band}_{\text{bottom}} - \delta_{\text{buffer}} = C(c_1) - \delta_{\text{buffer}}$ (o $\min(O(c_1), C(c_1)) - \delta_{\text{buffer}}$).
  - SHORT: $\text{SL} = \text{Band}_{\text{top}} + \delta_{\text{buffer}} = C(c_1) + \delta_{\text{buffer}}$.
- **Take Profit:**
  - Proyectado al último máximo del impulso (en LONG) o último mínimo del impulso (en SHORT) generado tras la apertura de $c_2$.

---

## 4. MÁQUINA DE ESTADOS FINITOS (FSM) DEL CICLO DE VIDA DE LOS SETUPS

Cada instancia de setup sigue una máquina de estados determinista común, asegurando coherencia tanto en el backend como en la visualización frontend.

```
                    ┌─────────────────────────┐
                    │      1. DETECTED        │
                    │  (Formación en HTF)     │
                    └────────────┬────────────┘
                                 │
                                 ▼
                    ┌─────────────────────────┐
                    │  2. ESPERANDO RETESTEO  │◄────────────┐
                    │  (Zona/Nivel Activo)    │             │ (Toque sin
                    └──────┬──────────┬───────┘             │  confirmación
                           │          │                     │  ni ruptura)
          Cierre opuesto   │          │ Cierre a favor      │
          a la zona / TTL  │          │ tras toque          │
                           ▼          ▼                     │
         ┌───────────────────┐      ┌─────────────────────────┐
         │ 3. IDEA INVALIDADA│      │ 4. GATILLO CONFIRMADO   │
         │  (Setup Abortado) │      │  (Emisión de Orden)     │
         └───────────────────┘      └────────────┬────────────┘
                                                 │
                                                 ▼
                                    ┌─────────────────────────┐
                                    │    5. ORDER_PENDING     │
                                    │  (Limit / Market en MT5)│
                                    └────────────┬────────────┘
                                                 │
                                                 ▼
                                    ┌─────────────────────────┐
                                    │       6. IN_TRADE       │
                                    │  (Posición Abierta SL/TP│
                                    └────────────┬────────────┘
                                                 │
                                                 ▼
                                    ┌─────────────────────────┐
                                    │    7. COMPLETED/CLOSED  │
                                    │     (TP o SL Ejecutado) │
                                    └─────────────────────────┘
```

### Definición de Estados (`SetupLifecycleState`):
1. `WAITING_RETEST` (*"Esperando Retesteo"*): El patrón HTF (Hammer H1, Vela Institucional H1, Tramo POC o Volume Imbalance M15) ha sido verificado. La zona de precios está fijada y el motor monitorea la interacción de cada tick/vela M5.
2. `TRIGGER_CONFIRMED` (*"Gatillo Confirmado"*): El precio tocó la zona proyectada y cumplió la condición de cierre de cuerpo favorable. Se genera la señal de compra o venta de alta prioridad.
3. `IDEA_INVALIDATED` (*"Idea Muerta/Invalidada"*): Se produjo una violación estructural (cierre de cuerpo en contra del nivel 50%, ruptura opuesta del POC o penetración profunda del FVG/Imbalance) o se alcanzó el límite de velas (TTL). El setup queda marcado como descartado.
4. `IN_TRADE`: Posición activa en broker con trailing y supervisión por `position_evaluator.py`.

---

## 5. ARQUITECTURA DE INTEGRACIÓN Y LAYOUT DE MÓDULOS (5 MÓDULOS)

Para cumplir con la directiva del usuario, el código se estructura limpiamente en 5 módulos desacoplados:

```text
backend/signals/institutional/
├── __init__.py                      # Exportación de la interfaz pública
├── types.py                         # Dataclasses: InstitutionalSetup, SetupType, SetupLifecycleState
├── price_action/                    # MÓDULO 1: Estructuras Price Action
│   ├── __init__.py
│   ├── hammer_m5.py                 # R1: Martillo H1 + Micro M5 (Sweep + BOS + FVG)
│   └── equilibrium_50.py            # R2: Mitad Vela Institucional H1 (50%) + Gatillo M5
├── volume/                          # MÓDULO 2: Volumen y Desbalances
│   ├── __init__.py
│   ├── volume_profile_poc.py        # R3: Perfil de Volumen Rango Fijo + POC Dinámico
│   └── volume_imbalance_m15.py      # R4: Volume Imbalance M15 (Desbalance de Cuerpos)
├── tracker.py                       # Gestor y repositorio en memoria de setups activos por símbolo
└── coordinator.py                   # Coordinador que evalúa señales institucionales para el Trader

backend/services/
├── trader.py                        # MÓDULO 3: Inyección de evaluación de setups institucionales
├── position_evaluator.py            # MÓDULO 3: Inyección de salidas preventivas por invalidación
└── trader_reporting.py              # MÓDULO 3: Serialización de setups en snapshot para el API

frontend/src/
├── types/
│   └── institutional.types.ts       # MÓDULO 4: Tipos TypeScript para setups, POC y zonas
├── components/
│   ├── Chart/
│   │   ├── CandleChart.tsx          # MÓDULO 4: Canvas rendering de niveles 50%, POC y FVG
│   │   └── overlays/
│   │       ├── drawInstitutional.ts # MÓDULO 4: Rutinas puras de renderizado en Canvas
│   │       └── drawVolumeProfile.ts # MÓDULO 4: Barra lateral de perfil de volumen
│   └── Institutional/
│       └── InstitutionalPanel.tsx   # MÓDULO 4: Panel visual de estado de setups activos

tests/institutional/                 # MÓDULO 5: QA y Pruebas Unitarias de Precisión
├── __init__.py
├── test_setup_hammer_m5.py          # Pruebas R1 (Sintético y Real)
├── test_setup_equilibrium_50.py     # Pruebas R2 (Sintético y Real)
├── test_setup_volume_profile_poc.py # Pruebas R3 (Sintético y Real)
├── test_setup_volume_imbalance_m15.py# Pruebas R4 (Sintético y Real)
└── test_lifecycle_and_pipeline.py   # Pruebas de ciclo de vida FSM y pipeline
```

---

## 6. CONTRATOS DE INTERFAZ Y COMUNICACIÓN DE DATOS

### 6.1 Dataclass Backend (`InstitutionalSetup`)
```python
@dataclass
class InstitutionalSetup:
    id: str
    symbol: str
    setup_type: str                  # "HAMMER_M5_FVG", "EQUILIBRIUM_50", "VOLUME_PROFILE_POC", "VOLUME_IMBALANCE_M15"
    direction: str                   # "LONG" o "SHORT"
    state: SetupLifecycleState       # WAITING_RETEST, TRIGGER_CONFIRMED, IDEA_INVALIDATED, etc.
    created_at: datetime
    updated_at: datetime
    anchor_timeframe: str            # "H1" o "M15"
    trigger_timeframe: str           # "M5" o "M15"
    
    # Precios clave
    entry_price: float
    stop_loss_price: float
    take_profit_price: float
    invalidation_price: float
    
    # Datos específicos del setup
    anchor_high: float
    anchor_low: float
    level_50: float | None = None
    poc_price: float | None = None
    fvg_top: float | None = None
    fvg_bottom: float | None = None
    imbalance_top: float | None = None
    imbalance_bottom: float | None = None
    sweep_price: float | None = None
    bos_price: float | None = None
    
    # Histograma de volumen (solo para R3)
    volume_profile_bins: list[dict[str, float]] | None = None
    
    # Metadatos y explicaciones
    reasons: list[str] = field(default_factory=list)
    bars_active: int = 0
    max_ttl_bars: int = 36
```

### 6.2 Contrato JSON para API REST (`/api/market`) y Frontend
El endpoint `/api/market?symbol=XRPUSDT` extenderá el objeto `snapshot` con:
```json
{
  "symbol": "XRPUSDT",
  "snapshot": {
    "price": 0.5485,
    "status": "scanning",
    "institutional_setups": [
      {
        "id": "R2_XRPUSDT_1725757200",
        "setup_type": "EQUILIBRIUM_50",
        "direction": "LONG",
        "state_label": "Esperando Retesteo",
        "state_code": "WAITING_RETEST",
        "anchor_timeframe": "H1",
        "level_50": 0.5450,
        "anchor_high": 0.5550,
        "anchor_low": 0.5350,
        "stop_loss": 0.5345,
        "take_profit": 0.5650,
        "invalidation_price": 0.5450,
        "invalidation_rule": "Close M5 < 0.5450"
      },
      {
        "id": "R3_XRPUSDT_1725760800",
        "setup_type": "VOLUME_PROFILE_POC",
        "direction": "LONG",
        "state_label": "Gatillo Confirmado",
        "state_code": "TRIGGER_CONFIRMED",
        "anchor_timeframe": "M5",
        "poc_price": 0.5462,
        "vah_price": 0.5510,
        "val_price": 0.5410,
        "stop_loss": 0.5448,
        "take_profit": 0.5550,
        "volume_bins": [
          {"price": 0.5410, "volume": 14200.0},
          {"price": 0.5462, "volume": 89500.0},
          {"price": 0.5510, "volume": 21000.0}
        ]
      }
    ]
  }
}
```

---

## 7. ESPECIFICACIÓN DE LA SUITE DE PRUEBAS UNITARIAS (MÓDULO 5)

Para dar cumplimiento pleno al Criterio de Aceptación 1 (`[ ] Los 4 setups están implementados y cubiertos por pruebas unitarias automatizadas con series de datos sintéticos y reales`), se especifica la suite de testing utilizando `unittest` nativo de Python:

### 7.1 Pruebas Unitarias de R1 (`test_setup_hammer_m5.py`)
1. **Detección de Martillo H1:**
   - Serie con mecha inferior al 65%, cuerpo al 20%, mecha superior al 15% $\implies$ detecta `LONG_HAMMER`.
   - Serie con cuerpo al 50% $\implies$ rechaza patrón (no es martillo).
2. **Microestructura M5:**
   - Vela M5 barriendo el mínimo previo con rechazo rápido.
   - Vela M5 con ruptura alcista (BOS) con cuerpo por encima del máximo intermedio.
   - Verificación de creación de FVG en el tramo de impulso con cálculo exacto de `fvg_top` y `fvg_bottom`.
3. **Validación de Retesteo y Gatillo:**
   - Vela M5 tocando el FVG $\implies$ estado transiciona a `TRIGGER_CONFIRMED`.
   - Vela M5 cerrando por debajo del FVG $\implies$ estado transiciona a `IDEA_INVALIDATED`.

### 7.2 Pruebas Unitarias de R2 (`test_setup_equilibrium_50.py`)
1. **Cálculo Exacto del 50%:**
   - Vela H1: High = 100.0, Low = 90.0, Open = 91.0, Close = 99.0.
   - Comprobación: $\text{Equilibrium}_{50\%} == 95.0$.
   - Comprobación de SL: $\text{SL} == 89.95$ (debajo de la mecha de la vela H1).
2. **Disparador M5:**
   - Vela M5 toca 94.8 y cierra en 95.4 (vela verde) $\implies$ `TRIGGER_CONFIRMED`.
3. **Invalidación Estricta:**
   - Vela M5 toca 94.8 y cierra en 94.7 (cuerpo debajo del 50%) $\implies$ `IDEA_INVALIDATED` inmediato.

### 7.3 Pruebas Unitarias de R3 (`test_setup_volume_profile_poc.py`)
1. **Exactitud del Perfil de Volumen:**
   - Serie sintética de 10 velas con concentraciones específicas de volumen en precios conocidos.
   - Comprobación de que la función identifica el bin exacto de mayor volumen ($\text{POC}$).
2. **Disparador de Rebote en POC:**
   - Vela M5 con Low $\le$ POC y Close > POC (vela alcista) $\implies$ `TRIGGER_CONFIRMED`.
   - Vela M5 con Close < POC (vela bajista) $\implies$ `IDEA_INVALIDATED`.
3. **Stop Loss y Take Profit:**
   - Verificación de que SL queda asignado en el mínimo de la vela gatillo y TP en el máximo del tramo.

### 7.4 Pruebas Unitarias de R4 (`test_setup_volume_imbalance_m15.py`)
1. **Detección del Desbalance de Cuerpos:**
   - Vela 1 M15: Close = 1.2500. Vela 2 M15: Open = 1.2520 (mecha de vela 2 baja hasta 1.2490, entrecruzando mechas).
   - Comprobación: detecta `Volume Imbalance Alcista` en $[1.2500, 1.2520]$.
2. **Gatillo de Retesteo:**
   - Vela M15 penetra a 1.2510 y cierra en 1.2530 $\implies$ `TRIGGER_CONFIRMED`.
3. **Invalidación:**
   - Vela M15 penetra y cierra en 1.2495 (por debajo de la base del desbalance) $\implies$ `IDEA_INVALIDATED`.

### 7.5 Pruebas de Integración y No-Regresión (`test_lifecycle_and_pipeline.py`)
1. **Transiciones FSM:**
   - Verificación del avance de estados: `WAITING_RETEST` $\to$ `TRIGGER_CONFIRMED` $\to$ `IN_TRADE` $\to$ `COMPLETED`.
   - Expiración tras agotar el Time-to-Live (TTL).
2. **Inyección en Pipeline:**
   - Comprobación de que `InstitutionalCoordinator` emite `SignalDecision` aprobada con SL y TP válidos que son aceptados por `AccountTrader`.
   - Verificación de que la salida preventiva cierra la posición antes de pérdidas mayores si ocurre una invalidación en vivo.

---

## 8. PLAN DE IMPLEMENTACIÓN RECOMENDADO

Para garantizar el despliegue sincronizado entre los subagentes implementadores y el frontend:
1. **Fase 1 (Backend Core - Módulos 1 y 2):**
   - Implementar `backend/signals/institutional/` con los algoritmos matemáticos de R1, R2, R3, R4.
   - Implementar el `InstitutionalTracker` para la persistencia en memoria y la máquina de estados.
2. **Fase 2 (Pipeline & Execution - Módulo 3):**
   - Conectar el tracker al ciclo de evaluación en `trader.py`.
   - Enriquecer `trader_reporting.py` para exportar `institutional_setups` en `/api/market`.
   - Configurar `position_evaluator.py` para reaccionar a invalidaciones de setups activos.
3. **Fase 3 (Frontend & Visualizer - Módulo 4):**
   - Implementar las rutinas de dibujo en Canvas en `CandleChart.tsx` (franjas FVG, 50% lines, POC lines y badges de estado).
   - Crear el componente `InstitutionalPanel.tsx` para mostrar la tabla de setups en vivo.
4. **Fase 4 (QA & Tests - Módulo 5):**
   - Ejecutar la suite completa en `tests/institutional/` verificando 100% de éxito en sintéticos y datos reales de XRP y XAU.

---
*Fin del informe de arquitectura y relevamiento de Setups Institucionales.*
