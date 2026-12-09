# Instalación y operación

## 1. Preparar Windows y MT5

1. Instala MetaTrader 5 Desktop y entra a la cuenta de Exness.
2. Activa trading algorítmico en el terminal.
3. Confirma que los símbolos configurados existen exactamente con el sufijo del broker, por ejemplo `XRPUSDm`.
4. Instala Python de 64 bits y crea el entorno:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 2. Secretos

```powershell
Copy-Item .env.example .env
```

Completa como mínimo:

```dotenv
EXNESS_MT5_PASSWORD=...
```

Telegram, noticias, PostgreSQL y el token web son opcionales. `.env` está ignorado por Git y el empaquetador nunca lo incluye.

## 3. Configuración

El archivo activo es `config/settings.json`.

- `trading_mode`: usa `paper` durante validación; `real` envía órdenes.
- `paper_balance_usdt`: saldo de simulación. Actualmente replica el saldo observado de la cuenta.
- `trade_amount_usdt`: tope monetario del riesgo permitido por operación, no tamaño fijo de orden.
- `mt5.trade_volume_lots`: tope de lotaje por orden; `0` conserva sólo el cálculo dinámico por riesgo.
- `max_simultaneous_positions`: límite compartido por cuenta.
- El lote fijo nunca evita el presupuesto monetario: si la pérdida estimada al SL supera el riesgo activo, la entrada se rechaza.
- En modo real también cuentan las posiciones manuales o externas de toda la cuenta MT5.
- El breakeven suma spread, costes configurados y un colchón antes de mover el SL a beneficio.
- `circuit_breaker_daily_loss_pct` y `_usd`: si ambos están activos se aplica el más estricto.
- `spread_limit_pct` y `slippage_limit_pct`: bloquean ejecuciones caras.
- `web.host`: usa `127.0.0.1`. Si expones otra interfaz, define `WEB_DASHBOARD_TOKEN`.

El control dinámico comienza con 1% de riesgo y permite de 0.1% a 5%. Para una cuenta pequeña, el lote mínimo del broker puede superar ese presupuesto; en ese caso la operación se rechaza.

### Laboratorio “rompe reglas”

El bloque `experiment` sólo funciona con `trading_mode: "paper"`. Prueba y rota entradas de cruce EMA, ruptura, pullback, reversión RSI, momentum MACD, continuación, reversión a la media e impulso de vela. Puede omitir filtros/cooldowns y el presupuesto monetario para experimentar, pero conserva mercado válido, spread/slippage y el límite de posiciones. Cada cierre queda asociado a su setup.

Ranking JSON: `http://127.0.0.1:8080/api/experiments`.

## 4. Verificaciones

Diagnóstico de sólo lectura:

```powershell
.\.venv\Scripts\python.exe diagnose.py
```

Verificación de sintaxis del código operativo (no valida rentabilidad):

```powershell
.\.venv\Scripts\python.exe -m compileall -q main.py backend bot
```

La carpeta `tests/` fue retirada a la Papelera por solicitud del usuario el 2026-09-05. Los cambios funcionales se implementan en `backend/` y la configuración activa; eliminar pruebas no cambia las señales ni elimina restricciones del broker.

Histórico XRP:

```powershell
.\.venv\Scripts\python.exe backfill_xrp_history.py
```

El histórico XRP sólo participa en decisiones de `XRPUSDm`; no se aplica a oro, forex o BTC.

## 5. Ejecutar

```powershell
.\.venv\Scripts\python.exe main.py
```

Dashboard: `http://127.0.0.1:8080`.

Comandos Telegram: `/status`, `/pnl`, `/stop`, `/resume`, `/close` y `/settings`. El cierre forzado se transmite a todos los workers que tengan una posición, no solamente al primero.

## 6. Condiciones para modo real

No cambies a `real` hasta cumplir todas:

1. `diagnose.py` termina sin errores.
2. El paper trading registra entradas y cierres coherentes durante un periodo suficiente.
3. El lote mínimo y el spread dejan al menos un símbolo elegible dentro del presupuesto de riesgo.
4. SL y TP aparecen en MT5 inmediatamente después de abrir.
5. Un cierre manual/SL del broker se reconcilia correctamente en el dashboard.
6. El dashboard no está expuesto públicamente sin token o proxy seguro.
7. Las credenciales antiguas fueron rotadas.

## 7. Datos y respaldos

### Gestión estructural BTC (demo, 2026-09-05)

`BTCUSDTm` usa `structure_exit_enabled: true` y `max_unprotected_hold_minutes: 0`.
No cierra únicamente por cumplir tres minutos. El motor conserva SL, break-even,
trailing y salidas de protección existentes. Además evalúa una invalidación:
dos velas M1 cerradas, completas posteriores a la entrada, cierran más allá del
rango de las cinco velas previas; ambas quedan contra EMA20 y el MACD histograma
confirma impulso contrario. M5 debe estar contrario y acompañarse de M15
contrario o ruptura de estructura M5. La lógica es simétrica para compra/venta.

Cada ciclo consulta precios y gestiona protecciones; tiene una pausa de 2 segundos
más el tiempo de procesamiento. El contexto de marcos mayores se refresca cada
20 segundos aproximadamente, usando velas cerradas. Datos incompletos o antiguos
no autorizan esta salida estructural; el SL sigue vigente. Se registra la revisión
por vela en `logs/bot.log` y el cierre como `structure_invalidation_exit`.
ETH y oro mantienen su gestión anterior. Esta regla es una hipótesis de operación
en demo, no una validación de rentabilidad. No se reinicia ni elimina el historial.

- Base activa: `data/trading_bot.db` mediante SQLite.
- Respaldo antiguo corrupto: se conserva sin modificar.
- Copia recuperada y validada: `data/trading_bot_cloud_recovered.db`.
- Los datos recuperados corresponden principalmente al bot Binance anterior y no se mezclan automáticamente con Exness.

Crear un bundle sin secretos:

```powershell
.\deploy\package_release.ps1 -IncludeState
```

Incluso con `-IncludeState`, `.env` queda excluido.
