# 229 — BOTXRP Winning & Losing Pattern Discovery

- **Base:** `673` posiciones consolidadas MT5 + contexto `H4/H1/M15/M5` en `data/training/raw/*.csv.gz`.
- **Limitación declarada:** Los `835` registros `desync` en `trades` impiden atribuir automáticamente `setup_name` a todas las `673` posiciones MT5 sin el mapeo completo por timestamp; los patrones estructurales (`BOS`, `CHoCH`, `Liquidity Sweep`, `OB`, `FVG`) quedan definidos como hipótesis causales a validar en replay sobre `prices` (`1,661,607` filas) sin *look-ahead bias*.
