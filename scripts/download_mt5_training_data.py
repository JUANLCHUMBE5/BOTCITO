from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import MetaTrader5 as mt5
import pandas as pd

# Allow direct execution from the repository root on Windows.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.config import load_config


def download_symbol(symbol: str, count: int, output_dir: Path) -> dict[str, object]:
    if not mt5.symbol_select(symbol, True):
        raise RuntimeError(f"MT5 no pudo seleccionar {symbol}: {mt5.last_error()}")
    rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M1, 1, count)
    if rates is None or len(rates) < 1_000:
        raise RuntimeError(f"Historia insuficiente para {symbol}: {mt5.last_error()}")
    spec = mt5.symbol_info(symbol)
    point = float(spec.point if spec is not None else 0.0)
    frame = pd.DataFrame(rates)
    frame["timestamp"] = pd.to_datetime(frame.pop("time"), unit="s", utc=True)
    frame["volume"] = frame["tick_volume"].astype(float)
    frame["spread_pct"] = (
        frame["spread"].astype(float) * point / frame["close"].replace(0, pd.NA)
    ).fillna(0.0)
    columns = [
        "timestamp", "open", "high", "low", "close", "volume",
        "tick_volume", "spread", "spread_pct", "real_volume",
    ]
    path = output_dir / f"{symbol}_M1.csv.gz"
    frame[columns].to_csv(path, index=False, compression="gzip")
    return {
        "symbol": symbol,
        "rows": int(len(frame)),
        "first_utc": frame["timestamp"].iloc[0].isoformat(),
        "last_utc": frame["timestamp"].iloc[-1].isoformat(),
        "path": str(path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Descarga M1 del terminal MT5 conectado")
    parser.add_argument("--config", default="config/settings.json")
    parser.add_argument("--count", type=int, default=99_999)
    parser.add_argument("--output", default="data/training/raw")
    args = parser.parse_args()
    config = load_config(args.config)
    symbols = [s for s in config.symbols if config.strategy.execution_enabled_for_symbol(s)]
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    if not mt5.initialize():
        raise RuntimeError(f"No se pudo iniciar MT5: {mt5.last_error()}")
    try:
        account = mt5.account_info()
        if account is None or int(account.login) != int(config.mt5.login):
            if not mt5.login(config.mt5.login, password=config.mt5.password, server=config.mt5.server):
                raise RuntimeError(f"No se pudo validar la cuenta MT5: {mt5.last_error()}")
        manifest = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "source": "MetaTrader5 broker history",
            "server": config.mt5.server,
            "timeframe": "M1",
            "datasets": [download_symbol(symbol, args.count, output_dir) for symbol in symbols],
        }
        manifest_path = output_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(json.dumps(manifest, indent=2))
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()
