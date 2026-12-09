# Observaciones de operaciones en capturas

`trader_screenshot_observations_2026-10-05.csv` transcribe únicamente valores legibles en las imágenes compartidas por el usuario.

- `pnl_state` distingue historial aparentemente cerrado de PnL flotante mostrado en posiciones abiertas.
- `confidence` indica legibilidad visual, no calidad de la operación ni probabilidad de ganar.
- `training_eligible` se mantiene en `no`: una captura no contiene el historial completo, exposición, stop loss, comisiones y desenlace necesarios para entrenar o validar una estrategia.
- `pnl_currency` queda `not_visible` si la imagen no identifica claramente la divisa de la cuenta.
- Las fechas sin año se conservan como aparecen; no se infiere el año.
- Los resúmenes con discrepancias o filas recortadas se registran como agregados, no como operaciones individuales.
- Ningún registro se conecta al bot ni puede generar órdenes. Para validar patrones se necesita un historial completo, autorizado y de solo lectura, con tickets y entradas/salidas conciliables.

El archivo es una transcripción manual de baja escala, no un OCR auditado ni evidencia independiente de rentabilidad. Los importes se transcriben con dos decimales; los precios conservan los decimales visibles porque son precisión de cotización.
