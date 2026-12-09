# 94 — Simulación de Cuentas Virtuales de Capital Pequeño (`$50`, `$100`, `$200`, `$300`) — BOTXRP V2.1

**Fecha:** 2026-12-04 (`America/Lima`)  
**Entorno de simulación:** `xrp-trading-bot-exp` ([`sim_94_98_v21.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/scripts/sim_94_98_v21.py), seed `42`, `3,000` trayectorias Block Bootstrap `b = 4`, snapshot [`SIM_94_98_V21_SNAPSHOT.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/research/botxrp_master_audit/SIM_94_98_V21_SNAPSHOT.json)).  
**Fuentes verificadas (solo lectura):** [`mt5_snapshot.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/snapshots/20261204_0105/mt5_snapshot.json), [`pg_snapshot.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/snapshots/20261204_0105/pg_snapshot.json), [`config/settings.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/config/settings.json), [`backend/risk/adaptive_capital.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/risk/adaptive_capital.py) y [`backend/risk/risk.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/risk/risk.py).

> **Regla operativa estricta:** Se mantiene intacto el techo `max_trade_volume_lots = 0.04` en Standard (`*m`). El sistema **se abstiene** cuando `volume_min` supera `0.04` o fuerza un riesgo individual `> 2.0%`, manteniendo los **6 mercados bajo observación**.

---

## 1. Parámetros de Riesgo y Agregado Explícito (`V2.1`)

| Regla de Riesgo | Valor Configurado | Fuente / Implementación |
| :--- | :---: | :--- |
| **Riesgo base por operación (`base_risk_pct`)** | **`1.0%`** | `AdaptiveCapitalConfig.base_risk_pct = 0.01` |
| **Techo individual por operación (`max_risk_pct` / `hard_vmin_risk_cap_pct`)** | **`2.0%`** | `AdaptiveCapitalConfig.max_risk_pct = 0.02` (bloquea si `volume_min` fuerza `> 2.0%`) |
| **Límite de pérdida diaria (`daily_loss_limit_pct`)** | **`3.5%`** | `AdaptiveCapitalConfig.daily_loss_limit_pct = 0.035` |
| **Límite de pérdida semanal (`weekly_loss_limit_pct`)** | **`7.0%`** | `AdaptiveCapitalConfig.weekly_loss_limit_pct = 0.07` |
| **Agregado explícito simultáneo (portafolio y correlación)** | **`<= 3.5%` riesgo abierto + `bucket_cap = 1`** | `risk.py` (`SYMBOL_EXPOSURE_BUCKETS`: `EUR_EXPOSURE = (EURUSDm, EURJPYm)`, `USD_EXPOSURE`, `US_EQUITY`) + `margin_safety_fraction = 0.40` |
| **Techo duro de lotaje Standard (`max_trade_volume_lots`)** | **`0.04` lotes** | `config/settings.json` / `execution.py:L284-290` (**NO elevado**) |

---

## 2. Especificaciones Reales: Exness `Standard` (`*m`) vs. `Standard Cent` (`*c`)

| Mercado | `contract_size` (`*m` / `*c`) | `volume_min` / `step` | `bid` / `ask` (`spread`) | SL (`settings.json`) | Riesgo SL @ `0.01` (`*m` / `*c`) | Riesgo SL @ `volume_min` (`*m`) | Margen `1:2000` @ `0.01` (`*m` / `*c`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`USTECm`** | `1.0` / *(N/V)* | **`0.05`** / `0.01` | `27006.85 / 27007.75` (`90 pts`) | `0.40%` | `$1.08` *(inop.)* / *(N/V)* | **`$5.40`** (`0.05`) | `$0.135` (`$0.675` @ `0.05`) |
| **`US30m`** | `1.0` / *(N/V)* | **`0.05`** / `0.01` | `50949.3 / 50950.6` (`13 pts`) | `0.40%` | `$2.04` *(inop.)* / *(N/V)* | **`$10.19`** (`0.05`) | `$0.255` (`$1.274` @ `0.05`) |
| **`US500m`** | `1.0` / *(N/V)* | **`0.14`** / `0.01` | `7327.65 / 7328.05` (`40 pts`) | `0.40%` | `$0.29` *(inop.)* / *(N/V)* | **`$4.10`** (`0.14`) | `$0.037` (`$0.513` @ `0.14`) |
| **`XAUUSDm/c`** | `100.0` / `1.0` oz | `0.01` / `0.01` | `3647.883 / 3648.083` (`200 pts`) | `0.20%` | `$7.30` / **`$0.073`** | `$7.30` (`0.01`) | `$1.824` / `$0.0182` |
| **`EURUSDm/c`** | `100,000` / `1,000` | `0.01` / `0.01` | `1.08119 / 1.08125` (`6 pts`) | `0.16%` | `$1.73` / **`$0.0173`** | `$1.73` (`0.01`) | `$0.541` / `$0.0054` |
| **`EURJPYm/c`** | `100,000` / `1,000` | `0.01` / `0.01` | `173.789 / 173.805` (`16 pts`) | `0.18%` | `$1.95` / **`$0.0195`** | `$1.95` (`0.01`) | `$0.541` / `$0.0054` |

*(Nota de divisa: `Standard` opera en `USD`; `Standard Cent` opera en `USC`, donde `$50 = 5,000 USC`, `$100 = 10,000 USC`, `$200 = 20,000 USC` y `$300 = 30,000 USC`. En Cent, `0.01` cent lot = `0.0001` standard lot. Los índices en `*c` se mantienen en **abstención bajo observación** hasta verificar disponibilidad y `volume_min` en Market Watch de una cuenta Cent real).*

---

## 3. Matriz de Elegibilidad, Lotaje, Abstención y Agregado (`$50` – `$300`)

| Capital | Cuenta | Mercados Operables (`6` en obs.) | Mercados en Abstención (Motivo Exacto) | Lotaje `1%` (`EURUSD` / `EURJPY` / `XAUUSD`) | Riesgo Individual Efectivo | Agregado Explícito (Máx. Posiciones Simultáneas sin BE) |
| :---: | :---: | :---: | :--- | :---: | :---: | :--- |
| **`$50`** | `Standard` | **`0 / 6`** | **6/6 abstención:** Índices (`vmin > 0.04`), `XAUUSDm` (`14.60% > 2%`), `EURUSDm` (`3.46% > 2%`), `EURJPYm` (`3.90% > 2%`) | `—` *(Bloqueo 100%)* | `N/A` | **`0`** posiciones (abstención total) |
| **`$50`** | `Cent` (`5,000 USC`) | **`3 / 6`** (`EURUSDc`, `EURJPYc`, `XAUUSDc`) | `3/6` índices (`USTEC/US30/US500` no verificados en `*c`) | `0.28c` / `0.25c` / `0.06c` | **`0.88% – 0.97%`** (`$0.44–$0.49`) | **`3`** máx. a `1%` (`<=3.5%`), pero `EUR_EXPOSURE` limita a `1` par EUR sin BE (`<= 2` totales: FX + Oro = `1.85%`) |
| **`$100`** | `Standard` | **`2 / 6`** (`EURUSDm`, `EURJPYm`) | `3/6` índices (`vmin > 0.04`) + `XAUUSDm` (`7.30% > 2%`) | `0.01` / `0.01` / `—` | **`1.73% – 1.95%`** (`$1.73–$1.95`) | **`1` máx.** (`1.73% + 1.95% = 3.68% > 3.5%` límite diario + `EUR_EXPOSURE` bucket cap `1`) |
| **`$100`** | `Cent` (`10,000 USC`) | **`3 / 6`** (`EURUSDc`, `EURJPYc`, `XAUUSDc`) | `3/6` índices en observación | `0.57c` / `0.51c` / `0.13c` | **`0.95% – 0.99%`** (`$0.95–$0.99`) | **`2` máx.** (`1` FX + `1` Oro = `1.94% <= 3.5%`; `EUR_EXPOSURE` bloquea 2º EUR sin BE) |
| **`$200`** | `Standard` | **`2 / 6`** (`EURUSDm`, `EURJPYm`) | `3/6` índices (`vmin > 0.04`) + `XAUUSDm` (`3.65% > 2%`) | `0.01` / `0.01` / `—` | **`0.86% – 0.97%`** (`$1.73–$1.95`) | **`1` máx. en `EUR_EXPOSURE`** (`1.84%` si fueran ambos, pero bloqueado por correlación `EUR_EXPOSURE = 1`) |
| **`$200`** | `Cent` (`20,000 USC`) | **`3 / 6`** (`EURUSDc`, `EURJPYc`, `XAUUSDc`) | `3/6` índices en observación | `1.15c` / `1.02c` / `0.27c` | **`0.99%`** (`$1.97–$1.99`) | **`2` máx.** (`1` FX + `1` Oro = `1.98% <= 3.5%`) |
| **`$300`** | `Standard` | **`2 / 6`** (`EURUSDm`, `EURJPYm`) | `3/6` índices (`vmin > 0.04`) + `XAUUSDm` (`2.43% > 2%`) | `0.01` / `0.01` / `—` | **`0.58% – 0.65%`** (`$1.73–$1.95`) | **`1` máx. en `EUR_EXPOSURE`** (o `2` si se protege 1ª en BE; riesgo agregado `1.23% <= 3.5%`) |
| **`$300`** | `Cent` (`30,000 USC`) | **`3 / 6`** (`EURUSDc`, `EURJPYc`, `XAUUSDc`) | `3/6` índices en observación | `1.73c` / `1.53c` / `0.41c` | **`0.99% – 1.00%`** (`$2.98–$2.99`) | **`2` máx.** (`1` FX + `1` Oro = `1.99% <= 3.5%`) |

---

## 4. Resultados de Simulación Virtual (4 Semanas, `4` Trades/Día, `p_zero = 20%`, Stop Diario `3.5%`)

Base empírica: `59` cierres reales de `pg_snapshot.json` (`WR = 76.27%`, `Mean R = +0.0554R`, `Stdev R = 0.5846R`, `PF = 1.285`), `3,000` trayectorias Block Bootstrap (`b = 4`):

| Capital | Cuenta | Abstención Total | Capital Mediano (4s) | Beneficio Neto Mediano (`P10 — P90`) | DD Mediano / `P95` | Tasa Stop Diario `3.5%` | Ruina (`<= 50%`) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`$50`** | `Standard` | **`100.0%`** | `$50.00` | `$0.00` (`$0.00 — $0.00`) | `0.0% / 0.0%` | `0.00%` | `0.00%` |
| **`$50`** | `Standard Cent` | `0.0%` | **`$52.18`** | **`+$2.18`** (`-$1.62 — +$6.30`) | `4.34% / 9.28%` | `0.55%` | **`0.00%`** |
| **`$100`** | `Standard` | `0.0%` | **`$107.72`** | **`+$7.72`** (`-$8.48 — +$21.37`) | **`7.43% / 12.88%`** | **`6.17%`** *(disparo frecuente)* | `0.00%` |
| **`$100`** | `Standard Cent` | `0.0%` | **`$104.52`** | **`+$4.52`** (`-$2.99 — +$12.41`) | `4.34% / 8.92%` | `0.56%` | **`0.00%`** |
| **`$200`** | `Standard` | `0.0%` | `$208.10` | `+$8.10` (`-$5.09 — +$21.91`) | `3.93% / 8.32%` | `0.27%` | `0.00%` |
| **`$200`** | `Standard Cent` | `0.0%` | **`$208.55`** | **`+$8.55`** (`-$5.58 — +$24.26`) | `4.40% / 9.13%` | `0.56%` | **`0.00%`** |
| **`$300`** | `Standard` | `0.0%` | `$308.17` | `+$8.17` (`-$5.63 — +$21.81`) | `2.63% / 5.81%` | `0.00%` | `0.00%` |
| **`$300`** | `Standard Cent` | `0.0%` | **`$312.80`** | **`+$12.80`** (`-$9.64 — +$37.92`) | `4.41% / 9.27%` | `0.58%` | **`0.00%`** |

---

## 5. Conclusiones Operativas (`94`)

1. **Inviabilidad de `$50` en `Standard` (`*m`):** Con `max_trade_volume_lots = 0.04` y techo de riesgo `2.0%`, los 6 mercados quedan bloqueados (`100%` abstención). **Para `$50` y `$100`, `Standard Cent` (`*c`) es obligatorio** si se busca respetar `1%` base y habilitar `XAUUSDc` + `FX`.
2. **Efecto de discretización en `$100` `Standard`:** Aunque `EURUSDm`/`EURJPYm` a `0.01` cumplen `<= 2.0%` (`1.73%–1.95%`), el riesgo efectivo duplica el `1%` objetivo, elevando el `P95 Max DD` a **`12.88%`** y multiplicando por **11×** los cortes por límite diario `3.5%` (`6.17%` de los días vs `0.56%` en Cent).
3. **Estancamiento en `$200`–`$300` `Standard` vs. compounding en `Cent`:** En `Standard`, `0.01` lote FX (`~$1.84`) no puede escalar a `0.02` hasta `~$368` sin superar el `1%` objetivo (dejando a `$300` en `0.61%` de riesgo real y beneficio estancado en `+$8.17` vs `+$12.80` en Cent).
4. **Los 6 mercados siguen bajo observación:** `USTECm`, `US30m`, `US500m` y `XAUUSDm` permanecen en abstención automática en Standard (`$50–$300`) sin elevar `0.04`, listos para reactivarse únicamente si el capital o el tipo de cuenta (`*c` verificado) hace compatible `volume_min <= 2%`.
