# 137 — BOTXRP V3.0: Plan de Despliegue Controlado en Demo (Paquete Único)

**Fecha:** 2026-12-04  
**Estado:** **PENDIENTE DE AUTORIZACIÓN EXPLÍCITA DEL USUARIO**  
**Entorno origen (aislado):** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp` (rama `v3.0-unified`)  
**Entorno destino (vivo V2.1 Demo):** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot` (`task-3997`, intacto durante todo el desarrollo V3.0)

---

## 1. Principio Rector de Despliegue

- **No activar Real:** `trading_mode="demo"` y `real_trading=DISABLED` permanecen bloqueados.
- **No modificar parámetros ni lotajes del Champion:** El bot Champion ZBR (`champion_zbr=ACTIVE`) conserva exactamente su comportamiento actual.
- **Paquete único de integración controlada:** No se despliegan versiones intermedias fragmentadas; todo V3.0 se controla desde `V3FeatureFlags`.

---

## 2. Matriz Inicial de Feature Flags Recomendada para Demo V3.0

| Componente (`V3FeatureFlags`) | Modo Inicial en Demo | Autoridad de Órdenes / Posiciones | Propósito en Fase Demo |
| :--- | :--- | :---: | :--- |
| `champion_zbr` | `ACTIVE` | Ejecuta Demo | Mantiene la operativa base sin cambios |
| `market_intelligence` | `SHADOW` | Ninguna | Observación continua MTF y liquidez |
| `adaptive_router` | `SHADOW` | Ninguna | Enrutamiento paralelo sin órdenes |
| `trend_following` | `SHADOW` | Ninguna | Evaluación paralela de tendencia |
| `mean_reversion_p_core3` | `SHADOW` | Ninguna | Evaluación paralela P_Core3 |
| `momentum_breakout` | `SHADOW` | Ninguna | Evaluación paralela de rupturas |
| `smc_ict` | `SHADOW` | Ninguna | Evaluación paralela SMC/ICT (solo observación) |
| `scalping_micro` | `SHADOW` | Ninguna | Evaluación paralela de microestructura |
| `adaptive_capital_manager` | `SHADOW` | Ninguna | Sizing simulado ($50 / $100 / $500) |
| `portfolio_profit_p7` | `LOG_ONLY` | Ninguna | Registro de decisiones hipotéticas P7 |
| `rag_experience` | `SHADOW` | Ninguna | Consulta histórica y telemetría `SIGNAL_EVALUATED` |
| `ml_entry_filter` | `SHADOW` | Ninguna | Probabilidad observacional sin veto |
| `unified_shadow_lab` | `SHADOW` | Ninguna | Comparativa 9 modelos post-freeze V3 (`2026-12-04T19:15:00Z`) |
| `real_trading` | `DISABLED` | Bloqueado | Prohibición estricta de operativa real |

---

## 3. Procedimiento de Sincronización Controlada (Solo tras Autorización)

1. **Pre-despliegue y respaldo:**
   - Verificar estado de MT5 (balance, equity, posiciones abiertas, tickets, SL/TP) y PostgreSQL.
   - Crear snapshot completo de `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot` y PostgreSQL antes de copiar `backend/v3/`.
   - Registrar hash de commit y `flags.config_hash`.
2. **Sincronización exclusiva de módulos V3.0:**
   - Copiar `backend/v3/` (`__init__.py`, `contracts.py`, `feature_flags.py`, `intelligence.py`, `rag_knowledge.py`, `unified_system.py`) y sus tests (`tests/test_v3_*.py`) al repositorio activo.
   - Ejecutar `pytest` completo en el repositorio activo antes de reiniciar el proceso Demo.
3. **Reinicio controlado de Demo:**
   - Detener únicamente la instancia Demo activa (`task-3997`) sin cerrar posiciones abiertas en MT5.
   - Levantar una única instancia Demo con `V3FeatureFlags` en modo seguro (`champion_zbr=ACTIVE`, resto `SHADOW`/`LOG_ONLY`, `real_trading=DISABLED`).
   - Reconciliar posiciones abiertas contra MT5 y PostgreSQL y verificar los 6 workers (`EURUSDm`, `EURJPYm`, `XAUUSDm`, `USTECm`, `US30m`, `US500m`).
4. **Criterios de Rollback Inmediato:**
   - Cualquier error en `champion_zbr`, discrepancia de posiciones/SL/TP, caída de workers, fallo de PostgreSQL o intento de ejecución no autorizado (`orders_sent_by_v3 > 0` o `positions_modified_by_v3 > 0`) dispara rollback inmediato al snapshot pre-V3.0 y restauración de V2.1.
