# 133 — V3 MT5 & Notion Monitoring

## 1. Aislamiento del Borde MT5 y Observación
- `UnifiedV3System` no ejecuta llamadas directas a MT5 en ningún componente V3 (`orders_sent_by_v3 == 0`, `positions_modified_by_v3 == 0`).
- El único punto de despacho posible pertenece a `champion_zbr` bajo `ComponentMode.ACTIVE` y un hook explícito (`_champion_order_hook`), manteniendo `dry_run=True` por defecto.
- Los fallos simulados de MT5 (desconexión IPC, tick vencido/duplicado, cuenta inválida/equidad cero, respuesta perdida) quedan contenidos sin generar órdenes fantasma ni mutaciones desde V3.

## 2. Trazabilidad y Sanitización para Notion
- `PortfolioProfitLogOnlyObserver` utiliza `sanitize_text` de `backend/services/mt5_notion_sync.py` antes de persistir razones de acciones hipotéticas en JSONL.
- `V3FeatureFlags.audit_log` (`FlagChangeEvent`) y `UnifiedV3System.flag_reload_history` (`FlagReloadResult`) proveen trazabilidad hash-a-hash (`config_hash_before` / `config_hash_after`) para auditoría operativa en Notion.
