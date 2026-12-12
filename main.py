from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from typing import Any, Callable

# Auto-delegar a .venv si el intérprete actual no tiene MetaTrader5 instalado
_venv_python = os.path.join(os.path.dirname(__file__), ".venv", "Scripts", "python.exe")
if os.path.exists(_venv_python) and os.path.abspath(sys.executable).lower() != os.path.abspath(_venv_python).lower():
    try:
        import MetaTrader5
    except ImportError:
        sys.exit(subprocess.call([_venv_python] + sys.argv))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")

from backend.config import load_config, validate_config
from backend.services.notifier import TelegramNotifier
from backend.storage.storage import Storage
from backend.services.trader import AccountTrader
from backend.controllers.bot_controller import BotController
from backend.controllers.dashboard_queries import DashboardQueries
from backend.controllers.fastapi_server import FastAPIControlServer
from backend.controllers.web_server import WebDashboardServer
from backend.execution.exchange_client import ExchangeClient
from backend.intelligence.rag_memory import RAGMemoryEngine
from backend.risk.risk import AccountRuntime
from backend.risk.signal_coordinator import PortfolioSignalCoordinator
from backend.services.macro_calendar import MacroCalendarService
from backend.services.market_news_advisor import MarketNewsAdvisor


def setup_logging(log_path: str) -> None:
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(threadName)s | %(message)s"
    )
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers.clear()

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)

    file_handler = RotatingFileHandler(
        log_path, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)

    root_logger.addHandler(console)
    root_logger.addHandler(file_handler)


def _acquire_single_instance_lock(mutex_name: str = "Local\\XRPTradingBot_SingleInstance") -> Any | None:
    """Evita ejecutar múltiples instancias del bot contra MT5 y la base de datos."""
    if os.name != "nt":
        return None
    import ctypes

    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, mutex_name)
    if not handle:
        raise RuntimeError("No se pudo crear el mutex de instancia única.")
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        raise RuntimeError(f"Ya existe otra instancia del bot ejecutándose ({mutex_name}).")
    return handle


def _release_single_instance_lock(handle: Any | None) -> None:
    """Libera el mutex de instancia única en Windows."""
    if os.name != "nt" or not handle:
        return
    import ctypes

    ctypes.windll.kernel32.CloseHandle(handle)


def _is_thread_alive(thread: Any) -> bool:
    """Comprueba si un hilo está vivo sin quedar atrapado en mocks sin configurar."""
    checker = getattr(thread, "is_alive", None)
    return bool(callable(checker) and checker() is True)


def _create_stop_handler(
    stop_event: threading.Event,
    received_signal: list[int | None],
) -> Callable[[int, Any], None]:
    """Crea un signal handler mínimo y seguro sin I/O ni locks de red/logging."""

    def handle_stop(signum: int, _frame: Any) -> None:
        received_signal[0] = signum
        stop_event.set()

    return handle_stop


def _shutdown_runtime(
    *,
    stop_event: threading.Event,
    controller: Any,
    dashboard: Any,
    fastapi_server: Any,
    traders: list[Any],
    news_advisor: Any,
    instance_lock: Any | None,
    received_signal: list[int | None] | None = None,
) -> None:
    """Detiene servidores y espera hilos en el hilo principal tras stop_event.set()."""
    if received_signal and received_signal[0] is not None:
        logging.info("Señal %s recibida. Cerrando bot...", received_signal[0])
    stop_event.set()
    if controller is not None:
        try:
            controller.pause()
        except Exception as exc:
            logging.warning("Error pausando controlador al cerrar: %s", exc)
    if dashboard is not None:
        try:
            dashboard.stop()
        except Exception as exc:
            logging.warning("Error deteniendo WebDashboardServer: %s", exc)
    if fastapi_server is not None:
        try:
            fastapi_server.stop()
        except Exception as exc:
            logging.warning("Error deteniendo FastAPIControlServer: %s", exc)
    for trader in traders:
        try:
            if not hasattr(trader, "is_alive") or trader.is_alive() is not False:
                trader.join(timeout=10.0)
        except Exception as exc:
            logging.warning("Error esperando hilo trader al cerrar: %s", exc)
    if news_advisor is not None and getattr(news_advisor, "enabled", False):
        try:
            if not hasattr(news_advisor, "is_alive") or news_advisor.is_alive() is not False:
                news_advisor.join(timeout=5.0)
        except Exception as exc:
            logging.warning("Error esperando hilo news_advisor al cerrar: %s", exc)
    _release_single_instance_lock(instance_lock)


