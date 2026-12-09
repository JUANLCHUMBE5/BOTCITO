# 231 — BOTXRP Adaptive Lot Sizing Intelligence

- **Escenarios evaluados:** `$50, $60, $90, $100, $150, $200, $300, $500, $1,000` (Standard vs Standard Cent, multiplicadores `×1`–`×4`).
- **Regla verificada:** `SymbolAdaptiveSizingEngine` valida `min_lot_loss <= adjusted_budget` (post-fix A/B). En cuentas `$50`–`$100` Standard, índices como `US500m` (`volume_min=0.14`) superan el presupuesto ajustado y deben rechazarse; los multiplicadores `×2`–`×4` solo son viables cuando `adjusted_budget` y margen libre lo permiten sin martingala.
