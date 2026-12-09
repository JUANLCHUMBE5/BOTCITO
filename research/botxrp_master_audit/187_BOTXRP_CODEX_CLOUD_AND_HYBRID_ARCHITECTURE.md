# 187 — BOTXRP Codex Cloud & Hybrid Architecture

## 1. Viabilidad de Codex Cloud (documentación oficial vigente)
- **Contenedor Linux (`openai/codex-universal`):** soporta Python, `pytest`, `AGENTS.md`, `MCP` y scripts de setup con acceso a internet durante la fase de setup.
- **Restricciones clave:**
  - Durante la fase de ejecución del agente, el acceso a internet está **bloqueado por defecto** (configurable por allowlist/métodos HTTP seguros).
  - **Secretos:** solo disponibles durante el script de setup; se eliminan antes de que el agente ejecute código.
  - **Incompatibilidad MT5:** `MetaTrader5` requiere Windows + terminal `terminal64.exe` local; no puede ejecutarse nativamente en Codex Cloud Linux (solo pruebas unitarias/mocked).

## 2. Alternativas evaluadas
| Alternativa | Ventajas | Desventajas | Recomendación |
| :--- | :--- | :--- | :--- |
| **A. 100% Local** | Latencia mínima a MT5/PG, sin costos cloud | Depende de PC local encendido | Actual (válido para Demo inicial) |
| **B. Operativo Local + GitHub Privado + Codex Cloud** | Desarrollo/PRs en nube sin cargar PC local | MT5 sigue requiriendo Windows local | **Recomendada a corto plazo** |
| **C. VPS Windows + GitHub Privado + Codex Cloud** | 24/7 sin depender del PC local | Costo mensual de VPS Windows | **Recomendada para producción/24x7** |

## 3. Túneles y seguridad
- No exponer PostgreSQL (`5433`) ni MT5 directamente a internet.
- Para acceso remoto seguro o MCP de solo lectura, usar Tailscale o Cloudflare Tunnel con autenticación estricta, nunca puertos abiertos sin cifrado.
