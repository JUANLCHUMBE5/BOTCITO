# 239 — BOTXRP Real Historical Dataset Construction

- **Base disponible:** `673` posiciones consolidadas MT5 (`+165.61 USD`) + `1,661,607` filas en `prices` + `1,632,296` en `account_snapshots`.
- **Exclusión causal:** Los `835` registros `desync` sin `parent_ticket` exacto quedan excluidos de entrenamiento directo para evitar *label leakage*.
