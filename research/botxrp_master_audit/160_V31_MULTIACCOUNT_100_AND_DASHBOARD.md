# 160 — Multi-Account MT5 (`$100` Piloto) y Dashboard Read-Only

**Fecha:** 2026-12-04

---

## 1. Procedimiento Seguro para Conectar Nueva Cuenta Demo `$100`
1. Instalar una copia portátil aislada de MetaTrader 5 (`C:\MT5_Terminals\Pilot100\terminal64.exe`).
2. Configurar credenciales únicamente en variables de entorno locales (`.env` fuera de Git/Notion/Dashboard): `MT5_PILOT_100_LOGIN`, `MT5_PILOT_100_PASSWORD`, `MT5_PILOT_100_SERVER`.
3. Lanzar un proceso Python separado con su propio `db_schema="pilot_100"` y `state_dir="data/accounts/pilot_100"` mediante `MultiAccountMT5Coordinator` (`backend/services/multi_account_mt5.py`), prohibiendo `mt5.login()` dinámico (`CrossAccountIsolationError`).

## 2. Dashboard Unificado Read-Only (`/api/monitoring`)
- `DashboardQueries.monitoring_summary()` (`read_only=True`) ya expone `"v3"` con `virtual_accounts` (`$50..$1,000`), `weekend_mode` (`btc_24_7_open`), `news_intelligence`, señales, vetos, latencia, P7 y errores, apto para acceso de solo lectura de participantes sin exponer credenciales.