def main() -> None:
    config_path = "config/settings.json"
    if "--config" in sys.argv:
        idx = sys.argv.index("--config")
        if idx + 1 < len(sys.argv):
            config_path = sys.argv[idx + 1]

    config = load_config(config_path)
    validate_config(config)
    setup_logging(str(config.log_path))

    instance_lock = None
    if os.environ.get("PYTEST_CURRENT_TEST") is None:
        try:
            instance_lock = _acquire_single_instance_lock()
        except RuntimeError as exc:
            logging.error("%s Abortando arranque duplicado.", exc)
            sys.exit(1)

    logging.info(
        "Exchange: %s | Modo activo: %s | Símbolos: %s",
        config.exchange,
        config.trading_mode,
        ", ".join(config.symbols),
    )
    notifier = TelegramNotifier(config.telegram)

    if config.trading_mode == "real":
        for account in config.accounts:
            notifier.send_security_alert(
                f"Modo REAL activado para la cuenta '{account.name}'."
            )

    storage = Storage(config.database_path, config.database)
    stop_event = threading.Event()
    controller = BotController(trading_mode=config.trading_mode)
    controller.set_strategy_mode(config.strategy_mode)
    if config.strategy_mode == "conservative":
        controller.set_profile("conservador")
    if config.trading_mode == "demo":
        controller.set_capital_fraction(config.demo_capital_fraction)

    execution_symbols = [
        symbol for symbol in config.symbols
        if config.strategy.execution_enabled_for_symbol(symbol)
    ]
    signal_coordinator = PortfolioSignalCoordinator(
        execution_symbols,
        ranking_window_seconds=0.25,
        max_winners=min(config.strategy.max_simultaneous_positions, max(1, len(execution_symbols))),
    )
    rag_memory = RAGMemoryEngine()
    macro_calendar = MacroCalendarService(
        enabled=config.news.macro_shield_enabled,
        pre_news_minutes=config.news.macro_pre_news_minutes,
        post_news_minutes=config.news.macro_post_news_minutes,
    )
    traders = []
    for account in config.accounts:
        runtime = AccountRuntime.from_balance(account.paper_balance_usdt)
        client = ExchangeClient(config, account)
        raw_open_positions = storage.get_open_positions(account.name)
        open_db_symbols = (
            {pos.symbol for pos in raw_open_positions if getattr(pos, "mode", config.trading_mode) == config.trading_mode}
            if isinstance(raw_open_positions, (list, tuple, set))
            else set()
        )
        active_symbols = [
            symbol for symbol in config.symbols
            if config.strategy.bool_for_symbol(symbol, "execution_enabled", True)
            or config.strategy.bool_for_symbol(symbol, "analysis_enabled", False)
            or symbol in open_db_symbols
        ]
        if not active_symbols:
            active_symbols = list(config.symbols)
        for symbol in active_symbols:
            traders.append(AccountTrader(
                config, account, symbol, storage, notifier, stop_event, controller,
                client=client, runtime=runtime, macro_calendar=macro_calendar,
                signal_coordinator=signal_coordinator, rag_memory=rag_memory,
            ))

    news_queries = DashboardQueries(config, storage, traders, controller)
    news_advisor = MarketNewsAdvisor(config, news_queries, stop_event, notifier=notifier)
    for trader in traders:
        trader.market_news_advisor = news_advisor

    try:
        from backend.v3.live_bridge import get_shared_v3_bridge

        def _collect_weekend_frames() -> dict[str, Any]:
            frames_map: dict[str, Any] = {}
            for t in traders:
                cached = getattr(t, "_last_closed_frame", None)
                if cached is not None:
                    frames_map[t.symbol] = cached
            return frames_map

        get_shared_v3_bridge().start_weekend_scheduler(
            _collect_weekend_frames,
            interval_seconds=300.0,
            stop_event=stop_event,
        )
    except Exception as exc:
        logging.warning("No se pudo iniciar WeekendIntelligenceMode scheduler: %s", exc)

    fastapi_server = FastAPIControlServer(config, controller, storage, traders)
    fastapi_server.start()

    dashboard = None
    if config.web.enabled:
        dashboard = WebDashboardServer(config, storage, controller, traders)
        dashboard.start()

    received_signal: list[int | None] = [None]
    handle_stop = _create_stop_handler(stop_event, received_signal)

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    try:
        for trader in traders:
            trader.start()

        if news_advisor.enabled:
            news_advisor.start()

        while not stop_event.is_set() and any(_is_thread_alive(trader) for trader in traders):
            stop_event.wait(timeout=0.5)
    finally:
        _shutdown_runtime(
            stop_event=stop_event,
            controller=controller,
            dashboard=dashboard,
            fastapi_server=fastapi_server,
            traders=traders,
            news_advisor=news_advisor,
            instance_lock=instance_lock,
            received_signal=received_signal,
        )


if __name__ == "__main__":
    main()
