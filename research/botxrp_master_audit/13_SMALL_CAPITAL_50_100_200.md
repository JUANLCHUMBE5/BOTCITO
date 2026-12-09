# 13. Optimización de Capital Pequeño ($50, $100, $200 y $500)

> **Alcance y Advertencia de Seguridad:** Análisis cuantitativo y de ingeniería de riesgo basado en evidencia verificada en [`DATA_SNAPSHOT.txt`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt), [`config/settings_real_profile.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings_real_profile.json) y [`backend/execution/execution.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/execution/execution.py). Los perfiles `SMALL_ACCOUNT_*` al final son **diseños experimentales documentados y NO están activados** en configuración ni en producción.

---

## 1. Diagnóstico Inicial: Por qué la Configuración Actual Rompe Cuentas Pequeñas

Al auditar `config/settings_real_profile.json` frente a `backend/execution/execution.py` (líneas 231–281), emergen **cuatro bloqueos estructurales** que hacen inviable operar $50–$200 con el perfil real actual:

1. **Riesgo base excesivo (`default_capital_fraction: 0.03`):** Arriesga **3.0% por trade** en perfil real (vs `0.01` en `config/settings.json`). Con la esperanza actual sin filtrar (`+0.023R`), el Monte Carlo muestra `P95_DD = 35.6%–36.5%` y `Prob(DD >= 30%) = 13.5%–14.4%`.
2. **Piso de lote forzado (`min_trade_volume_lots: 0.02`):** Los 6 activos habilitados (`USTECm`, `US500m`, `US30m`, `XAUUSDm`, `EURUSDm`, `EURJPYm`) tienen `min_trade_volume_lots: 0.02`. En `execution.py:234`, el bot calcula `minimum = max(volume_min_broker, 0.02)` y en `execution.py:273` **rechaza la orden** si `minimum * loss_per_lot > risk_budget`. En una cuenta de $50–$100 en Exness Standard, 0.02 lotes duplica el riesgo mínimo natural de 0.01 y bloquea casi todas las entradas válidas (o obliga a sobre-riesgo si se desactiva el control).
3. **Umbrales de protección en USD fijos descalibrados:** `profit_lock_activation_usd: 45.0`, `profit_lock_floor_usd: 30.0` y `giveback_floor_activation_usd: 50.0` están pensados para cuentas grandes. En una cuenta de $50–$200, un trade jamás alcanzará +$45 flotantes con riesgo sano (+22.5% a +90% en una sola operación), dejando inoperante el *profit lock*.
4. **Exposición simultánea y cooldowns abiertos:** `max_simultaneous_positions: 10` (topado internamente a 8 en `backend/risk/risk.py:108`), `second_position_requires_protected: false`, `third_position_requires_protected: false`, `post_loss_cooldown_minutes: 0` y `max_daily_entries: 0`. En capital pequeño, 3–4 pérdidas simultáneas pueden disparar *margin call* o activar el *circuit breaker* en minutos.

---

## 2. Comparativa de Cuentas: Exness Standard vs. Exness Standard Cent

> **Nota de Verificación:** La Sección 6 de `DATA_SNAPSHOT.txt` (`ESPECIFICACIONES REALES MT5`) se encontraba vacía al momento de la auditoría por ausencia de volcado vivo de MT5. Por rigor, se separan los parámetros **verificados del repositorio** (`fixed_stop_loss_pct`, precios observados en `DATA_SNAPSHOT.txt`, `min_trade_volume_lots`) de las especificaciones contractuales **referenciales de Exness** (pendientes de confirmar con `mt5.symbol_info()` antes de cualquier despliegue real).

| Dimensión | Exness Standard (`*m`) | Exness Standard Cent (`*c`) | Impacto en Cuentas $50–$200 |
| :--- | :--- | :--- | :--- |
| **Unidad de balance** | USD ($100 = 100 USD) | USC / Centavos ($100 = 10,000 USC) | En Cent, $50 operan como 5,000 unidades con granularidad fina. |
| **Tamaño de contrato FX (ref.)** | 100,000 unidades / lote | 1,000 unidades / lote (1/100) | 0.01 lote Cent = 0.0001 lote Standard (100× más preciso). |
| **Lote mínimo del bróker (ref.)** | 0.01 lote | 0.01 lote Cent | En Standard, 0.01 en `XAUUSDm` (~$4,000 × 0.20% SL ≈ $8/lote → **$8.00 en 0.01** si 1 lote=100 oz) **excede el 1%–3% de $50, $100 y $200**. |
| **Piso actual en repo** | `min_trade_volume_lots: 0.02` | Requiere sufijo `*c` y `0.01` | Con `0.02` en Standard, el riesgo mínimo en Oro/Índices rompe presupuestos < $500. |
| **Instrumentos disponibles** | FX, Oro, Índices (`USTECm`, `US500m`, `US30m`), Cripto | Principalmente FX Majors/Crosses y Metales (`XAUUSDc`); índices suelen estar limitados/ausentes | **Trade-off clave:** `USTECm` (mejor índice en ZBR) requiere Standard; FX + Oro con riesgo real de 0.5%–1.5% en $50–$100 requiere **Standard Cent**. |
| **Veredicto por capital** | Viable solo desde **$200** (solo FX 0.01) y pleno desde **$500+** | **Obligatorio para $50 y $100**; altamente recomendado para **$200** | Evita el problema de "riesgo mínimo > presupuesto" y la discretización brusca del lotaje. |

