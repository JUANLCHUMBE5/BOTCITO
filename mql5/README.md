# NexusGuardian

`NexusGuardian.mq5` es una capa de protección; no genera señales ni abre posiciones.

- Sólo reconoce posiciones con `magic_number=26082401` o comentario que empiece con `NEXUS`.
- Coloca un stop de emergencia si falta, mueve a break-even y aplica trailing simétrico para LONG/SHORT.
- `EnableGuardian` queda en `false` por defecto. No debe activarse en una cuenta real hasta completar la validación PAPER y una prueba demo.
- Con `ManageCurrentChartOnly=true`, se adjunta una instancia por gráfico y se ajustan sus porcentajes al instrumento.

La copia compilada del EA se instala en la carpeta `MQL5/Experts` del terminal Exness. El proceso Python sigue siendo el único responsable de seleccionar y abrir entradas.
