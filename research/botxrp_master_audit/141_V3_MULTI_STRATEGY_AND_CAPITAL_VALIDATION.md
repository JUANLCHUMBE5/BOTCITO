# 141 — BOTXRP V3.0: Validación Multi-Estrategia y Cuentas Virtuales

**Fecha:** 2026-12-04  
**Rama / Entorno:** `xrp-trading-bot` (Demo activo `task-4345`) + suite verificada (`299 passed`)

---

## 1. Independencia de Estrategias (Sin Dependencia de ZBR)

`backend/v3/signal_generator.py` (`generate_independent_v3_signals`) evalúa OHLCV reales de mercado de forma independiente para:
- `trend_following` (EMA20 vs EMA50 + ADX H1) -> `181` señales detectadas en Demo vivo.
- `scalping` (pendiente EMA20 + spread observado `micro_spread_pct`) -> `180` señales detectadas en Demo vivo.
- `trend_reversal` (RSI extremo + mecha de rechazo) -> `1` señal detectada en Demo vivo.
- `smc_ict` (Fair Value Gap de 3 velas) -> `1` señal detectada en Demo vivo.
- `momentum_breakout` (ruptura Donchian 20 velas + expansión ATR) -> `0` en la ventana inicial de `90s`.

Ninguna de estas 5 estrategias requiere señales de `intraday_zbr`.

---

## 2. Cuentas Virtuales Configuradas (`$50, $100, $200, $300, $500, $1,000`)

`UnifiedShadowLab` evalúa en paralelo las 6 cuentas virtuales con `orders_sent = 0` y especificaciones reales (`SymbolSpec` obtenido de MT5 por símbolo):

| Cuenta Virtual | Balance Inicial | Equity Actual (tras 90s) | Órdenes Reales | Estado |
| :--- | :---: | :---: | :---: | :--- |
| `$50` | `$50.00` | `$50.00` | `0` | Activa en Shadow Lab |
| `$100` | `$100.00` | `$100.00` | `0` | Activa en Shadow Lab |
| `$200` | `$200.00` | `$200.00` | `0` | Activa en Shadow Lab |
| `$300` | `$300.00` | `$300.00` | `0` | Activa en Shadow Lab |
| `$500` | `$500.00` | `$500.00` | `0` | Activa en Shadow Lab |
| `$1,000` | `$1,000.00` | `$1,000.00` | `0` | Activa en Shadow Lab |

*(Nota: Las metas financieras históricas se mantienen exclusivamente como escenarios de evaluación y nunca como cuotas obligatorias.)*
