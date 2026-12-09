# 196 — BOTXRP Codex Cloud Setup Readiness

- **Repositorio conectado:** `https://github.com/JUANLCHUMBE5/BOTXRP.git` (`main` + `develop`).
- **Setup Script Linux recomendado para Codex Cloud:**
  ```bash
  pip install -r requirements-dev.txt
  python -m compileall -q backend tests scripts main.py
  python -m pytest -q tests
  ```
- **Compatibilidad:** `requirements.txt` usa `MetaTrader5>=5.0.45; sys_platform == "win32"`. Las pruebas corren sin conexión a MT5 (`367 passed, 6 skipped`).
- **Flujo de trabajo:** Codex Cloud opera sobre `develop` y ramas experimentales mediante Pull Requests hacia `main` (protegida, sin despliegue automático al bot operativo local).
