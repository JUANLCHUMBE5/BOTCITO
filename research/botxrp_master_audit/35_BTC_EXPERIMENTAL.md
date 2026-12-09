# 35_BTC_EXPERIMENTAL.md — Auditoría Experimental de `BTCUSDTm` (Evaluación de 7° Mercado)

## 1. Especialista responsable
- **Equipo principal:** `trade-forensics` + especialistas de mercado (`xauusd-specialist`, `ustec-specialist`, `eurjpy-specialist`)

## 2. Objetivo
Evaluar con datos reales de PostgreSQL, configuración actual y simulación de riesgo en Exness Standard si `BTCUSDTm` debe permanecer desactivado o considerarse como 7° mercado, analizando su rendimiento histórico (`demo`, `paper`, `real`, `26 Nov – 03 Dic`), volatilidad, costos/fricción, disponibilidad en Exness MT5 y compatibilidad con cuentas pequeñas de `$50`, `$100` y `$200`.

## 3. Fuentes
- [BIG_MOVES_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/BIG_MOVES_SNAPSHOT.txt#L25-L38) (histórico `BTCUSDTm` por modo y simulación de lotajes `0.01–0.04`)
- [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt#L11-L18) y [L31](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt#L31) (cierres non-Top6 del `02 Dic` y outlier `exchange_desync_closed`)
- [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L12), [L109-L126](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L109-L126), [L209-L234](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L209-L234)
- [risk.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/risk/risk.py#L15) (bucket `CRYPTO_BETA`) y [zone_bos_retest.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/signals/zone_bos_retest.py#L286) (`rr_target = 2.0` para BTC)

## 4. Evidencia

### 4.1 Rendimiento histórico verificado en PostgreSQL (`BIG_MOVES_SNAPSHOT.txt`)
`BTCUSDTm` presenta **expectativa matemática negativa en absolutamente todos los modos registrados** (469 cierres acumulados entre `demo`, `paper` y `real`):

| Segmento / Modo | `n` | Win Rate | Net PnL | Avg Win | Avg Loss | Ratio `AvgW/|AvgL|` | Best Trade | Worst Trade |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Demo** | 161 | `60.2%` | **`-$9.79`** | `$1.11` | `-$1.84` | `0.60` | `+$5.15` | `-$7.86` |
| **Paper** | 153 | `49.0%` | **`-$32.31`** | `$1.12` | `-$1.50` | `0.75` | `+$5.08` | `-$5.03` |
| **Real** | 155 | `53.5%` | **`-$29.05`** | `$1.29` | `-$1.92` | `0.67` | `+$7.88` | `-$11.14` |
| **Reciente (`26 Nov – 03 Dic`)** | 152 | `59.9%` (`91 W`) | **`-$10.58`** | N/D | N/D | N/D | N/D | N/D |

- **Evidencia puntual `02 Dic` (`DATA_SNAPSHOT.txt`):** 5 cierres fuera del Top 6 correspondieron a `BTCUSDTm` entre `06:45` y `07:19` con neto **`-$3.18`**: 4 salidas consecutivas por `crypto_htf_macro_invalidation_long` (`-$0.80`, `-$1.22`, `-$0.86`, `-$1.27` en apenas 9 minutos, sobre-operando lotes `0.08–0.09`) y 1 `mt5_stop_loss` positivo (`+$0.97`).
- **Riesgo de desincronización verificado:** En `mode=real` (`2026-09-06 22:28:16`), `BTCUSDTm` registró un `exchange_desync_closed` de **`-$11.14`** con apenas `0.02` lotes (`@ 79,916.75`).

### 4.2 Volatilidad, configuración actual y disponibilidad en Exness MT5
- **Disponibilidad en Exness MT5:** `BTCUSDTm` está disponible 24/7 en Exness Standard y figura en `config/settings.json:L12`, pero **actualmente está correctamente desactivado** (`"execution_enabled": false` en `settings.json:L210`).
- **Configuración actual (`settings.json:L209-L234`):**
  - `trade_volume_lots = 0.04`, `fixed_stop_loss_pct = 0.0035` (`0.35%`), `breakeven_trigger_pct = 0.001` (`0.10%`), `trailing_activation_pct = 0.0055` (`0.55%`), `trailing_distance_pct = 0.0028` (`0.28%`), `blocked_utc_hours = []` (opera 24/7 sin filtro horario).
  - Cuenta con feed auxiliar `whale_flow` (`settings.json:L109-L126`, mapeo `BTCUSDTm -> BTCUSDT`, solo informativo).
  - `zone_bos_retest.py` usa `rr_target = 2.0` para BTC (menor al `3.0` del resto), pero con `breakeven_trigger_pct = 0.001` (`0.10%`, menos de un tercio del SL `0.35%`) la volatilidad normal de BTC barre el BE y produce un **payoff invertido (`AvgW $1.11–$1.29` vs `AvgL -$1.50 a -$1.92`)**.
- **Costos y fricción:** Aunque `open_fee_rate = 0.0` y `funding_fee_rate_per_4h = 0.0` en `settings.json`, en Exness Standard el costo está embebido en el **spread variable de cripto CFD** (significativamente más alto en relación a un BE de `0.10%` y en velas rápidas de fin de semana/madrugada). *Nota:* La sección 6 de `DATA_SNAPSHOT.txt` (`ESPECIFICACIONES REALES MT5`) está vacía, por lo que el spread promedio en puntos exacto del broker no está tabulado en los snapshots (`datos insuficientes`).

### 4.3 Compatibilidad con cuentas pequeñas (`$50 / $100 / $200` en Exness Standard)
Datos verificados de `BIG_MOVES_SNAPSHOT.txt:L38`:

| Lote `BTCUSDTm` | Riesgo por Stop (USD) | % de Cuenta `$50` | % de Cuenta `$100` | % de Cuenta `$200` | Veredicto (Regla `<= 2%` riesgo sano) |
| :---: | :---: | :---: | :---: | :---: | :--- |
| **`0.01`** | **`$3.50`** | **`7.0%`** (Inviable) | **`3.5%`** (Alto) | **`1.8%`** (Límite) | Solo viable desde `>= $200` |
| **`0.02`** | **`$7.00`** | **`14.0%`** | **`7.0%`** | **`3.5%`** | Inviable en `$50/$100/$200` |
| **`0.03`** | **`$10.50`** | **`21.0%`** | **`10.5%`** | **`5.2%`** | Inviable |
| **`0.04`** (config actual) | **`$14.00`** | **`28.0%`** | **`14.0%`** | **`7.0%`** | **Riesgo de ruina** |

## 5. Archivos afectados
- [BIG_MOVES_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/BIG_MOVES_SNAPSHOT.txt#L25-L38)
- [DATA_SNAPSHOT.txt](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/DATA_SNAPSHOT.txt#L11-L31)
- [settings.json](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json#L209-L234)
- [risk.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/backend/risk/risk.py#L15)

## 6. Consultas realizadas
- Análisis de los 4 bloques históricos de `BTCUSDTm` en `BIG_MOVES_SNAPSHOT.txt` (`demo`, `paper`, `real`, `26 Nov – 03 Dic`).
- Revisión de cierres de `BTCUSDTm` el `02 Dic` y outlier `real` en `DATA_SNAPSHOT.txt`.
- Inspección de parámetros de `BTCUSDTm` y `whale_flow` en `config/settings.json`.

## 7. Métricas Clave de Decisión

| Criterio de Evaluación | Resultado Verificado (`BTCUSDTm`) | Cumple Umbral de Producción |
| :--- | :--- | :---: |
| Expectativa histórica (`demo / paper / real`) | `-$9.79` / `-$32.31` / `-$29.05` (total `-$71.15` en `n=469`) | **NO** |
| Consistencia reciente (`26 Nov – 03 Dic`) | `n=152`, `WR=59.9%`, `Net=-$10.58` | **NO** |
| Ratio `AvgW / |AvgL|` | `0.60` (demo), `0.75` (paper), `0.67` (real) | **NO** |
| Riesgo mínimo (`0.01` lote) sobre `$50 / $100 / $200` | `7.0%` / `3.5%` / `1.8%` | **NO** en `$50/$100`; límite en `$200` |
| Estado actual en `settings.json` | `execution_enabled: false` | Correctamente bloqueado |

## 8. Hallazgos

### Resultados verificados
1. **Veredicto definitivo: NO incorporar `BTCUSDTm` automáticamente como 7° mercado.** Ha perdido dinero de forma sistemática en `demo` (`-$9.79`), `paper` (`-$32.31`), `real` (`-$29.05`) y en la ventana reciente (`-$10.58`).
2. **El problema no es falta de acierto sino asimetría negativa severa:** Incluso con `60.2%` de Win Rate en demo, `BTCUSDTm` pierde dinero porque `AvgW ($1.11)` es casi la mitad de `AvgL (-$1.84)`, agravado por `breakeven_trigger_pct = 0.001` (`0.10%`) y sobre-operación en ráfagas (`4` salidas `crypto_htf_macro_invalidation_long` en 9 minutos el `02 Dic`).
3. **Incompatibilidad matemática con cuentas de `$50` y `$100`:** El lote mínimo (`0.01 = $3.50`) equivale a `7.0%` y `3.5%` del capital por operación, y el lote configurado (`0.04 = $14.00`) equivale a `28%` de `$50`.

### Hipótesis
- **H1 (Viabilidad futura solo como experimento aislado):** `BTCUSDTm` podría evaluarse en un *sandbox* separado (nunca en el portafolio principal) únicamente si: (a) se corrige la gestión de salidas a múltiplos R (`BE >= +1.2R`, sin `0.10%`), (b) se limita la operación a ventanas de liquidez NY (evitando chop 24/7), (c) se elimina el disparo repetitivo en ráfagas de `crypto_htf_macro_invalidation_long`, y (d) el capital de cuenta es `>= $200–$350` con validación OOS positiva (`PF > 1.3`, `n >= 100`).

## 9. Severidad
- **ALTA (P1 — Prevención de pérdida):** Mantener `BTCUSDTm` con `"execution_enabled": false`. Activarlo en el estado actual introduciría esperanza matemática negativa verificada y riesgo de drawdown excesivo en cuentas pequeñas.

## 10. Limitaciones
- La sección 6 de `DATA_SNAPSHOT.txt` (`ESPECIFICACIONES REALES MT5`) no contiene valores de spread promedio, swap ni `stops_level` para `BTCUSDTm`; antes de cualquier prueba futura en sandbox debe capturarse el costo efectivo de spread/slippage directo desde MT5.
- Los datos de `26 Nov – 03 Dic` (`n=152`, `-$10.58`) no desglosan en `BIG_MOVES_SNAPSHOT.txt` el `AvgW`/`AvgL` ni la separación LONG/SHORT de esa semana específica.
