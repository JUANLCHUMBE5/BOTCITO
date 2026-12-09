# 153 — Auditoría de Cuentas Virtuales, Multi-Account MT5 y Propuesta de Solución

**Fecha:** 2026-12-04  
**Estado:** **Propuesta experimental lista en `xrp-trading-bot-exp` (NO desplegada en Demo activo; pendiente de autorización)**

---

## 1. Auditoría Honesta de las Cuentas Virtuales (`UnifiedShadowLab`)

- **Implementación actual (`backend/v3/unified_system.py:165-204, 244-460`):**
  - `VirtualAccountState` es un dataclass en memoria con `initial_balance_usd`, `equity_usd`, `peak_equity_usd`, `realized_r`, `realized_pnl_usd`, `trades_count`, `wins`, `losses`, `gross_profit_usd`, `gross_loss_usd`, `max_drawdown_usd`, `max_drawdown_pct`, `orders_sent=0`.
  - Ahora cubre las 9 cuentas: `$50, $60, $90, $100, $150, $200, $300, $500, $1,000`.
  - En `evaluate_bar`, `V21_Calibrated_NoRAG` y `V3_Unified_System` llaman a `AdaptiveCapitalManager.compute_position_size(...)` respetando `volume_min`, `volume_step`, `contract_size`, `tick_value`, `tick_size` de Exness y `orders_sent=0`.
- **Limitaciones reales (sin maquillar):**
  - **No** son carteras independientes con posiciones abiertas propias, margen reservado, historial individual de órdenes ni mark-to-market Bid/Ask/swap/slippage.
  - **No** persisten su estado completo entre reinicios (solo se guarda el snapshot en `data/v3_live_telemetry.json`).
  - En Demo vivo (`task-4345`), las cuentas virtuales muestran `trades_count=0`, `equity_usd == initial_balance_usd` hasta que se registren cierres simulados.

---

## 2. Arquitectura Multi-Account MT5 (Demo Actual + Piloto `$100` + Piloto `$50`)

- **Por qué NO usar `mt5.login()` dinámico en un solo proceso:** El paquete oficial `MetaTrader5` en Windows enlaza **una única sesión activa por terminal**. Cambiar de cuenta en el mismo proceso provoca riesgo crítico de órdenes cruzadas entre cuentas.
- **Arquitectura recomendada (Aislamiento por Proceso + Terminal + DB Schema/Account Key):**
  1. **Un terminal `terminal64.exe` portátil y un proceso Python aislado por cuenta** (3 procesos independientes: `demo_330`, `pilot_100`, `pilot_50`), cada uno con su `MT5_PATH` y credenciales en `.env` local (nunca en Git/Notion/Dashboard).
  2. **Motor de Inteligencia Compartido (Opcional read-only):** Un único servicio/publisher local de snapshots de mercado (`MarketSnapshot` + `frames`) puede alimentar a los 3 ejecutores por IPC/HTTP local read-only para no triplicar el cálculo de indicadores.
  3. **Comparativa de fidelidad `$100` Virtual vs `$100` Exness Demo:** Registrar en paralelo señal, lotaje calculado (`0.05`/`0.14`/`0.01`), entrada, salida, rechazos (`volume_min_exceeds_risk_budget`), margen, spread/slippage real y drawdown máximo.

---

## 3. Respuesta Final a la Auditoría y Propuesta Experimental

- **¿Por qué BOTXRP dejó de operar USTEC, US30 y US500 el 4 de diciembre?**
  - **Causa demostrada:** A la `01:01` del 4 de diciembre (P0) se añadió `max_trade_volume_lots: 0.04` en `config/settings.json` para los 6 símbolos. En Exness Standard, `USTECm` (`0.05`), `US30m` (`0.05`) y `US500m` (`0.14`) tienen `volume_min > 0.04`, por lo que `backend/execution/execution.py:288-290` rechazó silenciosamente el 100% de sus entradas, a pesar de que el viernes tuvieron rangos de `916 pts` (`3.32%`), `776.8 pts` (`1.52%`) y `135.53 pts` (`1.83%`).
- **Parche experimental listo en `xrp-trading-bot-exp` (sin desplegar):**
  1. Deduplicación persistente (`data/v3_dedup_state.json`) + `P7` monotónico multi-símbolo (elimina los `518` errores Shadow).
  2. `SymbolAdaptiveSizingEngine` (`backend/risk/symbol_adaptive_sizing.py`) + 9 cuentas virtuales (`$50..$1,000`).
- **Estado de Codex CLI (`task-4420`):** Alcanzó su límite de uso externo (`You've hit your usage limit... try again at 6:56 PM`) antes de emitir veredicto final sobre este último parche; queda pendiente re-ejecutar Codex CLI tras el reinicio de cuota antes de autorizar el despliegue en Demo.
