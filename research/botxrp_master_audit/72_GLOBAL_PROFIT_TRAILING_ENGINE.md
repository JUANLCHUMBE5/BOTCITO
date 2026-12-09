# 72 — Global Profit Trailing Engine

## 1. Arquitectura Implementada (`xrp-trading-bot-exp`)

Se diseñó, implementó y validó de forma aislada en:
- [portfolio_profit.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/risk/portfolio_profit.py)
- [test_portfolio_profit.py](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/tests/test_portfolio_profit.py)

### Componentes Principales
1. **`GlobalProfitTrailingEngine`**:
   - Calcula `net_session_profit_usd = realized_session_pnl_usd + unrealized_floating_pnl_usd`.
   - Mantiene `flow_adjusted_peak_usd` (máximo histórico neto de sesión) y `trailing_floor_usd` monótono no decreciente una vez superado `activation_usd`.
   - **Inmunidad a parciales:** al convertir flotante en realizado, `net_session_profit_usd` permanece constante, evitando falsos drawdowns.
   - **Persistencia atómica en disco (`load_state` / `save_state`):** guarda el estado en JSON con escritura temporal + `replace()`, evitando que reinicios del bot (como el ocurrido a las `06:00:34 UTC` en `bot_log_window.txt`) borren el máximo histórico de la sesión.
   - **Confirmación anti-ruido (`confirmation_ticks`):** exige `N` ticks consecutivos por debajo de `trailing_floor_usd` antes de emitir `CONDITIONAL_CLOSE_ALL`.

2. **`PortfolioProfitSupervisor`**:
   - Evalúa el portafolio completo (`PortfolioPositionSnapshot`) y emite acciones priorizadas (`PortfolioActionType`):
     - `HOLD`: portafolio dentro de banda normal.
     - `TIGHTEN_PROTECTION`: arma Break-Even / protege ganadoras sin BE cuando el flotante desprotegido supera `0.5 * activation_usd` o el retroceso supera `tighten_drawdown_pct`.
     - `TAKE_PARTIAL`: coordina parciales en las mayores ganadoras al cruzar `partial_trigger_usd` (cuando no hubo parcial en el mismo tick).
     - `REDUCE_CORRELATION`: recorta exceso de posiciones en un mismo bucket correlacionado (`SYMBOL_EXPOSURE_BUCKETS` de `backend/risk/risk.py`).
     - `BLOCK_NEW_ENTRIES`: bloquea nuevas entradas cuando el retroceso desde pico alcanza `block_entries_on_drawdown_pct` o el bucket está saturado.
     - `CONDITIONAL_CLOSE_ALL`: cierre global condicionado al perforar `trailing_floor_usd`.

---

## 2. Barrido Experimental de Trailing Global (`5%` a `40%`)

### A. Sobre la Trayectoria Observada en Vivo (`$75.01 -> $96.01 -> $86.50 -> $95.89` + `$33.21` parciales)
Pico neto ajustado por flujos: **`$129.22 USD`**.

| Trailing % | Piso Neto (`$`) | ¿Dispara en `$86.50` (`$119.71` neto, `-7.36%`)? | Neto Capturado (`$`) | ¿Dispararía en Flotante Bruto (`$96.01 -> $86.50`, `-9.91%`)? |
| :---: | :---: | :---: | :---: | :---: |
| **5%** | `$122.76` | **SÍ (prematuro)** | `$119.71` | SÍ |
| **10%** | `$116.30` | NO | `$129.10` | NO (por `0.09%` de margen; muy justo) |
| **15%** | `$109.84` | NO | `$129.10` | NO |
| **20%** | `$103.38` | NO | `$129.10` | NO |
| **25%** | `$96.91` | NO | `$129.10` | NO |
| **30%** | `$90.45` | NO | `$129.10` | NO |
| **40%** | `$77.53` | NO | `$129.10` | NO |

### B. Simulación Multi-Posición (`500` sesiones correlacionadas)

| Trailing % (Neto Ajustado) | Neto Medio (`$`) | Retención (`%`) | Giveback Medio (`$`) | Giveback Catastrófico (`>40%`) | Ratio Profit / Giveback | Sharpe Sesión |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **5%** | `$85.78` | `86.2%` | `$13.77` | `0.0%` | `6.23` | `3.52` |
| **10%** | **`$88.53`** | **`88.9%`** | **`$11.02`** | `0.0%` | **`8.03`** | **`3.75`** |
| **15%** | `$85.24` | `85.6%` | `$14.31` | `0.0%` | `5.96` | `3.73` |
| **20%** | `$83.11` | `83.5%` | `$16.44` | `0.0%` | `5.05` | `3.63` |
| **25%** | `$81.04` | `81.4%` | `$18.52` | `0.0%` | `4.38` | `3.51` |
| **30%** | `$78.87` | `79.2%` | `$20.68` | `0.2%` | `3.81` | `3.32` |
| **40%** | `$74.67` | `75.0%` | `$24.89` | `42.0%` | `3.00` | `2.92` |

**Conclusión:** El rango óptimo es **`10%–15%`** sobre el máximo neto ajustado (con `2` ticks de confirmación): `5%` corta retrocesos normales como el observado de `$96.01 -> $86.50`, mientras que `>= 30%–40%` reintroduce devoluciones severas.
