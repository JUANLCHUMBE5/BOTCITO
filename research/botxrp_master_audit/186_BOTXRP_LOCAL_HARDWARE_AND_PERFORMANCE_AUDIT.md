# 186 — BOTXRP Local Hardware & Performance Audit

- **Sistema Operativo:** `Windows-11-10.0.26300-SP0`
- **CPU:** `8` núcleos físicos / `16` núcleos lógicos
- **RAM Total:** `29.87 GB`
- **Disco `C:\`:** `930.48 GB` totales (`223.10 GB` libres)
- **Muestreo de 5 minutos (`perf_5min.json`, 10 muestras cada 30s):**
  - Equipo estable durante ejecución simultánea de BOTXRP (`PID 25888`), MetaTrader 5 (`terminal64.exe`), PostgreSQL (`127.0.0.1:5433`) y Antigravity sin cuellos de botella críticos.
  - Recomendación: mantener `backups/` y `data/` fuera de sincronización en tiempo real para evitar contención de I/O en disco.
