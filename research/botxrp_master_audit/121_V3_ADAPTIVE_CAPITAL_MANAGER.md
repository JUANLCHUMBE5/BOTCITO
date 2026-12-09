# 121 — V3 Adaptive Capital Manager (`backend/risk/adaptive_capital.py`)

**Fecha:** 2026-12-04  
**Rama / Repositorio objetivo:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Reutilización de auditorías previas (`00–105`):** [`13_SMALL_CAPITAL_50_100_200.md`](13_SMALL_CAPITAL_50_100_200.md), [`60_ADAPTIVE_CAPITAL_MANAGEMENT.md`](60_ADAPTIVE_CAPITAL_MANAGEMENT.md), [`61_SMALL_ACCOUNT_PROTECTION.md`](61_SMALL_ACCOUNT_PROTECTION.md), [`94_SMALL_CAPITAL_VIRTUAL_ACCOUNTS.md`](94_SMALL_CAPITAL_VIRTUAL_ACCOUNTS.md).

---

## 1. Parámetros y Estados Verificados en `backend/risk/adaptive_capital.py`

La implementación en `xrp-trading-bot-exp` define `AdaptiveCapitalConfig` (sin martingala) con:
- **Tiers de cuenta (`AccountTier`):** `MICRO_CENT`, `SMALL_FOREX`, `GROWTH`, `SCALE`, `PRO`.
- **Modos de recuperación (`RecoveryMode`):** `NORMAL`, `CAUTION` (`5%` DD), `RECOVERY` (`10%` DD), `PRESERVATION` (`15%` DD), `HALT` (`20%` DD).
- **Límites de riesgo por trade y período:**
  - `base_risk_pct = 0.01` (`1.0%`), `min_risk_pct = 0.0025` (`0.25%`), `max_risk_pct = 0.02` (`2.0%`).
  - `hard_vmin_risk_cap_pct = 0.02` (bloquea si `volume_min` fuerza `> 2%` de riesgo).
  - `daily_loss_limit_pct = 0.035` (`3.5%`), `weekly_loss_limit_pct = 0.07` (`7.0%`).
- **Protección de ganancia diaria:** `profit_lock_arm_pct = 0.03`, `profit_lock_retain_ratio = 0.60`, `daily_profit_cap_pct = 0.08`, y `margin_safety_fraction = 0.40`.

---

## 2. Coherencia con Hallazgos `00–105`

- Alinea el riesgo de cuentas pequeñas (`$50–$200`) con [`61_SMALL_ACCOUNT_PROTECTION.md`](61_SMALL_ACCOUNT_PROTECTION.md) y [`94_SMALL_CAPITAL_VIRTUAL_ACCOUNTS.md`](94_SMALL_CAPITAL_VIRTUAL_ACCOUNTS.md), bloqueando instrumentos cuyo `volume_min = 0.01` exceda el `2%` de riesgo del equity.
- Provee cobertura unitaria dedicada en `tests/test_adaptive_capital.py`.
- En la jerarquía V3 (`RAGKnowledgeIntelligence`), las reglas de `Hard Risk / Capital Guard` prevalecen sobre cualquier hipótesis teórica o señal de entrada.
