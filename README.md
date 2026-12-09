# XRP Trading Bot — Exness / MetaTrader 5

Bot de trading algorítmico para MetaTrader 5 con análisis multi-timeframe, entradas LONG/SHORT, gestión de riesgo por stop-loss, persistencia SQLite/PostgreSQL, Telegram y dashboard web.

La descripción completa del estado actual, arquitectura, reglas, seguridad e historial de cambios está en [DOCUMENTACION_COMPLETA.md](./DOCUMENTACION_COMPLETA.md).

La distribución por capas y las reglas para mantener módulos y hooks reutilizables están en [ARCHITECTURE.md](./ARCHITECTURE.md).

## Estado seguro por defecto

- `trading_mode` está en `paper`.
- El dashboard escucha únicamente en `127.0.0.1`.
- Las contraseñas se cargan desde `.env`; no deben guardarse en JSON ni en Git.
- El volumen se calcula a partir del saldo, porcentaje de riesgo, distancia al stop y especificación real del símbolo.
- El límite de posiciones y el estado financiero se comparten entre todos los símbolos de una cuenta.

## Requisitos

- Windows 10/11.
- Python de 64 bits.
- MetaTrader 5 Desktop instalado, abierto y conectado a la cuenta correcta.

La librería oficial `MetaTrader5` no funciona en un servidor Ubuntu convencional. Los scripts Linux se conservan sólo como referencia histórica y se detienen con un mensaje explicativo.

## Inicio rápido

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe diagnose.py
.\.venv\Scripts\python.exe main.py
```

Completa `.env` antes del diagnóstico. Mantén `trading_mode: "paper"` hasta acumular resultados suficientes y reconciliar manualmente cada operación con MT5.

Consulta [INSTRUCTIONS.md](./INSTRUCTIONS.md) para configuración y operación, y [RECOVERY.md](./RECOVERY.md) para el inventario recuperado de la computadora anterior.

## Datos y entrenamiento de entradas

El bot incluye un pipeline reproducible para descargar historia M1, construir
features causales multi-timeframe y entrenar un filtro de calidad:

```powershell
python scripts/download_mt5_training_data.py
python scripts/extend_training_history.py
python scripts/train_entry_quality_model.py --input data/training/raw_extended
```

El resultado y sus métricas fuera de muestra quedan en
`data/models/entry_quality_report.json`. El runtime sólo permite que el modelo
bloquee entradas cuando ese reporte contiene `approved_for_filter: true`.
Mientras no alcance ese requisito, permanece en modo auditoría y no altera las
señales existentes. Entrenar un modelo no garantiza rentabilidad ni elimina el
riesgo de pérdida.

## Filtro automático DEMO con Gemini o Groq

Con `llm_auto_enabled: true`, la cuenta DEMO requiere una respuesta `ALLOW` del
proveedor indicado en `llm_auto_provider` (`gemini` o `groq`) antes de reservar una
entrada. Se consulta únicamente cuando las reglas de la estrategia ya aprobaron
una señal. Clave ausente, respuesta inválida o fallo del proveedor dejan la entrada
pendiente. Una aprobación dura hasta 20 segundos, pertenece a una vela/dirección/
setup concretos y se descarta si el precio cambia más de 0.1%.

Las posiciones abiertas reciben recomendaciones `HOLD` o `REVIEW_EXIT`. Estas
recomendaciones no cierran operaciones ni modifican stops; stop y trailing siguen
bajo las reglas del bot. Las consultas corren en segundo plano, a lo sumo una cada
20 segundos por símbolo y una cada 60 segundos por señal/posición. Solo se envían
campos de mercado y posición permitidos, sin credenciales ni identificadores de
cuenta. Este filtro automático no se aplica a cuentas REAL ni PAPER.

Configura una clave nueva en variables de entorno locales, nunca en el código ni
en el chat: `GEMINI_API_KEY` para Gemini o `GROQ_API_KEY` para Groq. Puedes cambiar
los modelos mediante `GEMINI_MODEL` y `GROQ_MODEL`; los valores por defecto son
`gemini-3.5-flash-lite` y `qwen/qwen3.8-27b`. Reinicia el backend después de
configurar la variable. Los botones manuales usan `/api/llm_review` y requieren el
token de control del dashboard; el flujo automático consulta desde el backend y
no depende del token del navegador. El panel muestra configuración y revisiones.
