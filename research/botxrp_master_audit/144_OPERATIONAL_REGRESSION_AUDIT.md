# 144 — Auditoría de Regresión Operativa (Pre-P0 -> P0 -> V2 -> V2.1 -> V3.0)

**Fecha:** 2026-12-04  
**Instancia Demo activa:** `task-4345` (`xrp-trading-bot`, sin modificar ni reiniciar durante esta auditoría)

---

## 1. Evolución de Versiones y Qué Ejecuta Órdenes Hoy

| Versión | Qué cambió | Qué ejecuta órdenes Demo hoy | Componentes en Shadow / Log-Only |
| :--- | :--- | :--- | :--- |
| **Pre-P0** (`<= 2026-12-04 01:00`) | `demo_risk_sized_lots: true`, `max_trade_volume_lots: None`, `min_trade_volume_lots: 0.02` | Histórica (permitía `0.10–0.22` USTEC, `0.11–0.12` US30, `0.75–0.85` US500) | Ninguno V3 |
| **P0** (`2026-12-04 01:01`) | Introdujo `max_trade_volume_lots: 0.04` y `min_trade_volume_lots: 0.01` en los 6 símbolos + `execution.py:244-290` | **Regresión operativa introducida:** bloqueó `USTECm`, `US30m` y `US500m` al instante | — |
| **V2 / V2.1** (`2026-12-04 14:00`) | `ProspectiveShadowRunner`, `PortfolioProfitLogOnlyObserver`, `/api/monitoring` read-only | Champion ZBR (`0.04` tope) | `P7 log-only`, `ProspectiveShadowRunner` |
| **V3.0 Unified** (`task-4345`, `17:38`) | `backend/v3/` (`V3LiveBridge` asíncrono, `UnifiedShadowLab`, `generate_independent_v3_signals`) | **Champion ZBR** sigue siendo el único ejecutor | `adaptive_router`, 5 estrategias, `ACM`, `P7 log-only`, `RAG/ML` (`LOG_ONLY`), `continuous_learning=OFFLINE` |

---

## 2. Diff Exacto de `config/settings.json` (`backups/pre_p0_20261204/settings.json` -> Activo)

Solo **12 claves** cambiaron en `config/settings.json`:
- `strategy.symbol_overrides.{EURJPYm,EURUSDm,US30m,US500m,USTECm,XAUUSDm}.max_trade_volume_lots`: `None -> 0.04`
- `strategy.symbol_overrides.{EURJPYm,EURUSDm,US30m,US500m,USTECm,XAUUSDm}.min_trade_volume_lots`: `0.02 -> 0.01`

---

## 3. Punto Exacto del Bloqueo en Código (`backend/execution/execution.py:244-290`)

```python
minimum = max(float(spec.get("volume_min", 0.0)), configured_min_lot)
hard_max_lot = float(
    self.app_config.strategy.value_for_symbol(self.symbol, "max_trade_volume_lots", 0.0)
)
...
if hard_max_lot > 0:
    quantity = min(quantity, self.client.normalize_amount(self.symbol, hard_max_lot))

if quantity < minimum:
    if hard_max_lot > 0 and minimum > hard_max_lot + 1e-9:
        self.last_execution_error = f"lote mínimo del broker {minimum:.4f} supera tope {hard_max_lot:.4f}"
        return None
```

Este `return None` **ni siquiera emite `logger.warning`**, por lo que `USTECm`, `US30m` y `US500m` quedaron completamente bloqueados de forma silenciosa desde las `01:01` del 4 de diciembre.
