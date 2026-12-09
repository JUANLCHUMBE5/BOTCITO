# 24. Viabilidad Matemática de Metas Financieras ($5–$50/Sesión y $100/Día)

> **Principio de Honestidad Cuantitativa:** Este documento evalúa con rigor aritmético qué metas diarias/por sesión son matemáticamente alcanzables sin destruir la cuenta, basándose en los cálculos verificados de [`DATA_SNAPSHOT.txt`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt) (Secciones 4, 7 y 8). No se prometen rendimientos ni se asume apalancamiento destructivo.

---

## 1. Marco Matemático Base

El beneficio esperado por sesión no depende del deseo del operador, sino de tres variables medibles:
$$\mathbb{E}[\text{USD/sesión}] = N_{\text{trades/sesión}} \times E_R \times (1R_{\text{USD}})$$
donde:
- $N_{\text{trades/sesión}}$: número de operaciones limpias por sesión (supuesto realista sin sobreoperar: **3 trades/sesión**, 2 sesiones/día = 6 trades/día).
- $E_R$: esperanza matemática en múltiplos de riesgo (**R**) por operación.
- $1R_{\text{USD}} = \text{Capital} \times r\%$: riesgo monetario sano por operación (`1.0%` óptimo; `1.5%` moderado; `2.0%` techo máximo sano).

Despejando el capital mínimo requerido para sostener una meta $M$ por sesión:
$$1R_{\text{req}} = \frac{M}{N_{\text{trades/sesión}} \times E_R}, \qquad \text{Capital}_{\min} = \frac{1R_{\text{req}}}{r\%}$$

---

## 2. Tabla Maestra de Viabilidad (Escenario Optimizado Realista: `E = +0.20R/trade`)

Siguiendo la Sección 8 de `DATA_SNAPSHOT.txt` (`Expectancy = +0.20R/trade`, `3 trades limpios/sesión` → **`+0.60R/sesión`** promedio, **`+1.20R/día`** en 2 sesiones):

| Meta por Sesión | Meta Diaria (2 sesiones) | 1R Requerido (USD) | Capital Mínimo @2.0% (Techo sano) | Capital Mínimo @1.5% (Moderado) | Capital Mínimo @1.0% (Óptimo) | Retorno Mensual Implícito (20 días @1%) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **$5 / sesión** | **$10 / día** | $8.33 | **$417** | $556 | **$833** | +24.0% / mes |
| **$10 / sesión** | **$20 / día** | $16.67 | **$833** | $1,111 | **$1,667** | +24.0% / mes |
| **$15 / sesión** | **$30 / día** | $25.00 | **$1,250** | $1,667 | **$2,500** | +24.0% / mes |
| **$20 / sesión** | **$40 / día** | $33.33 | **$1,667** | $2,222 | **$3,333** | +24.0% / mes |
| **$25 / sesión** | **$50 / día** | $41.67 | **$2,083** | $2,778 | **$4,167** | +24.0% / mes |
| **$30 / sesión** | **$60 / día** | $50.00 | **$2,500** | $3,333 | **$5,000** | +24.0% / mes |
| **$50 / sesión** | **$100 / día** | $83.33 | **$4,167** | $5,556 | **$8,333** | +24.0% / mes |

> **Nota sobre varianza real:** Incluso con el capital correcto ($4,167–$8,333 para $50/sesión), **$50/sesión es un promedio estadístico, NO una cuota fija diaria**. Habrá sesiones de `-$200` y sesiones de `+$300`; el promedio converge únicamente a lo largo de 60–100+ operaciones.

### 2.1 Advertencia crítica: ¿Qué pasa con la esperanza ACTUAL sin filtrar (`+0.023R/trade`)?
En `DATA_SNAPSHOT.txt` (Sección 7), la serie real actual `ACTUAL_68_ZBR` tiene una esperanza de **`+0.023R/trade`** (`+0.069R/sesión` en 3 trades). Con ese edge actual:
- Para promediar **$5/sesión**, se requeriría `1R = $72.46` → **$3,623 @2%** o **$7,246 @1%**.
- Para promediar **$50/sesión ($100/día)**, se requeriría `1R = $724.64` → **$36,232 @2%** o **$72,464 @1%**.

**Conclusión ineludible:** Antes de depositar más capital, es obligatorio elevar la esperanza real de `+0.023R` a **`>= +0.15R–0.20R`** mediante los filtros de activos, dirección y sesiones (validados en demo/cent sobre ≥100 trades). Escalar capital sobre `+0.023R` solo amplifica comisiones y ruido.

---

## 3. Por qué NO es Viable Forzar $50/Sesión ($100/Día) con $50, $100 o $200

Forzar una meta de `$50/sesión` (`1R = $83.33` incluso bajo un edge excelente de `+0.20R`) sobre cuentas de `$50–$200` viola las leyes básicas de probabilidad y gestión de riesgo:

