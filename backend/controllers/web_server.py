from __future__ import annotations

from http.server import HTTPServer, SimpleHTTPRequestHandler
import hmac
import json
import logging
import os
from pathlib import Path
import socket
import socketserver
import sys
import threading
from typing import Any
from urllib.parse import parse_qs, urlparse

from backend.config.config import AppConfig
from backend.storage.storage import Storage
from backend.services.trader import AccountTrader
from backend.controllers.bot_controller import BotController
from backend.controllers.dashboard_queries import DashboardQueries
from backend.observability import report_operational_failure
from backend.intelligence.llm_advisor import AdvisorError, review_market


class ThreadingHTTPServer(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def server_bind(self) -> None:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc_type, exc_val, _ = sys.exc_info()
        if exc_type in (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            return
        if isinstance(exc_val, OSError) and getattr(exc_val, "errno", None) in (10053, 10054, 32):
            return
        super().handle_error(request, client_address)


class WebDashboardHandler(SimpleHTTPRequestHandler):
    web_dir: Path = Path(__file__).resolve().parents[2] / "web"
    app_config: AppConfig
    storage: Storage
    controller: BotController
    traders: list[AccountTrader]
    queries: DashboardQueries

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, directory=str(self.web_dir), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        # Silenciar logs HTTP rutinarios para no saturar la consola
        pass

    def _send_json(self, data: Any, status: int = 200) -> None:
        try:
            payload = json.dumps(data, default=str).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.end_headers()
            self.wfile.write(payload)
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
            pass

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.end_headers()

    def _authorized(self) -> bool:
        expected = self.app_config.web.access_token
        if not expected:
            return True
        supplied = self.headers.get("Authorization", "")
        if supplied.startswith("Bearer "):
            supplied = supplied[7:]
        return hmac.compare_digest(supplied, expected)

    def _require_api_auth(self) -> bool:
        if self._authorized():
            return True
        self._send_json({"error": "No autorizado"}, 401)
        return False

    def do_GET(self) -> None:
        parsed_url = urlparse(self.path)
        path = parsed_url.path
        query = parse_qs(parsed_url.query)

        if path.startswith("/api/") and not self._require_api_auth():
            return

        if path == "/api/status":
            self._send_json(self.queries.status())
        elif path == "/api/symbols":
            self._send_json(self.queries.symbols())
        elif path == "/api/market":
            symbol = query.get("symbol", [self.app_config.symbols[0]])[0]
            self._send_query(self.queries.market(symbol))
        elif path == "/api/ai_evaluation":
            symbol = query.get("symbol", [self.app_config.symbols[0]])[0]
            self._send_query(self.queries.ai_evaluation(symbol))
        elif path == "/api/candles":
            symbol = query.get("symbol", [self.app_config.symbols[0]])[0]
            timeframe = query.get("timeframe", [self.app_config.timeframe])[0]
            self._send_json(self.queries.candles(symbol, timeframe))
        elif path == "/api/audit":
            symbol = query.get("symbol", [None])[0]
            limit = max(1, min(200, int(query.get("limit", [40])[0])))
            self._send_json({"audit_events": self.queries.audit(symbol, limit)["audit_events"]})
        elif path == "/api/trades":
            limit = max(1, min(200, int(query.get("limit", [100])[0])))
            self._send_json(self.queries.trades(limit))
        elif path == "/api/experiments":
            account = query.get("account", [None])[0]
            self._send_json(self.queries.experiments(account))
        elif path == "/api/monitoring":
            account = query.get("account", [None])[0]
            limit = max(1, min(500, int(query.get("limit", [100])[0])))
            self._send_json(self.queries.monitoring_summary(account=account, audit_limit=limit))
        elif path == "/api/setups/active":
            symbol = query.get("symbol", [self.app_config.symbols[0]])[0]
            self._send_query(self.queries.active_setups(symbol))
        else:
            # Servir archivo estático (HTML, CSS, JS)
            super().do_GET()

    def do_POST(self) -> None:
        parsed_url = urlparse(self.path)
        if parsed_url.path == "/api/llm_review":
            if not self._require_api_auth():
                return
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                if content_length < 1 or content_length > 1024:
                    self._send_json({"error": "Solicitud inválida"}, 400)
                    return
                data = json.loads(self.rfile.read(content_length))
                symbol = str(data.get("symbol", ""))
                trader = next((item for item in self.traders if item.symbol == symbol), None)
                if trader is None:
                    self._send_json({"error": "Símbolo no encontrado"}, 404)
                    return
                with trader.snapshot_lock:
                    snapshot = dict(trader.latest_snapshot)
                    decision = dict(trader.latest_ai_decision)
                if not snapshot or not decision:
                    self._send_json({"error": "Aún no hay evaluación de mercado disponible"}, 409)
                    return
                result = review_market(str(data.get("provider", "")), symbol, snapshot, decision)
                self._send_json(result)
            except (TypeError, ValueError, json.JSONDecodeError):
                self._send_json({"error": "Solicitud inválida"}, 400)
            except AdvisorError as exc:
                self._send_json({"error": str(exc)}, 503)
        elif parsed_url.path == "/api/control":
            if not self._require_api_auth():
                return
            try:
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length).decode("utf-8")
                data = json.loads(body) if body else {}
                action = data.get("action")

                if action == "pause":
                    self.controller.pause()
                    self._send_json({"success": True, "status": "paused"})
                elif action == "resume":
                    self.controller.resume()
                    self._send_json({"success": True, "status": "running"})
                elif action == "force_close":
                    self.controller.request_force_close()
                    self._send_json({"success": True, "status": "force_close_requested"})
                elif action == "profile":
                    new_profile = self.controller.set_profile(str(data.get("profile", "conservador")))
                    self._send_json({"success": True, "profile": new_profile})
                elif action == "strategy_mode":
                    new_mode = self.controller.set_strategy_mode(str(data.get("mode", "hybrid_auto")))
                    self._send_json({"success": True, "strategy_mode": new_mode})
                elif action == "risk":
                    val = self.controller.set_capital_fraction(float(data.get("risk", 0.05)))
                    self._send_json({"success": True, "capital_fraction": val})
                else:
                    self._send_json({"success": False, "error": f"Acción desconocida: {action}"}, 400)
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                # Invalid dashboard input is a client error; never expose internals.
                self._send_json({"success": False, "error": "Solicitud inválida"}, 400)
                logging.getLogger(__name__).warning("Solicitud de control inválida: %s", exc)
            except Exception as exc:
                # A control failure may leave the operator believing a risk action
                # succeeded. Pause new entries until it is investigated.
                report_operational_failure(
                    logging.getLogger(__name__),
                    "dashboard_control",
                    exc,
                    controller=self.controller,
                    risk_critical=True,
                )
                self._send_json({"success": False, "error": "No se pudo aplicar el control; el bot fue pausado"}, 500)
        else:
            self.send_error(404, "Endpoint not found")

    def _send_query(self, data: dict[str, Any] | None) -> None:
        if data is None:
            self._send_json({"error": "Símbolo no encontrado"}, 404)
        else:
            self._send_json(data)


class WebDashboardServer:
    def __init__(
        self,
        app_config: AppConfig,
        storage: Storage,
        controller: BotController,
        traders: list[AccountTrader],
    ) -> None:
        self.app_config = app_config
        self.host = app_config.web.host
        self.port = app_config.web.port
        self.logger = logging.getLogger("WebDashboard")
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

        WebDashboardHandler.app_config = app_config
        WebDashboardHandler.storage = storage
        WebDashboardHandler.controller = controller
        WebDashboardHandler.traders = traders
        WebDashboardHandler.queries = DashboardQueries(app_config, storage, traders, controller)

    def start(self) -> None:
        if not self.app_config.web.enabled:
            self.logger.info("Dashboard Web desactivado en configuración.")
            return

        try:
            self._server = ThreadingHTTPServer((self.host, self.port), WebDashboardHandler)
            self._thread = threading.Thread(
                target=self._server.serve_forever,
                daemon=True,
                name="WebDashboardServer",
            )
            self._thread.start()
            display_host = "localhost" if self.host in {"0.0.0.0", "127.0.0.1"} else self.host
            self.logger.info(
                "🚀 Dashboard Web iniciado y disponible en: http://%s:%d",
                display_host,
                self.port,
            )
        except OSError as exc:
            self.logger.exception("Puerto %d ocupado o bloqueado; no se puede iniciar el Dashboard Web: %s", self.port, exc)
            raise
        except Exception as exc:
            self.logger.exception("No se pudo iniciar el Dashboard Web: %s", exc)

    def stop(self) -> None:
        if self._server:
            self.logger.info("Deteniendo Dashboard Web...")
            self._server.shutdown()
            self._server.server_close()
