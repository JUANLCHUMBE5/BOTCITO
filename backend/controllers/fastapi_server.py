"""Validated, opt-in FastAPI control surface for the trading bot.

The legacy dashboard remains on its existing local endpoint during migration.
This API exposes state-changing operations and dashboard queries through
strongly validated DTOs, clean middleware, and domain boundaries.
"""

from __future__ import annotations

import hmac
import logging
import threading

from fastapi import FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

from backend.config.config import AppConfig
from backend.controllers.bot_controller import BotController
from backend.controllers.dashboard_queries import DashboardQueries
from backend.dtos.control import ControlRequestDTO
from backend.middleware.error_handler import register_error_handlers
from backend.storage.storage import Storage
from backend.observability import report_operational_failure

# Backward compatibility alias
ControlRequest = ControlRequestDTO


def create_control_app(config: AppConfig, controller: BotController, storage: Storage | None = None, traders: list[object] | None = None) -> FastAPI:
    app = FastAPI(title="Nexus Trading Control API", version="1.0.0", docs_url=None, redoc_url=None)
    register_error_handlers(app)
    app.add_middleware(CORSMiddleware, allow_origins=["http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8080", "http://localhost:8080"], allow_credentials=False, allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])
    logger = logging.getLogger("ControlAPI")

    def require_token(authorization: str | None) -> None:
        expected = config.web.access_token
        if not expected:
            return
        supplied = (authorization or "").removeprefix("Bearer ")
        if not hmac.compare_digest(supplied, expected):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No autorizado")

    queries = DashboardQueries(config, storage, traders or [], controller) if storage is not None else None

    def require_queries() -> DashboardQueries:
        if queries is None:
            raise HTTPException(status_code=503, detail="Consultas de dashboard no configuradas")
        return queries

    @app.get("/health/live")
    def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/v2/control/state")
    def control_state(authorization: str | None = Header(default=None)) -> dict[str, object]:
        require_token(authorization)
        return {
            "paused": controller.is_paused(),
            "profile": controller.get_profile(),
            "strategy_mode": controller.get_strategy_mode(),
            "capital_fraction": controller.get_capital_fraction(),
        }

    @app.get("/api/v2/symbols")
    def symbols(authorization: str | None = Header(default=None)) -> dict[str, object]:
        require_token(authorization)
        return require_queries().symbols()

    @app.get("/api/v2/status")
    def dashboard_status(authorization: str | None = Header(default=None)) -> dict[str, object]:
        require_token(authorization)
        return require_queries().status()

    @app.get("/api/v2/market")
    def market(symbol: str, authorization: str | None = Header(default=None)) -> dict[str, object]:
        require_token(authorization)
        result = require_queries().market(symbol)
        if result is None:
            raise HTTPException(status_code=404, detail="Símbolo no encontrado")
        return result

    @app.get("/api/v2/ai_evaluation")
    def ai_evaluation(symbol: str, authorization: str | None = Header(default=None)) -> dict[str, object]:
        require_token(authorization)
        result = require_queries().ai_evaluation(symbol)
        if result is None:
            raise HTTPException(status_code=404, detail="Símbolo no encontrado")
        return result

    @app.get("/api/v2/candles")
    def candles(symbol: str, timeframe: str = "1m", authorization: str | None = Header(default=None)) -> dict[str, object]:
        require_token(authorization)
        return require_queries().candles(symbol, timeframe)

    @app.get("/api/v2/audit")
    def audit(symbol: str | None = None, limit: int = 40, authorization: str | None = Header(default=None)) -> dict[str, object]:
        require_token(authorization)
        return require_queries().audit(symbol, max(1, min(200, limit)))

    @app.get("/api/v2/trades")
    def trades(limit: int = 100, authorization: str | None = Header(default=None)) -> dict[str, object]:
        require_token(authorization)
        return require_queries().trades(max(1, min(200, limit)))

    @app.get("/api/v2/experiments")
    def experiments(account: str | None = None, authorization: str | None = Header(default=None)) -> dict[str, object]:
        require_token(authorization)
        return require_queries().experiments(account)

    @app.get("/api/v2/monitoring")
    def monitoring(account: str | None = None, limit: int = 100, authorization: str | None = Header(default=None)) -> dict[str, object]:
        require_token(authorization)
        return require_queries().monitoring_summary(account=account, audit_limit=max(1, min(500, limit)))

    @app.get("/api/v2/setups/active")
    def active_setups(symbol: str = "all", authorization: str | None = Header(default=None)) -> dict[str, object]:
        require_token(authorization)
        result = require_queries().active_setups(symbol)
        if result is None:
            raise HTTPException(status_code=404, detail="Símbolo no encontrado")
        return result

    @app.post("/api/v2/control")
    def control(request: ControlRequest, authorization: str | None = Header(default=None)) -> dict[str, object]:
        require_token(authorization)
        try:
            if request.action == "pause":
                controller.pause()
                return {"success": True, "status": "paused"}
            if request.action == "resume":
                controller.resume()
                return {"success": True, "status": "running"}
            if request.action == "force_close":
                controller.request_force_close()
                return {"success": True, "status": "force_close_requested"}
            if request.action == "profile":
                return {"success": True, "profile": controller.set_profile(request.profile or "")}
            if request.action == "strategy_mode":
                return {"success": True, "strategy_mode": controller.set_strategy_mode(request.mode or "")}
            return {"success": True, "capital_fraction": controller.set_capital_fraction(request.risk or 0.0)}
        except Exception as exc:
            report_operational_failure(logger, "fastapi_control", exc, controller=controller, risk_critical=True)
            raise HTTPException(status_code=500, detail="No se pudo aplicar el control; el bot fue pausado") from exc

    return app


class FastAPIControlServer:
    """Runs the opt-in ASGI control API beside the legacy read dashboard."""

    def __init__(self, config: AppConfig, controller: BotController, storage: Storage, traders: list[object]) -> None:
        self.config = config
        self.controller = controller
        self.storage = storage
        self.traders = traders
        self._thread: threading.Thread | None = None
        self._server: uvicorn.Server | None = None
        self.logger = logging.getLogger("ControlServer")

    def start(self) -> None:
        port = int(self.config.web.api_port)
        if not self.config.web.api_enabled or port <= 0:
            return
        app = create_control_app(self.config, self.controller, self.storage, self.traders)
        server_config = uvicorn.Config(
            app=app,
            host=self.config.web.host,
            port=port,
            log_level="warning",
            access_log=False,
        )
        self._server = uvicorn.Server(server_config)
        self._thread = threading.Thread(target=self._server.run, name="FastAPIControlServer", daemon=True)
        self._thread.start()
        self.logger.info("FastAPI control surface iniciado en http://%s:%s", self.config.web.host, port)

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
            self._thread = None
