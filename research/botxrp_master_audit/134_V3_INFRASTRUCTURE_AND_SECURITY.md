# 134 — V3 Infrastructure and Security (`task-4028`)

## 1. Invariantes Estrictos de Ejecución
- **Componentes no ejecutores:** Ningún componente en `SHADOW`, `LOG_ONLY`, `PASSIVE`, `OFFLINE`, `SIMULATION` o `DISABLED` puede enviar órdenes (`can_component_execute() == False`) ni modificar posiciones reales (`can_component_modify_positions() == False`).
- **Frontera Demo / Real:** Cuando `real_trading == ComponentMode.DISABLED` o `trading_mode == "demo"`, `real_trading` permanece bloqueado. `V3FeatureFlags` exige `real_trading_authorized=True`, `real_trading_authorized_by` no vacío y `trading_mode="real"` para autorizar ejecución real.
- **Auto-promoción bloqueada:** `auto_promotion_enabled` está fijado permanentemente en `False` en `V3FeatureFlags`.
- **Autoridad RAG/ML nula:** `RAGKnowledgeIntelligence.can_execute_orders()` retorna `False` y `authorize_order()` lanza `PermissionError`.

## 2. Aislamiento de Fallos y Recarga Atómica de Flags
- **Aislamiento Champion:** `evaluate_champion()` se ejecuta primero sobre entradas inmutables; cualquier excepción o timeout en `market_intelligence`, `opportunity_intelligence`, `adaptive_router`, `adaptive_capital_manager`, `portfolio_profit_p7`, `rag_ml`, `prospective_shadow_runner` o `unified_shadow_lab` se captura en `SystemErrorRecord(isolated_from_champion=True)` sin alterar la decisión del Champion.
- **Arranque Fail-Safe:** `UnifiedV3System.from_config()` utiliza `V3FeatureFlags.from_dict(..., fail_safe=True)`, revirtiendo a valores seguros en `demo` ante configuración corrupta.
- **Recarga Atómica:** `UnifiedV3System.reload_flags(new_cfg)` valida con `fail_safe=False`; ante flags inválidos, contradictorios o ausentes, rechaza atómicamente conservando intactos `self.flags` y `config_hash`.