### Ejemplo aritmético de discretización (SL técnico verificado en `settings_real_profile.json`)
- **`EURUSDm`** (`fixed_stop_loss_pct = 0.0016`, ≈ 18 pips): en Exness Standard, `0.01` lote ≈ **$1.80 de riesgo por SL** (y `0.02` ≈ **$3.60**). Con $50 de capital, `0.01` ya equivale a **3.6% de riesgo** (y `0.02` a **7.2%**). En **Standard Cent**, ese mismo SL puede dimensionarse exactamente a **$0.25–$0.50** (0.5%–1.0%).
- **`XAUUSDm`** (`fixed_stop_loss_pct = 0.0020`, precio observado `~$3,633–$4,432` en `DATA_SNAPSHOT.txt`, distancia SL `~$7.3–$8.9`): en Standard (100 oz/lote), `0.01` lote arriesga **~$7.30–$8.90 por trade** (14.6%–17.8% de una cuenta de $50; 3.6%–4.5% de $200). En **Standard Cent**, es divisible hasta ~$0.08 por trade.

---

## 3. Matriz Completa de Riesgo por Operación (0.25% a 3.0%)

Riesgo monetario por trade (**1R**) y colchón de supervivencia ante rachas negativas (asumiendo riesgo fijo sobre capital inicial; en la práctica con interés compuesto el DD cae ligeramente más lento):

| Capital | 0.25% (Ultra-def.) | 0.50% (Conserv.) | 1.00% (Óptimo) | 1.50% (Moderado) | 2.00% (Techo sano) | 3.00% (Actual real — Peligroso) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **$50** | $0.13 | $0.25 | **$0.50** | $0.75 | $1.00 | $1.50 |
| **$100** | $0.25 | $0.50 | **$1.00** | $1.50 | $2.00 | $3.00 |
| **$200** | $0.50 | $1.00 | **$2.00** | $3.00 | $4.00 | $6.00 |
| **$500** | $1.25 | $2.50 | **$5.00** | $7.50 | $10.00 | $15.00 |
| **Pérdidas seguidas para -20% DD** | 80 | 40 | **20** | 13.3 | 10 | 6.7 |
| **Pérdidas seguidas para -30% DD** | 120 | 60 | **30** | 20 | 15 | 10 |
| **Impacto de MaxL empírico (7 en XAU)** | -1.75% | -3.50% | **-7.00%** | -10.50% | -14.00% | **-21.00%** |
| **Viabilidad Exness Standard (0.01)** | Solo >$1,000 | Solo >$500 | Desde ~$200 (FX) / $500+ (mix) | Desde ~$200 (FX) | Desde ~$100–$200 (FX) | No recomendado por DD |
| **Viabilidad Exness Standard Cent** | Sí ($50+) | Sí ($50+) | **Sí ($50+)** | Sí ($50+) | Sí ($50+) | No recomendado por DD |

---

## 4. Simulación Monte Carlo (2,000 Rutas, 100 Trades)

Datos exactos extraídos de `DATA_SNAPSHOT.txt` (Sección 7) comparando la distribución empírica actual (`ACTUAL_68_ZBR`, `n=68`, `avgR = +0.023R/trade`) frente al escenario filtrado (`POST_FILTRO_LONG_LIKE`, `n=40`, `avgR = +0.214R/trade`):

### 4.1 Serie Actual Sin Filtrar (`ACTUAL_68_ZBR`: `+0.023R/trade`)

