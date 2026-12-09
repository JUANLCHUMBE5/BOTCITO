# 93 — Portfolio Intelligence V2.1 (`PortfolioProfitSupervisor P7` & `GlobalProfitTrailingEngine`)

- **Repositorio bajo prueba:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp` (sin modificaciones en `xrp-trading-bot` ni `task-3754`)
- **Módulo evaluado:** [`backend/risk/portfolio_profit.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/risk/portfolio_profit.py)
- **Suite de pruebas unitarias/estrés:** [`tests/test_portfolio_profit.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/tests/test_portfolio_profit.py) (`13 passed`)
- **Datos recientes inspeccionados (read-only):**
  - [`pg_snapshot.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/snapshots/20261204_0105/pg_snapshot.json): `100` trades (`2026-12-02`: 24 cierres, `-$88.57`; `2026-12-03`: 24 cierres, `+$56.76`; `2026-12-04`: 11 cierres, `+$113.52`).
  - [`mt5_snapshot.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/snapshots/20261204_0105/mt5_snapshot.json): `35` deals (`+$171.16` neto), balance `$301.08`, equity `$299.84`.

---

## 1. Comparación Cuantitativa `P0` vs `P7`: Beneficio Retenido, Pérdidas Evitadas y Ganancias Sacrificadas

Se evaluó `PortfolioProfitSupervisor P7` (`PortfolioTrailingConfig` por defecto: `activation_usd=$35.0`, tiers adaptativos `$35→25%`, `$60→20%`, `$90→15%`, `$120→12%`, `confirmation_ticks=2`, `partial_trigger_usd=$75.0`, `max_cluster_positions=2`) frente al baseline `P0` (sin supervisor global de portafolio) sobre 3 sesiones reales reconstruidas y 3 escenarios de estrés extremo:

| Escenario | `P0` Neto (USD) | `P7` Neto (USD) | `Δ (P7 - P0)` | Beneficio Retenido | Pérdidas Evitadas | Ganancias Sacrificadas | Pico / Piso P7 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1. Sesión real `2026-12-04` (parciales `+$33.21` + pullback)** | `$129.10` | `$129.10` | `$0.00` | `$0.00` | `$0.00` | `$0.00` | `$129.22 / $116.81` |
| **2. Sesión real `2026-12-03` (parciales `+$18.47` → reversión)** | `-$5.96` | `+$28.00` | **`+$33.96`** | `+$28.00` | `+$5.96` | `$0.00` | `$48.47 / $36.35` |
| **3. Sesión real `2026-12-02` (bajo `activation_usd`)** | `-$88.57` | `-$88.57` | `$0.00` | `$0.00` | `$0.00` | `$0.00` | `$12.00 / $0.00` |
| **4. Estrés: Reversión simultánea multi-activo** | `-$20.00` | `+$115.00` | **`+$135.00`** | `+$115.00` | `+$20.00` | `$0.00` | `$140.00 / $123.20` |
| **5. Estrés: Recuperación en V (`$120 → $102 → $165`)** | `+$165.00` | `+$102.00` | `-$63.00` | `$0.00` | `$0.00` | **`-$63.00`** | `$120.00 / $105.60` |
| **6. Estrés: Gap negativo instantáneo (`$150 → -$40 → -$45`)** | `-$45.00` | `-$45.00` | `$0.00` | `$0.00` | `$0.00` | `$0.00` | `$150.00 / $132.00` |
| **TOTAL ACUMULADO (6 escenarios)** | **`$134.57`** | **`$240.53`** | **`+$105.96`** | **`+$143.00`** | **`+$25.96`** | **`-$63.00`** | — |

**Identidad contable verificada:**  
$$\Delta(P7 - P0) = \text{Beneficio Retenido } (\$143.00) + \text{Pérdidas Evitadas } (\$25.96) - \text{Ganancias Sacrificadas } (\$63.00) = +\$105.96 \ (+78.7\%)$$

### Hallazgos clave de la medición
1. **Invarianza ante parciales y flujos:** En la sesión `2026-12-04`, la conversión de `+$33.21` flotantes a realizados mantiene `net_session_profit_usd = realized + unrealized` invariante (`$129.22`), sin generar falsos drawdowns y tolerando el pullback a `$119.71` (`> floor $116.81`).
2. **Trade-off anti-flicker (`confirmation_ticks=2`) en gaps extremos:** En el escenario 6 (`+$150 → -$40 → -$45`), el requerimiento de 2 ticks consecutivos bajo el piso retrasa el `CONDITIONAL_CLOSE_ALL` un tick adicional cuando el gap ocurre de golpe. En trayectorias tick-a-tick (`2026-12-03` y reversión simultánea), `confirmation_ticks=2` evita salidas prematuras y retiene `+$143.00` con `+$25.96` en pérdidas evitadas.
3. **No-interferencia bajo `activation_usd`:** En días negativos que no superan `$35.00` (`2026-12-02`), `P7` permanece en `HOLD` y delega el control al SL individual.

---

## 2. Validación Técnica: Parciales, Correlación, Reinicios, Fallos, Idempotencia y Seguridad Shadow

| Dimensión | Estado | Evidencia verificada en `portfolio_profit.py` y `test_portfolio_profit.py` |
| :--- | :---: | :--- |
| **Parciales y flujos** | **PASS** | `net_session_profit_usd = realized_session_pnl_usd + unrealized_floating_pnl_usd`; `partial_milestone_triggered_usd` exige escalón de `+$25.0` y `last_partial_realized_delta_usd == 0.0` antes de re-emitir `TAKE_PARTIAL`. |
| **Correlación multi-activo** | **PASS** | `analyze_clusters()` agrupa por `get_exposure_keys(symbol, side)` (`US_EQUITY`, `USD_EXPOSURE` con inversión `USDJPYm LONG`). Si `dominant_count > max_cluster_positions (2)`, ajusta `effective_trailing_pct` por `0.80` y emite `REDUCE_CORRELATION` (`close_ratio=0.5`) sobre las de menor PnL. |
| **Persistencia y reinicios** | **PASS** | `save_state()` escribe vía archivo temporal `.tmp` + `Path.replace()` (atómico, sin residuos `.tmp`). `load_state()` valida `session_id` para aislar sesiones tras reinicio. |
| **Fallos de ejecución** | **PASS** | Si falla la ejecución de `TAKE_PARTIAL` (`realized` no sube), `partial_milestone_triggered_usd` ya persistido evita spam de órdenes en ticks siguientes mientras el trailing global sigue protegiendo el piso. |
| **Idempotencia y reconciliación** | **PASS** | Llamadas repetidas sin cambios retornan `[HOLD]` sin mutar `flow_adjusted_peak_usd` ni `trailing_floor_usd`. Cuando `close_triggered=True` (`CONDITIONAL_CLOSE_ALL`), `REDUCE_CORRELATION`, `TIGHTEN_PROTECTION` y `TAKE_PARTIAL` quedan suprimidos (`not close_triggered`) para evitar órdenes contradictorias. |
| **Seguridad Shadow (cero cierres reales/Demo)** | **PASS** | `PortfolioProfitSupervisor` y `GlobalProfitTrailingEngine` son **100% declarativos**: solo retornan `PortfolioEvaluation` / `PortfolioAction` y persisten estado JSON local. No importan ni invocan ningún cliente MT5 ni ejecutan cierres en Demo/Real. |
