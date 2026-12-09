from types import SimpleNamespace

from backend.execution import exchange_client
from backend.execution.exchange_client import ExchangeClient


class FakeMT5:
    ACCOUNT_TRADE_MODE_DEMO = 0

    def __init__(self, *, initialized=True, account=None):
        self.initialized = initialized
        self.account = account
        self.initialize_calls = []
        self.account_info_calls = 0

    def initialize(self, *args, **kwargs):
        self.initialize_calls.append((args, kwargs))
        return self.initialized

    def last_error(self):
        return (-6, "Terminal: Authorization failed")

    def account_info(self):
        self.account_info_calls += 1
        return self.account


def _app_config(terminal_path: str):
    return SimpleNamespace(
        mt5=SimpleNamespace(
            login=198947783,
            server="Exness-MT5Trial11",
            terminal_path=terminal_path,
            password="deliberately-not-forwarded",
            password_env_var="EXNESS_MT5_PASSWORD",
        ),
        trading_mode="paper",
    )


def test_mt5_attaches_to_configured_terminal_without_reauthenticating(tmp_path, monkeypatch):
    terminal = tmp_path / "terminal64.exe"
    terminal.write_bytes(b"test fixture")
    fake = FakeMT5(
        account=SimpleNamespace(login=198947783, server="Exness-MT5Trial11")
    )
    monkeypatch.setattr(exchange_client, "mt5", fake)

    client = ExchangeClient(_app_config(str(terminal)), SimpleNamespace())

    assert client.is_ready is True
    assert fake.initialize_calls == [((str(terminal),), {"timeout": 15000})]
    assert fake.account_info_calls == 1


def test_mt5_does_not_fall_back_to_another_terminal_when_configured_path_fails(monkeypatch):
    fake = FakeMT5(initialized=False)
    monkeypatch.setattr(exchange_client, "mt5", fake)

    client = ExchangeClient(
        _app_config(r"C:\Program Files\MetaTrader 5 EXNESS\terminal64.exe"),
        SimpleNamespace(),
    )

    assert client.is_ready is False
    assert fake.initialize_calls == [
        ((r"C:\Program Files\MetaTrader 5 EXNESS\terminal64.exe",), {"timeout": 15000})
    ]
    assert fake.account_info_calls == 0


def test_demo_mode_requires_a_demo_account(monkeypatch, tmp_path):
    terminal = tmp_path / "terminal64.exe"
    terminal.write_bytes(b"test fixture")
    fake = FakeMT5(
        account=SimpleNamespace(
            login=198947783,
            server="Exness-MT5Trial11",
            trade_allowed=True,
            trade_mode=FakeMT5.ACCOUNT_TRADE_MODE_DEMO,
        )
    )
    monkeypatch.setattr(exchange_client, "mt5", fake)
    config = _app_config(str(terminal))
    config.trading_mode = "demo"

    client = ExchangeClient(config, SimpleNamespace())

    assert client.is_ready is True


def test_demo_mode_rejects_a_non_demo_account(monkeypatch, tmp_path):
    terminal = tmp_path / "terminal64.exe"
    terminal.write_bytes(b"test fixture")
    fake = FakeMT5(
        account=SimpleNamespace(
            login=198947783,
            server="Exness-MT5Trial11",
            trade_allowed=True,
            trade_mode=2,
        )
    )
    monkeypatch.setattr(exchange_client, "mt5", fake)
    config = _app_config(str(terminal))
    config.trading_mode = "demo"

    client = ExchangeClient(config, SimpleNamespace())

    assert client.is_ready is False