| Capital | Riesgo % (1R) | Mediana 100 Trades | Retorno Mediano | P95 Max Drawdown | Prob(DD ≥ 30%) | Evaluación |
| :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **$50** | 0.5% ($0.25) | $50.48 | +1.0% | 7.0% | 0.0% | Sobrevive, pero casi plano |
| **$50** | 1.0% ($0.50) | $51.23 | +2.5% | 13.4% | 0.0% | Seguro, edge insuficiente |
| **$50** | 2.0% ($1.00) | $51.45 | +2.9% | 25.4% | 1.2% | Alto DD para retorno mínimo |
| **$50** | 3.0% ($1.50) | $51.60 | +3.2% | **35.6%** | **13.7%** | **Inaceptable** (riesgo actual) |
| **$100** | 0.5% ($0.50) | $100.98 | +1.0% | 6.9% | 0.0% | Sobrevive, casi plano |
| **$100** | 1.0% ($1.00) | $102.30 | +2.3% | 13.5% | 0.0% | Seguro, edge insuficiente |
| **$100** | 2.0% ($2.00) | $103.07 | +3.1% | 25.5% | 1.4% | DD elevado |
| **$100** | 3.0% ($3.00) | $104.38 | +4.4% | **35.9%** | **13.5%** | **Inaceptable** |
| **$200** | 0.5% ($1.00) | $201.99 | +1.0% | 7.2% | 0.0% | Sobrevive, casi plano |
| **$200** | 1.0% ($2.00) | $203.70 | +1.9% | 13.7% | 0.0% | Seguro, edge insuficiente |
| **$200** | 2.0% ($4.00) | $206.52 | +3.3% | 26.0% | 1.3% | DD elevado |
| **$200** | 3.0% ($6.00) | $208.71 | +4.4% | **35.7%** | **13.9%** | **Inaceptable** |
| **$500** | 0.5% ($2.50) | $506.39 | +1.3% | 6.8% | 0.0% | Sobrevive, casi plano |
| **$500** | 1.0% ($5.00) | $510.97 | +2.2% | 13.6% | 0.0% | Seguro, edge insuficiente |
| **$500** | 2.0% ($10.00) | $511.59 | +2.3% | 26.1% | 1.6% | DD elevado |
| **$500** | 3.0% ($15.00) | $523.92 | +4.8% | **36.5%** | **14.4%** | **Inaceptable** |

### 4.2 Serie Filtrada (`POST_FILTRO_LONG_LIKE`: `+0.214R/trade`)

| Capital | Riesgo % (1R) | Mediana 100 Trades | Retorno Mediano | P95 Max Drawdown | Prob(DD ≥ 30%) | Evaluación |
| :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **$50** | 0.5% ($0.25) | $55.70 | +11.4% | 2.9% | 0.0% | Muy conservador |
| **$50** | 1.0% ($0.50) | $61.66 | +23.3% | 6.0% | 0.0% | **Óptimo supervivencia/crecimiento** |
| **$50** | 2.0% ($1.00) | $75.64 | +51.3% | 11.4% | 0.0% | Agresivo controlado (solo tras validación) |
| **$50** | 3.0% ($1.50) | $92.84 | +85.7% | 17.0% | 0.1% | Techo extremo (no usar en real sin OOS) |
| **$100** | 0.5% ($0.50) | $111.29 | +11.3% | 2.8% | 0.0% | Muy conservador |
| **$100** | 1.0% ($1.00) | $123.54 | +23.5% | 5.8% | 0.0% | **Óptimo** |
| **$100** | 2.0% ($2.00) | $150.15 | +50.2% | 11.7% | 0.0% | Agresivo controlado |
| **$100** | 3.0% ($3.00) | $184.80 | +84.8% | 17.2% | 0.0% | Excesivo ante degradación OOS |
| **$200** | 0.5% ($1.00) | $222.18 | +11.1% | 3.0% | 0.0% | Muy conservador |
| **$200** | 1.0% ($2.00) | $245.66 | +22.8% | 5.9% | 0.0% | **Óptimo** |
| **$200** | 2.0% ($4.00) | $302.59 | +51.3% | 11.8% | 0.0% | Crecimiento sólido si edge se sostiene |
| **$200** | 3.0% ($6.00) | $364.77 | +82.4% | 16.5% | 0.1% | No recomendado por sensibilidad a sesgo |
| **$500** | 0.5% ($2.50) | $556.50 | +11.3% | 2.9% | 0.0% | Conservador |
| **$500** | 1.0% ($5.00) | $618.50 | +23.7% | 5.8% | 0.0% | **Óptimo** |
| **$500** | 2.0% ($10.00) | $751.69 | +50.3% | 11.9% | 0.0% | Escala institucional ligera |
| **$500** | 3.0% ($15.00) | $915.96 | +83.2% | 16.7% | 0.0% | Excesivo si baja WR |

