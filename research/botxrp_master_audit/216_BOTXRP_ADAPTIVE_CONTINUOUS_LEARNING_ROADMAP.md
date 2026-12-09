# 216 — BOTXRP Adaptive Continuous Learning Roadmap

1. **Registro continuo:** Capturar snapshots pre-entrada en PostgreSQL (`trades` + `positions`) sin *look-ahead bias*.
2. **Evaluación diaria:** Reconciliar MT5 deals vs PostgreSQL y detectar drift de features/régimen.
3. **Reentrenamiento semanal:** Solo si hay muestra suficiente; validar mediante Champion/Challenger y rechazar modelos degradados.
4. **Promoción:** Exigir autorización humana explícita y mantener rollback inmediato.
