# 221 — BOTXRP Historical Learning Validation Report

- **Estado:** Auditoría completada en modo solo lectura (`0` modificaciones a tablas, modelos o RAG operativos).
- **Bloqueador principal para entrenamiento directo sobre `positions`:** `835` registros `desync` en `trades` y ausencia de pérdidas negativas registradas en `positions` 14d; mitigación: reconciliar contra MT5 deals antes de entrenar candidatos ML.