**Conclusión estadística clave:** Subir el riesgo de 1% a 3% con el sistema sin filtrar apenas mueve el retorno mediano (+2.3% → +4.4% en 100 trades) pero **triplica el drawdown P95 (13.5% → 35.9%)** y abre un **~14% de probabilidad de perder ≥30% del capital**. Mejorar la esperanza (eliminando `US500m`, `US30m`, shorts tóxicos en `USTECm` y horas perdedoras 12:00–14:59 / 19:00–23:59 Lima) multiplica por **~10× el retorno mediano** con **menos de la mitad de drawdown**.

---

## 5. Diseño Experimental de Perfiles (NO ACTIVADOS)

> **Estado:** `DRAFT / EXPERIMENTAL — NO APLICADO EN config/`. Requiere validación previa de ≥100 trades en demo/cent con esperanza verificada `>= +0.15R` y corrección previa de los bugs de riesgo (`EUR_EXPOSURE`, `min_trade_volume_lots`, `EURJPYm` JPY divisor).

| Parámetro | `SMALL_ACCOUNT_50` | `SMALL_ACCOUNT_100` | `SMALL_ACCOUNT_200` |
| :--- | :--- | :--- | :--- |
| **Tipo de cuenta Exness** | **Standard Cent** (`*c`) obligatorio | **Standard Cent** (`*c`) obligatorio | **Standard Cent** (recomendado) o Standard (solo FX 0.01) |
| **Riesgo base (`default_capital_fraction`)** | `0.01` (1.0% = $0.50) *(0.5% si DD > 8%)* | `0.01` (1.0% = $1.00) *(1.5% solo tras 100t OOS)* | `0.0125` (1.25% = $2.50) *(techo 1.5%)* |
| **Lote mínimo (`min_trade_volume_lots`)** | `0.01` (Cent) | `0.01` (Cent) | `0.01` |
| **Máx. posiciones simultáneas** | **1** (estricto) | **2** (2ª solo si 1ª en BE) | **2** (3ª solo si previas en BE) |
| **`second_position_requires_protected`** | `true` | `true` | `true` |
| **`max_unprotected_per_bucket`** | `1` (incluyendo `EUR_EXPOSURE`) | `1` (incluyendo `EUR_EXPOSURE`) | `1` (incluyendo `EUR_EXPOSURE`) |
| **Límite de pérdida diaria (Circuit Breaker)** | `3.0%` / `$1.50` (3R) | `3.0%` / `$3.00` (3R) | `3.5%` / `$7.00` (~2.8R) |
| **Límite de pérdida semanal (nuevo)** | `6.0%` / `$3.00` | `6.0%` / `$6.00` | `7.0%` / `$14.00` |
| **Máx. entradas diarias (`max_daily_entries`)** | `4` | `5` | `6` |
| **Cooldown post-pérdida (`loss_reentry_cooldown_minutes`)** | `30` min (pausa sesión tras 2 losses) | `20` min (pausa sesión tras 3 losses) | `15` min (pausa sesión tras 3 losses) |
| **Activos permitidos (whitelist)** | `EURUSDc`, `XAUUSDc` (solo en Cent) | `EURUSDc`, `EURJPYc`, `XAUUSDc` | `EURUSDm/c`, `EURJPYm/c`, `XAUUSDc`, `USTECm` (solo si Standard y riesgo ≤ 1.5%) |
| **Activos excluidos** | `US500m`, `US30m`, Cripto, Acciones | `US500m`, `US30m`, Cripto, Acciones | `US500m`, `US30m`, Cripto, Acciones |
| **Ventana horaria activa (America/Lima)** | `05:00–08:59` y `11:00–11:59` | `05:00–08:59`, `11:00–11:59`, `16:00–16:59` | `05:00–08:59`, `11:00–11:59`, `16:00–16:59` |
| **`profit_lock_activation_usd` / `floor`** | `$1.00` / `$0.65` (2R / 1.3R) | `$2.00` / `$1.30` (2R / 1.3R) | `$5.00` / `$3.25` (2R / 1.3R) |
| **Objetivo realista mensual (post-filtro)** | +8% a +18% ($4–$9/mes) | +10% a +20% ($10–$20/mes) | +12% a +25% ($24–$50/mes) |

### Regla de promoción entre perfiles
Ninguna cuenta de $50–$200 debe pasar a riesgo >1.5% ni a Exness Standard sin cumplir **los 3 requisitos**: (1) ≥100 operaciones cerradas fuera de muestra (OOS) en el mismo régimen, (2) `Profit Factor >= 1.35` y `Expectancy >= +0.15R`, y (3) cero eventos `exchange_desync_closed` no reconciliados.
