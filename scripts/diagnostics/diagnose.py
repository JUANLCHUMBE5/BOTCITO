import os
import subprocess
import sys

# Auto-delegar a .venv si el intérprete actual no tiene MetaTrader5 instalado
_venv_python = os.path.join(os.path.dirname(__file__), ".venv", "Scripts", "python.exe")
if os.path.exists(_venv_python) and os.path.abspath(sys.executable).lower() != os.path.abspath(_venv_python).lower():
    try:
        import MetaTrader5
    except ImportError:
        sys.exit(subprocess.call([_venv_python] + sys.argv))

from dotenv import load_dotenv

from backend.config import load_config, validate_config
from backend.execution import ExchangeClient
from backend.signals import detect_experiment_signals
from backend.signals.indicators import add_indicators, build_dataframe


def main() -> None:
    load_dotenv(dotenv_path=".env")
    config = load_config()
    validate_config(config)
    account = config.accounts[0]
    client = ExchangeClient(config, account)
    try:
        client.ensure_ready()
        balance = client.fetch_balance()["USD"]
        leverage = client.get_account_leverage()
        risk_balance = (
            account.paper_balance_usdt
            if config.trading_mode == "paper"
            else float(balance["free"])
        )
        risk_budget = min(account.trade_amount_usdt, risk_balance * 0.01)

        print("DIAGNÓSTICO XRP TRADING BOT (sólo lectura)")
        print(f"Modo: {config.trading_mode} | DB: {config.database.engine}")
        print(
            "Laboratorio rompe reglas: "
            f"{'ACTIVO (sólo paper)' if config.experiment.enabled else 'desactivado'}"
        )
        print(
            f"MT5: conectado | balance={balance['total']:.2f} USD "
            f"| libre={balance['free']:.2f} USD | apalancamiento=1:{leverage:.0f}"
        )
        print(f"Presupuesto normal de riesgo al 1%: {risk_budget:.4f} USD")

        for symbol in config.symbols:
            ticker = client.fetch_ticker(symbol)
            spec = client.get_symbol_spec(symbol)
            bars = client.fetch_ohlcv(symbol, config.timeframe, limit=220)
            ask = float(ticker["ask"])
            bid = float(ticker["bid"])
            spread_pct = (ask - bid) / ask if ask > 0 else 0.0
            stop_pct = config.strategy.value_for_symbol(
                symbol,
                "fixed_stop_loss_pct",
                config.strategy.stop_loss_pct,
            )
            stop_distance = ask * stop_pct
            configured_lots = config.strategy.value_for_symbol(
                symbol,
                "trade_volume_lots",
                config.mt5.trade_volume_lots,
            ) or float(spec["volume_min"])
            quantity = client.normalize_amount(symbol, configured_lots)
            quantity = max(quantity, float(spec["volume_min"]))
            raw_position_risk = (
                stop_distance
                * float(spec["contract_size"])
                * quantity
            )
            max_initial_loss = config.strategy.value_for_symbol(
                symbol,
                "max_initial_loss_usd",
                0.0,
            )
            position_risk = (
                min(raw_position_risk, max_initial_loss)
                if max_initial_loss > 0
                else raw_position_risk
            )
            margin = client.calculate_margin(symbol, "LONG", quantity, ask)
            fee = quantity * float(spec["contract_size"]) * ask * config.strategy.open_fee_rate
            risk_overridden = bool(
                config.experiment.enabled
                and config.experiment.bypass_monetary_risk
                and config.trading_mode == "paper"
            )
            market_ok, market_reason = client.validate_symbol_market(symbol)
            execution_enabled = config.strategy.execution_enabled_for_symbol(symbol)
            eligible = (
                execution_enabled
                and len(bars) > 0
                and market_ok
                and spread_pct <= config.strategy.spread_limit_pct
                and margin + fee <= risk_balance * 0.95
                and (position_risk <= risk_budget or risk_overridden)
            )

            experiment_setups: list[str] = []
            if config.experiment.enabled and len(bars) >= 50:
                frame = add_indicators(build_dataframe(bars))
                experiment_setups = [
                    signal.setup
                    for signal in detect_experiment_signals(
                        frame,
                        frame.iloc[-1],
                        {},
                        config.experiment.enabled_setups,
                    )
                ]

            print(
                f"{symbol}: velas={len(bars)} spread={spread_pct:.4%} "
                f"lote={quantity:g} riesgo_SL~{position_risk:.4f} USD "
                f"margen+fee~{margin + fee:.4f} USD "
                f"elegible={'sí' if eligible else 'no'}"
            )
            if not market_ok:
                print(f"  bloqueo mercado: {market_reason}")
            if max_initial_loss > 0 and raw_position_risk > max_initial_loss:
                print(
                    f"  SL monetario limitado desde {raw_position_risk:.4f} "
                    f"a {max_initial_loss:.4f} USD"
                )
            if execution_enabled and position_risk > risk_budget and risk_overridden:
                print("  riesgo monetario omitido exclusivamente por experiment.enabled en paper")
            if experiment_setups:
                print(f"  señales experimentales actuales: {', '.join(experiment_setups)}")
    finally:
        client.close()


if __name__ == "__main__":
    main()
