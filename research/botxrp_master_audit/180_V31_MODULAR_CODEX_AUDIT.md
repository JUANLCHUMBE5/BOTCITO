# 180 — V3.1: Auditoría Modular Codex CLI (Paquete A/B y Paquete C/D)

**Fecha:** 2026-12-05  
**Modelo:** `gpt-6.2-sol`, `model_reasoning_effort = high`, `--sandbox read-only`  

| Paquete | Sesión Codex | Duración | Tokens | Veredicto | Causas Exactas |
|---|---|---|---:|---|---|
| **Paquete A/B (`V3.1A + V3.1B`)** | `01a246a8-daa5-7032-a844-b28e6078fcfe` | 6m43s | `123,388` | **REJECTED** | `execution.py:284, 369` (solo índices superan `0.04`; `execution.py` no impone RR adaptativo y `symbol_adaptive_sizing.py:131` valida lote mínimo con presupuesto no ajustado). `V3.1B` e independencia (`enable_v31c_tx=False`) aprobados. |
| **Paquete C/D (`V3.1C` Ronda 12)** | `01a246a9-022b-7d72-b86b-44fefb657a60` | 5m40s | `107,031` | **REJECTED** | `live_bridge.py:795, 1106, 1439, 1529` y `virtual_accounts.py:389` (proyección global reconstruida pierde `cycles_by_symbol`/`p7_decisions_count`; JSON con `null` lanza `AttributeError`; contador global precomputado queda `2` vs `3` en SQLite). |

**Consumo total Ronda 12 (Paquete A/B + C/D):** **`230,419` tokens** (acumulado R9–R12: `534,588` tokens).
