# 108 — Feature Flags y Configuración `BOTXRP V3.0`

**Fecha:** 2026-12-04  
**Implementación:** `xrp-trading-bot-exp/backend/v3/feature_flags.py`  
**Pruebas:** `xrp-trading-bot-exp/tests/test_v3_contracts_and_flags.py` (`5 passed`)

---

## 1. Modos de Componente (`ComponentMode`)

| Modo | Significado operativo | `is_active()` | `can_execute_orders()` | `can_modify_positions()` |
| :--- | :--- | :---: | :---: | :---: |
| `DISABLED` | Componente apagado | `False` | `False` | `False` |
| `PASSIVE` | Solo observa y registra `LearningEvent` (sin veto ni órdenes) | `False` | `False` | `False` |
| `LOG_ONLY` | Evalúa y registra decisiones propuestas (ej. `P7`), sin modificar MT5 | `False` | `False` | `False` |
| `SHADOW` | Corre en paralelo y emite `ShadowResult`, sin órdenes | `False` | `False` | `False` |
| `ACTIVE` | Habilitado en vivo (sujeto a capacidades del componente y Demo/Real) | `True` | Según capacidad + auth | Según capacidad + auth |
| `OFFLINE` | Ejecución exclusiva fuera del ciclo en vivo | `False` | `False` | `False` |
| `SIMULATION` | Simulación / proyección sin impacto operativo | `False` | `False` | `False` |

---

## 2. Configuración Inicial Propuesta (`DEFAULT_V3_COMPONENT_MODES`)

| Componente | Modo Inicial | Puede ejecutar órdenes | Puede modificar posiciones |
| :--- | :--- | :---: | :---: |
| `champion_zbr` | `ACTIVE` | Sí (Demo) | Sí (Demo) |
| `market_intelligence` | `ACTIVE` | No (solo lectura) | No |
| `monitoring_dashboard` | `ACTIVE` | No (solo lectura) | No |
| `adaptive_router` | `SHADOW` | No | No |
| `trend_following` | `SHADOW` | No | No |
| `momentum_breakout` | `SHADOW` | No | No |
| `trend_reversal` | `SHADOW` | No | No |
| `scalping` | `SHADOW` | No | No |
| `smc_ict` | `SHADOW` | No | No |
| `adaptive_capital_manager` | `SHADOW` | No | No |
| `portfolio_profit_p7` | `LOG_ONLY` | No | No (hasta pasar a `ACTIVE`) |
| `rag_experience` | `PASSIVE` | No | No |
| `knowledge_base` | `PASSIVE` | No | No |
| `ml_filter` | `PASSIVE` | No | No |
| `continuous_learning` | `OFFLINE` | No | No |
| `capital_scaling` | `SIMULATION` | No | No |
| `real_trading` | `DISABLED` | Bloqueado sin auth explícita | Bloqueado sin auth explícita |

---

## 3. Controles de Gobernanza, Auditoría y Fail-Safe

1. **`auto_promotion_enabled = False` fijo:** Cualquier intento de instanciar o cargar `auto_promotion_enabled=True` lanza `FeatureFlagError` (o activa el fallback seguro).
2. **Versionado y `config_hash` SHA-256:** `V3FeatureFlags.config_hash` calcula un digest SHA-256 determinista sobre `version`, `trading_mode`, `real_trading_authorized`, `auto_promotion_enabled` y el mapa ordenado de componentes.
3. **Auditoría de cambios (`audit_log`):** `set_mode()` exige `reason` no vacío, valida `allowed_modes` por componente y registra `FlagChangeEvent` con `timestamp_utc`, `actor`, `reason`, `config_hash_before` y `config_hash_after`. Si la validación falla, revierte el estado anterior automáticamente.
4. **Separación Demo / Real:**
   - `trading_mode` por defecto es `"demo"`.
   - `real_trading` por defecto es `DISABLED`.
   - Habilitar `real_trading` o `trading_mode="real"` requiere `real_trading_authorized=True`, `real_trading_authorized_by` no vacío y `explicit_real_auth=True` en `set_mode()`.
5. **Fail-safe ante configuración inválida:** `V3FeatureFlags.from_dict(payload, fail_safe=True)` captura errores de esquema, componentes desconocidos, modos inválidos, `auto_promotion_enabled=True` o `real_trading` no autorizado, devolviendo la configuración segura por defecto en Demo con `fallback_used=True` y `validation_errors` poblado.
