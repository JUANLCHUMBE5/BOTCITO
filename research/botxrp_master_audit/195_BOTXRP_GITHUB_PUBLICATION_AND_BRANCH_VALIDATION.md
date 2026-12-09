# 195 — BOTXRP GitHub Publication & Branch Validation

- **Fecha:** 2026-12-05 17:03 -05:00
- **Repositorio remoto:** `https://github.com/JUANLCHUMBE5/BOTXRP.git` (privado, sin `force push`).
- **Ramas publicadas:**
  - `main`: Commit `2d705dc0f31d7422e34ae9f0ce0872ae62ff2540` — versión estable `V3.1A/B` (excluyendo `tx_state_store.py`, `virtual_accounts.py`, `multi_account_mt5.py`).
  - `develop`: Commit `d178b750b3f0fc2cb4afea6a2c5ef632351e85bd` — baseline limpio desde `botxrp-github-clean` (`222` archivos, `2.31 MB`, `0` secretos, `367 passed, 6 skipped`).
- **Justificación de 6 pruebas omitidas:** Corresponden a fixtures locales opcionales en `data/` y `snapshots/` excluidos intencionalmente de GitHub por privacidad/tamaño.
- **Aislamiento:** `xrp-trading-bot` (operativo) y `xrp-trading-bot-exp` (experimental) permanecen intactos y separados en local.
