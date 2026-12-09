# 175 — BOTXRP V3.1: Preparación Multi-Account MT5 y Piloto Demo $100

**Fecha:** 2026-12-05  

## 1. Arquitectura Multi-Account (`demo_current`, `pilot_100`, `pilot_50`)
- Validado el aislamiento por `account_id` en `MultiAccountMT5Coordinator` (`CrossAccountIsolationError` ante `profile_id` duplicado), `V3LiveBridge` (`ThreadPoolExecutor(max_workers=1)` por cuenta), `UnifiedV3System` (`P7Observer` por cuenta) y `VirtualAccountEngine` (`$50`–`$1,000` incl. `$330.61`).
- **Pendiente de cierre antes de conectar nuevas cuentas:** Resolver los 3 puntos de Ronda 10 (`snapshot()` leyendo estado comprometido, seeding de versiones de proyección al reiniciar, y lock por cuenta en `TransactionalStateStore`).

## 2. Preparación del Piloto Demo de $100 (Mínimo 20 Sesiones)
- Con capital de **$100** (riesgo `2%` = `$2.00`/operación, SL `10` pts): `USTECm` (`0.05`, ×1) y `US30m` (`0.05`, ×1) y `US500m` (`0.14`, ×1) son operables dentro del presupuesto; si el SL técnico exige más riesgo que el `2%`, el motor rechaza la entrada sin forzar lotaje.
- No se han conectado cuentas externas ni credenciales nuevas (`PENDING_AUTHORIZATION`).
