# 123 — V3 Adaptive Position Management (`BOTXRP v3.0`)

**Módulo:** `backend/v3/intelligence.py` (`AdaptivePositionManager`, `ManagedPositionState`)  
**Reutiliza:** `ENGINE_EXIT_PROFILES` y `ExitProfile` de `backend/signals/adaptive_router.py`.

---

## 1. Gestión Dinámica de Salidas

`AdaptivePositionManager` unifica y permite comparar políticas de salida sobre velas cerradas:
- **SL Estructural (`compute_structural_sl`):** Anclado al swing estructural con buffer proporcional al ATR (`buffer_atr_mult`).
- **TP Adaptativo (`compute_adaptive_tp`):** Basado en `tp_rr` del motor, escalado por régimen de volatilidad (`EXPANSION` x1.15, `COMPRESSION` x0.85).
- **Breakeven basado en R:** Se arma automáticamente al alcanzar `profile.be_trigger_r`, moviendo el SL a `entry +/- be_buffer_r * risk`.
- **Parcial + Runner:** Cierra `partial_close_fraction` al alcanzar `profile.partial_r` y deja el remanente como *runner* activo.
- **Modos de Trailing comparables (`compare_exit_policies`):**
  - `ATR`: `close -/+ atr * trail_atr_mult`
  - `CHANDELIER`: `highest_high - atr * mult` (o `lowest_low + atr * mult`)
  - `STRUCTURAL_M15` / `STRUCTURAL_H1`: anclado al último mínimo/máximo estructural de M15 o H1.
