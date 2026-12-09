# 188 — BOTXRP GitHub Security & Migration Readiness

- **Tamaño total del directorio:** `2,150.64 MB`
  - `backups/`: `1,058.61 MB` (excluir de Git)
  - `data/`: `495.30 MB` (excluir de Git; usar almacenamiento externo/LFS si aplica)
  - `.git/`: `23.29 MB`
  - `logs/`: `11.78 MB` (excluir de Git)
  - `research/`: `4.53 MB`
  - `backend/`: `2.78 MB`
  - `tests/`: `2.46 MB`
  - `config/`: `0.07 MB` (subir solo plantillas `settings.example.json`, nunca credenciales)
  - `bot/`: `0.03 MB`
- **Estado Git:** Rama `* main`, remoto `origin https://github.com/JUANLCHUMBE5/BOTCITO.git`.
- **Recomendación:** Mantener `backups/`, `data/`, `logs/`, `.env` y `config/settings.json` con credenciales fuera del repositorio remoto privado; subir únicamente código (`backend/`, `bot/`, `tests/`, `research/`, `AGENTS.md`, `requirements*.txt`).
