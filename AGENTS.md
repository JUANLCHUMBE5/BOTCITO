# AGENTS.md — Instrucciones de Sesión (BOTXRP / xrp-trading-bot)

## 1. Inicio de Sesión Obligatorio: Skills de Notion

Al iniciar cada sesión en este repositorio, el agente **DEBE** consultar las skills habilitadas en el workspace de Notion ejecutando:

- `notion-get-enabled-skills` (servidor MCP `notion_notion`)

Cuando la solicitud del usuario corresponda a alguna especialidad del proyecto **BOTXRP**, el agente debe descargar sus instrucciones actualizadas con `notion-download-skill` usando el `id` correspondiente y aplicarlas:

| Skill | Notion Page ID | Especialidad |
| :--- | :--- | :--- |
| `bot-architecture` | `42ca32f0-f453-81ff-8b30-eb212b72b0e8` | Auditar arquitectura, infraestructura, integraciones y calidad técnica del bot. |
| `quant-trading` | `42ca32f0-f453-81b1-bcf7-f4f948d511bf` | Evaluar estrategias, señales, backtesting y rentabilidad estadística. |
| `risk-management` | `42ca32f0-f453-8107-82f4-ef5a5d273557` | Auditar exposición, lotaje, límites de pérdidas y protección del capital. |
| `ai-ml-engineering` | `42ca32f0-f453-8187-88ef-ca179bb84351` | Auditar RAG, ML, calidad de datos y aprendizaje adaptativo. |
| `qa-sre` | `42ca32f0-f453-813f-9978-dcf9c419264a` | Validar pruebas, estabilidad, recuperación y trazabilidad del bot. |
| `trading-orchestrator` | `42ca32f0-f453-81e7-b2c4-ce97e0eb06cb` | Coordinar especialistas, resolver contradicciones y validar cambios del bot. |

## 2. Fuente de Referencia y Reglas de Seguridad

- **Documentación de arquitectura en Notion:** `https://app.notion.com/p/42ca32f0f45381cfb34cf51f6de721f0`
- **Verificación obligatoria:** Toda cifra, balance, posición o parámetro histórico debe verificarse contra el repositorio, PostgreSQL, MT5 o `logs/bot.log` antes de afirmarse. Si falta acceso o evidencia, reportar el bloqueo y no inventar datos.
- **Límites operativos:**
  - **No ejecutar operaciones reales** ni cambiar `trading_mode` de `demo` a `real` sin autorización explícita del usuario.
  - No modificar estrategia, código operativo ni parámetros financieros fuera del alcance autorizado.
  - Entregar el análisis en la conversación; editar Notion o código solo dentro del alcance solicitado.