| Capital Disponible | Meta $50/sesión en % del Capital | Meta $100/día en % del Capital | Riesgo por Trade Requerido (`1R=$83.33`) | Pérdidas Consecutivas hasta Quiebra | Veredicto Matemático |
| :---: | :---: | :---: | :---: | :---: | :--- |
| **$50** | **+100% / sesión** | **+200% / día** | **166.7% por trade** | **< 1 pérdida** (imposible) | **IMPOSIBLE** — Margen insuficiente / ruina inmediata |
| **$100** | **+50% / sesión** | **+100% / día** | **83.3% por trade** | **1 pérdida = -83% equity** | **INVIABLE** — Requiere +500% para recuperarse de 1 SL |
| **$200** | **+25% / sesión** | **+50% / día** | **41.7% por trade** | **2 pérdidas = -83% equity** | **INVIABLE** — Con MaxL empírico de 2–7, ruina ~100% |
| **$500** | **+10% / sesión** | **+20% / día** | **16.7% por trade** | **4–5 pérdidas = >70% DD** | **INVIABLE** — Destruye cuenta en 1 mala semana |

### Tres razones estructurales adicionales por las que forzar cuotas en USD destruye cuentas pequeñas
1. **Asimetría de recuperación del Drawdown:** Perder 50% exige ganar +100% para volver a cero; perder 80% exige +400%. Con riesgo >10% por trade, una racha completamente normal de 4–5 pérdidas (ya observada en `USTECm`, `US500m`, `US30m`, `EURJPYm` y `XAUUSDm`) deja la cuenta matemáticamente irrecuperable.
2. **Prueba de absurdo compuesto:** Ganar +25% diario de forma sostenida sobre $200 convertiría $200 en **más de $17 millones en 50 días hábiles**. Ningún fondo cuantitativo del planeta sostiene ese rendimiento; exigirle eso a un bot de 1m garantiza sobreapalancamiento y quiebra.
3. **Distorsión operativa del bot:** Configurar metas diarias fijas desproporcionadas empuja al operador a desactivar filtros horarios, quitar el *circuit breaker*, aumentar `default_capital_fraction` o activar Martingala para "alcanzar la cuota", destruyendo exactamente la ventaja estadística que hace rentable al sistema.

---

## 4. Metas Realistas por Tramo de Capital y Hoja de Ruta de Escalado

Bajo el escenario **post-filtro validado** (`E = +0.20R/trade`, `3 trades/sesión`, `2 sesiones/día`, riesgo sano `1.0%–1.5%`):

| Capital | Riesgo Sano (1R) | Meta Realista / Sesión | Meta Realista / Día | Proyección Mensual Sana (20 días) | Tipo de Cuenta Recomendado |
| :---: | :---: | :---: | :---: | :---: | :--- |
| **$50** | $0.50 (1.0%) | **$0.30** | **$0.60** | +$6 a +$12 (+12%–24%) | Exness Standard Cent |
| **$100** | $1.00 (1.0%) | **$0.60** | **$1.20** | +$12 a +$24 (+12%–24%) | Exness Standard Cent |
| **$200** | $2.50 (1.25%) | **$1.50** | **$3.00** | +$30 a +$60 (+15%–30%) | Exness Standard Cent (o Standard FX) |
| **$500** | $7.50 (1.5%) | **$4.50** | **$9.00** | +$90 a +$180 (+18%–36%) | Exness Standard |
| **$1,000** | $15.00 (1.5%) | **$9.00** | **$18.00** | +$180 a +$360 (+18%–36%) | Exness Standard |
| **$2,500** | $37.50 (1.5%) | **$22.50** | **$45.00** | +$450 a +$900 (+18%–36%) | Exness Standard |
| **$5,000** | $75.00 (1.5%) | **$45.00** | **$90.00** | +$900 a +$1,800 (+18%–36%) | Exness Standard |
| **$8,500** | $85.00 (1.0%) | **$51.00** | **$102.00** | +$1,020 a +$2,040 (+12%–24%) | Exness Standard (óptimo institucional) |

### Hoja de Ruta Recomendada (Enfoque Profesional)
1. **Fase 0 — Reparar Edge y Riesgo (Demo / $50–$100 Cent):** Elevar `Expectancy` de `+0.023R` a `>= +0.15R` en ≥100 trades OOS, cerrar la brecha `EUR_EXPOSURE`, eliminar `min_trade_volume_lots: 0.02`, añadir límite semanal y resolver `exchange_desync_closed`.
2. **Fase 1 — Prueba de Consistencia ($100–$200 Cent, riesgo 1%):** Objetivo no es vivir del bot, sino completar 2–3 meses consecutivos positivos con `MaxDD < 10%` y cero incumplimientos del circuit breaker.
3. **Fase 2 — Escalado a $500–$1,000 (Standard, riesgo 1%–1.5%):** Alcanza de forma orgánica la banda de **$5–$10/sesión ($10–$20/día)**.
4. **Fase 3 — Escalado a $4,200–$8,500 (vía reinversión + aportes externos):** Recién en este tramo la meta de **$50/sesión ($100/día)** se vuelve estadísticamente sostenible sin poner en peligro el patrimonio.
