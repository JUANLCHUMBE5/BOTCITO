# Registro de recuperación

Fecha de reconstrucción: 2026-08-21.

## Código localizado

- Git sólo conservaba tres commits de documentación y una versión base.
- `dist/` conserva múltiples bundles entre mayo y junio de 2026.
- El bundle más reciente, `xrp-bot-deploy-20260603-171753.zip`, permitió identificar protecciones perdidas durante la adaptación de Binance/CCXT a Exness/MT5.
- Esas protecciones fueron reincorporadas al código actual; los bundles originales no fueron borrados.

## Bases de datos

`data/trading_bot_cloud_backup.db` está parcialmente corrupta y se conserva intacta.

Se creó `data/trading_bot_cloud_recovered.db`, cuya verificación `PRAGMA quick_check` devuelve `ok`. Contiene:

- 190 trades.
- 4 registros de posiciones cerradas.
- 113,806 auditorías.
- 159,266 precios.
- 169,000 snapshots recuperados antes de la página corrupta.
- 26,078 velas históricas XRP.
- PnL realizado registrado en cierres: aproximadamente USD 1.4776.

La base recuperada pertenece al bot Binance anterior (`XRP/USDT:USDT`, BTC, SOL y ETH). Por seguridad no se fusionó con la base activa de Exness.

## Seguridad

- Se retiraron contraseñas incrustadas en `config/settings.json`.
- Un bundle de migración antiguo contiene `.env`: `dist/xrp-bot-migration-20260524-205420.zip`.
- Ese archivo no se eliminó porque forma parte del material recuperado.
- Deben rotarse las contraseñas de MT5/PostgreSQL y los tokens que hayan existido en esa copia.
- El empaquetador actualizado excluye siempre `.env`.
