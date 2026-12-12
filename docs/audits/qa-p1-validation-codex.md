# Validación QA de P1 · 12 de diciembre de 2026

**FAIL por contención residual en cierres.** La suite pasa. El caso sin PnL inmediato mantiene bloqueada la cuenta durante la espera. No se ejecutaron operaciones reales ni se modificaron código, pruebas o configuración.

## Evidencia reproducible

- `.venv\Scripts\python.exe -m pytest tests/test_p1_backend.py tests/test_p1_entry_and_shutdown.py tests/test_manual_bias_strict_shadow.py -q` → `25 passed in 2.52s`.
- `.venv\Scripts\python.exe -m pytest tests -x -q` → `360 passed in 82.21s (0:01:22)`, salida 0, sin fallos ni omisiones.
- Comprobación adicional en memoria con las fixtures executor y position de test_p1_backend, AccountRuntime.from_balance(100) y cliente simulado. Bajo rt.lock, igual que en trader.py:346-347, se llamó a close_position_quantity con motivo circuit_breaker, cantidad 1 y precio 102. El cliente devolvió volumen 1, precio 102 y pnl=None, con PnL acumulado posterior de 5. Se sustituyó time.sleep por una sonda que consultó la propiedad del lock. Resultado literal `sleep 0.5 owned True`. La prueba existente en test_p1_backend.py:109 proporciona pnl=2 y solo cubre el camino rápido.

## Revisión por componente

| Punto | Resultado y evidencia |
|---|---|
| Bloqueo de cuenta | **FAIL**. trader.py:319,509-515 consulta balance y posiciones fuera del lock. trader_evaluation.py:338-340 espera tras liberarlo y execution_dispatch.py ya no espera. En cambio, trader.py:346-347,357-364,374-376 mantiene el lock al cerrar y execution_closes.py:145-148 aún espera si falta PnL. También se consulta historial durante la reconciliación bajo el lock de trader.py:320. |
| Reconciliación | PASS en el escenario simulado. reconciliation.py:162-179 espera volumen acumulado confirmado. execution_closes.py:173-212 descuenta el PnL ya registrado. El test de cierre parcial confirma una sola operación contable por 2 unidades, delta 8, saldo diario de PnL 9 y ninguna orden adicional. |
| GET legacy | PASS con token configurado localmente. web_server.py:78-99 aplica el control antes de despachar /api/*. Cinco rutas sin credenciales dan 401 y status acepta Bearer válido. Sin token configurado se permite el acceso. |
| SL inicial y poda | PASS. trader_positions.py:93 lee initial_stop_loss_price y usa cero si falta. trader.py:65-84,189-190 limita ambos conjuntos a 4096 claves FIFO cada uno. |
| PostgreSQL | PASS para inicialización. storage_connection.py:117-131 comprueba dos veces el pool bajo lock. Ocho hilos compartieron una instancia simulada. |
| Apagado | PASS para señal y secuencia probada. main.py:99-149,280 mueve el cierre a finally, pausa, detiene servidores, espera traders y noticias y libera el lock de instancia. Los joins tienen límite de tiempo y no se verifica que todos terminaran. No se observa cierre explícito del pool PG en esa ruta. |
| Entrada | PASS para limpieza cubierta. execution_entry.py:29-71,564 prioriza el cliente con alternativa MT5 y reutiliza el almacén de trazas inyectado o interno. Las pruebas cubren ausencia de logs de lote fijo, cálculo y reutilización. No se acredita equivalencia de presupuestos entre preview y ejecución. |

## Invariantes y límites de atribución

Se revisaron git status -sb y git diff HEAD. main y la referencia local origin/main coincidían en dc94fbb56051e6faf64dfe05cde0b5d178f43e14, sin cambios preparados ni commits de QA. Había modificaciones ajenas al alcance. De los 15 archivos pedidos, Git muestra modificaciones en trader.py, reconciliation.py, web_server.py, settings.json, main.py y ARCHITECTURE.md. Se inspeccionaron directamente los nueve sin seguimiento, trader_positions.py, trader_evaluation.py, storage_connection.py, execution_dispatch.py, execution_closes.py, execution_entry.py y los tres tests focalizados. No hay una instantánea Git aislada de antes de P1.

- **Modo y estrategia**. load_config devolvió demo y zone_bos_retest. HEAD ya contemplaba el enrutamiento condicional a modular que aparece en trader_signal_pipeline.py:288-299. Se confirma el selector, sin certificar equivalencia integral de la estrategia.
- **Shadow**. settings.json:3-5 habilita manual_bias_strict_shadow con shadow_only=true. manual_bias_strict_shadow.py:54-55 rechaza desactivar esa restricción y en 196-197 y 242-243 registra order_sent=False.
- **Riesgo sin cambios en P1 no certificable**. default_capital_fraction=0.01 y demo_capital_fraction=0.5 coinciden con HEAD. Frente a HEAD, max_risk_per_trade_pct cambia de 0.25 a 0.17, circuit_breaker_daily_loss_pct de 0.12 a 0 y aparecen max_risk_usd_cap=25 USD y symbol_daily_loss_limit_usd=15 USD. El límite diario global en USD figura en cero. El informe previo quant-audit-codex.md:67-68 ya documentaba estos valores y arch-audit-antigravity.md:53-54 ya describía la fórmula de presupuesto dinámico que sigue en execution_entry.py:166,511,532. No se atribuyen esas diferencias a P1. Los datos no acreditan un rango general del 25–30 %. El tope de 25 USD es monetario.

Para cerrar el hallazgo se necesita comprobar que un cierre sin PnL inmediato no espera bajo el lock de cuenta y conservar la contabilidad única. Para certificar la invariancia financiera hace falta una referencia previa a P1 de los archivos afectados. Validación local con QA y qa-sre, sin verificación contra MT5 o PostgreSQL reales.
