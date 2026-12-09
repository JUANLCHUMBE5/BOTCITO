# 182 — V3.1: Preparación de Despliegue Modular y Puerta de Cierre

**Fecha:** 2026-12-05  
**Estado de Despliegue:** **BLOCKED** (Ni `V3.1A/B` ni `V3.1C/D` cumplen aún `READY_FOR_DEMO` porque ambos paquetes obtuvieron `REJECTED` en Codex CLI).  

## 1. Verificación Operativa, Respaldo y Rollback
- **Bot operativo (`xrp-trading-bot`) y Dashboard `localhost:8082`:** Detenidos (no modificados ni reiniciados).
- **MT5 (`Exness-MT5Trial11`, `480694529`):** Conectado (`PID 24640`), `balance = 330.61`, `equity = 330.61`, **`0` abiertas**, `0` pendientes.
- **PostgreSQL (`127.0.0.1:5433`):** **`0` abiertas** (`828` cerradas).
- **Respaldo verificado (`backups/pre_v31_final_20261205/`):** `309` archivos + `manifest_sha256.json` (`RESTORE_CHECK_OK: True`, sin sobrescribir respaldos anteriores).

## 2. Plan Exacto para Desbloquear `V3.1A/B` (sin depender de `V3.1C/D`)
1. Ajustar `symbol_adaptive_sizing.py:131` para validar el lote mínimo contra el presupuesto **ajustado** por volatilidad/correlación.
2. Conectar `AdaptiveRiskRewardEngine` (RR `>= 1:2`) y la guarda en `execution.py:284, 369` (o aclarar/unificar límites de `XAUUSDm`/`EURUSDm`/`EURJPYm` si `0.04` es intencional por capital `$330.61`) y preservar timestamps en `live_bridge.py:910` + default modular `enable_v31c_tx=False` cuando corresponda.
3. Revalidar Paquete A/B con Codex y solicitar autorización explícita antes de copiar a `xrp-trading-bot` y reiniciar Demo.

## 3. Plan de Rollback
Ante cualquier anomalía tras un futuro despliegue autorizado: detener `main.py`, restaurar `backend/`, `config/`, `data/` y `main.py` desde `backups/pre_v31_final_20261205/` verificando `manifest_sha256.json`, y reiniciar con `real_trading=DISABLED`.
