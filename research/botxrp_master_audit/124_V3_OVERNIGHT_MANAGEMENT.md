# 124 — V3 Overnight Management (`BOTXRP v3.0`)

**Módulo:** `backend/v3/intelligence.py` (`AdaptivePositionManager.evaluate_overnight_continuity`, `OvernightDecision`)  
**Reutiliza:** `is_position_protected` (`backend/risk/risk.py`) y `htf_bias` (`MultiTimeframeAnalyzer`).

---

## 1. Reglas de Continuidad Overnight / Rollover

Al aproximarse la ventana de rollover UTC (por defecto `21:00–22:59 UTC`), `evaluate_overnight_continuity` evalúa cada posición abierta y retorna una de tres acciones determinísticas:

1. **`CLOSE_BEFORE_ROLLOVER`:**
   - Posiciones del motor `SCALPING` (no diseñadas para mantener overnight).
   - Posiciones no protegidas (`be_armed=False` y SL detrás de entrada) con `gap_risk_high=True`.
   - Posiciones con costo de swap alto (`swap_cost_r > 0.25`) y desalineadas con `htf_bias`.
   - Posiciones no protegidas por defecto en rollover sin alineación HTF.
2. **`TIGHTEN_TO_BE`:**
   - Posiciones en rollover que aún no están protegidas pero sí están alineadas con `htf_bias`.
3. **`HOLD_OVERNIGHT`:**
   - Posiciones protegidas (`be_armed=True` o SL en/mejor que entrada) y alineadas con `htf_bias`.
