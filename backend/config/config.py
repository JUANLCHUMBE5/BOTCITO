from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = lambda *args, **kwargs: None


MT5_ORDER_MODES = frozenset({"demo", "real"})


def uses_mt5_orders(trading_mode: str) -> bool:
    return str(trading_mode).strip().lower() in MT5_ORDER_MODES


@dataclass
class TakeProfitLevelConfig:
    target_pct: float
    close_ratio: float


@dataclass
class StrategyConfig:
    take_profit_pct: float
    stop_loss_pct: float
    volume_spike_factor: float
    momentum_threshold: float
    rsi_buy_min: float
    rsi_buy_max: float
    breakout_lookback: int
    max_candle_pct: float
    max_distance_from_ema20_pct: float
    min_atr_pct: float
    require_breakout: bool
    rebound_enabled: bool
    rebound_trend_strength_ratio: float
    rebound_rsi_min: float
    rebound_rsi_max: float
    rebound_volume_ratio_min: float
    rebound_min_atr_pct: float
    rebound_max_distance_from_ema20_pct: float
    rebound_macd_threshold: float
    rvol_override_threshold: float
    spread_limit_pct: float
    slippage_limit_pct: float
    trailing_activation_pct: float
    trailing_distance_pct: float
    trailing_profit_giveback_ratio: float
    support_break_min_profit_pct: float
    breakeven_trigger_pct: float
    breakeven_spread_multiplier: float
    breakeven_fee_sides: float
    breakeven_safety_buffer_pct: float
    atr_stop_loss_multiplier: float
    atr_take_profit_multiplier: float
    leverage_min: float
    leverage_mid: float
    leverage_max: float
    leverage_cap: float
    leverage_mid_score: float
    leverage_high_score: float
    maintenance_margin_pct: float
    pre_liquidation_buffer_pct: float
    circuit_breaker_daily_loss_pct: float
    circuit_breaker_daily_loss_usd: float
    max_simultaneous_positions: int
    open_fee_rate: float
    funding_fee_rate_per_4h: float
    god_candle_volume_multiplier: float
    take_profit_ladder: list[TakeProfitLevelConfig]
    second_position_min_score: float = 60.0
    second_position_requires_protected: bool = True
    third_position_min_score: float = 68.0
    third_position_requires_protected: bool = True
    correlation_guard_enabled: bool = True
    max_unprotected_per_bucket: int = 2
    high_vol_max_unprotected_per_bucket: int = 1
    high_vol_atr_ratio_threshold: float = 2.0
    min_entry_score: float = 0.0
    max_daily_entries: int = 0
    daily_profit_target_usd: float = 0.0
    daily_profit_lock_activation_usd: float = 0.0
    daily_profit_lock_retain_ratio: float = 0.0
    profit_lock_activation_usd: float = 0.0
    profit_lock_floor_usd: float = 0.0
    profit_lock_retain_ratio: float = 0.70
    profit_lock_r_multiple: float = 1.0
    breakeven_cost_multiplier: float = 3.0
    breakeven_r_multiple: float = 0.5
    profit_stagnation_ceiling_usd: float = 0.0
    profit_stagnation_minutes: float = 0.0
    profit_peak_improvement_usd: float = 0.0
    reentry_cooldown_minutes: float = 3.0
    loss_reentry_cooldown_minutes: float = 5.0
    max_risk_per_trade_pct: float = 0.01
    symbol_overrides: dict[str, dict[str, Any]] = field(default_factory=dict)

    def value_for_symbol(self, symbol: str, key: str, default: float) -> float:
        ov = self.symbol_overrides.get(symbol, {})
        if key in ov:
            return float(ov[key])
        return float(getattr(self, key, default))

    def bool_for_symbol(self, symbol: str, key: str, default: bool) -> bool:
        value = self.symbol_overrides.get(symbol, {}).get(key, default)
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on", "si", "sí"}
        return bool(value)

    def execution_enabled_for_symbol(self, symbol: str) -> bool:
        return bool(self.symbol_overrides.get(symbol, {}).get("execution_enabled", True))

    @staticmethod
    def _parse_utc_hours(raw: Any, key: str, symbol: str) -> list[int]:
        if raw is None:
            return []
        if not isinstance(raw, (list, tuple, set)):
            raise ValueError(f"{key} de {symbol} debe ser una lista de horas UTC (0-23).")
        hours: list[int] = []
        for item in raw:
            if isinstance(item, bool) or not isinstance(item, int) or not 0 <= item <= 23:
                raise ValueError(f"{key} de {symbol} debe contener enteros entre 0 y 23.")
            if item not in hours:
                hours.append(item)
        return hours

    def blocked_utc_hours_for_symbol(self, symbol: str) -> list[int]:
        raw = self.symbol_overrides.get(symbol, {}).get("blocked_utc_hours")
        return self._parse_utc_hours(raw, "blocked_utc_hours", symbol)

    def allowed_utc_hours_for_symbol(self, symbol: str) -> list[int]:
        raw = self.symbol_overrides.get(symbol, {}).get("allowed_utc_hours")
        return self._parse_utc_hours(raw, "allowed_utc_hours", symbol)


@dataclass
class AccountConfig:
    name: str
    trade_amount_usdt: float
    paper_balance_usdt: float
    enabled: bool = True


@dataclass
class TelegramConfig:
    enabled: bool
    bot_token: str
    chat_id: str
    notify_startup: bool = True
    notify_errors: bool = True
    notify_buys: bool = True
    notify_sells: bool = True
    notify_news_blocks: bool = True
    notify_status_summary: bool = True
    notify_circuit_breaker: bool = True
    status_interval_minutes: int = 30
    allow_commands: bool = True


@dataclass
class NewsConfig:
    enabled: bool
    provider: str
    api_key: str
    query: str
    language: str
    country: str
    check_interval_minutes: int
    max_headlines: int
    block_on_negative_news: bool
    negative_threshold: float
    notify_headlines: bool = True
    macro_shield_enabled: bool = True
    macro_pre_news_minutes: int = 15
    macro_post_news_minutes: int = 15


@dataclass
class WebConfig:
    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 8080
    access_token: str = ""
    api_enabled: bool = False
    api_port: int = 8081


@dataclass
class MT5Config:
    login: int
    password_env_var: str
    server: str
    terminal_path: str = ""
    password: str = ""
    enabled: bool = True
    trade_volume_lots: float = 0.0
    paper_fixed_lot_enabled: bool = False
    demo_risk_sized_lots: bool = False
    magic_number: int = 26082401
    managed_comment: str = "NEXUS"


@dataclass
class DatabaseConfig:
    engine: str = "postgres"  # "postgres" o "sqlite"
    host: str = "127.0.0.1"
    port: int = 5432
    database: str = "trading_bot"
    user: str = "postgres"
    password_env_var: str = "POSTGRES_PASSWORD"
    password: str = ""
    fallback_to_sqlite: bool = False


@dataclass
class ExperimentConfig:
    enabled: bool = False
    bypass_entry_filters: bool = True
    bypass_monetary_risk: bool = True
    bypass_cooldowns: bool = True
    confluence_enabled: bool = True
    require_htf_ltf_confirmation: bool = False
    minimum_confirmation_groups: int = 2
    minimum_body_atr_ratio: float = 0.30
    breakout_penetration_atr_ratio: float = 0.25
    minimum_volume_ratio: float = 1.05
    enabled_setups: list[str] = field(default_factory=lambda: [
        "ema_cross",
        "breakout",
        "pullback_rejection",
        "rsi_reversal",
        "macd_momentum",
        "trend_continuation",
        "mean_reversion",
        "candle_impulse",
        "swing_reversal",
        "liquidity_sweep_reversal",
    ])


@dataclass
class MLFilterConfig:
    enabled: bool = False
    paper_only: bool = True
    model_path: str = "data/models/entry_quality.joblib"
    report_path: str = "data/models/entry_quality_report.json"
    minimum_probability: float = 0.0
    fail_open: bool = True

@dataclass
class LossLearningConfig:
    enabled: bool = False
    paper_only: bool = True
    policy_path: str = "data/audit/loss_learning_policy.json"


@dataclass
class GridConfig:
    enabled: bool = True
    grid_levels: int = 6
    grid_spacing_atr_multiplier: float = 0.5
    grid_take_profit_pct: float = 0.003
    grid_range_atr_multiplier: float = 2.5
    grid_stop_loss_pct: float = 0.012
    grid_max_open_levels: int = 3
    min_range_quality: float = 40.0


@dataclass
class WhaleFlowConfig:
    enabled: bool = False
    paper_only: bool = True
    symbol_map: dict[str, str] = field(default_factory=lambda: {"BTCUSDTm": "BTCUSDT"})
    window_seconds: int = 30
    baseline_seconds: int = 300
    volume_multiple: float = 2.0
    min_aggressor_ratio: float = 0.70
    min_price_change_pct: float = 0.0003
    min_book_imbalance: float = 0.10
    large_trade_quote_usd: float = 25_000.0
    depth_refresh_seconds: float = 10.0
    max_data_age_seconds: float = 10.0


@dataclass
class AppConfig:
    exchange: str
    symbols: list[str]
    market_type: str
    margin_mode: str
    exchange_leverage: int
    display_currency: str
    quote_to_display_rate: float
    scalp_reference_profit_display: float
    analysis_timezone: str
    session_start_hour: int | None
    session_lookback_minutes: int
    neutral_probability_floor: float
    neutral_probability_ceiling: float
    small_timeframe_min_probability: float
    low_probability_no_trade_threshold: float
    low_probability_zone_threshold: float
    post_profit_cooldown_minutes: int
    post_loss_cooldown_minutes: int
    post_profit_min_pnl_usdt: float
    post_profit_min_pnl_pct: float
    high_score_cooldown_minutes: int
    high_score_threshold: float
    timeframe: str
    poll_interval_seconds: int
    trading_mode: str
    database_path: Path
    log_path: Path
    strategy: StrategyConfig
    accounts: List[AccountConfig]
    mt5: MT5Config
    telegram: TelegramConfig
    news: NewsConfig
    web: WebConfig = field(default_factory=WebConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    experiment: ExperimentConfig = field(default_factory=ExperimentConfig)
    ml_filter: MLFilterConfig = field(default_factory=MLFilterConfig)
    loss_learning: LossLearningConfig = field(default_factory=LossLearningConfig)
    grid: GridConfig = field(default_factory=GridConfig)
    strategy_mode: str = "hybrid_auto"
    default_capital_fraction: float = 0.01
    demo_capital_fraction: float = 0.01
    llm_auto_enabled: bool = False
    llm_auto_provider: str = "gemini"
    whale_flow: WhaleFlowConfig = field(default_factory=WhaleFlowConfig)


def _read_first_env(candidates: list[str], default: str = "") -> str:
    for candidate in candidates:
        value = os.getenv(candidate, "").strip()
        if value:
            return value
    return default


def load_config(config_path: str = "config/settings.json") -> AppConfig:
    load_dotenv()
    raw_path = Path(config_path)
    if not raw_path.exists():
        raise FileNotFoundError(
            f"No se encontró {raw_path}. Copia config/settings.example.json a config/settings.json."
        )

    with raw_path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)

    strategy_payload = payload["strategy"]
    ladder_payload = strategy_payload.get(
        "take_profit_ladder",
        [
            {"target_pct": 0.05, "close_ratio": 0.30},
            {"target_pct": 0.10, "close_ratio": 0.40},
        ],
    )
    strategy = StrategyConfig(
        max_risk_per_trade_pct=float(strategy_payload.get("max_risk_per_trade_pct", 0.01)),
        take_profit_pct=float(strategy_payload["take_profit_pct"]),
        stop_loss_pct=float(strategy_payload["stop_loss_pct"]),
        volume_spike_factor=float(strategy_payload["volume_spike_factor"]),
        momentum_threshold=float(strategy_payload["momentum_threshold"]),
        rsi_buy_min=float(strategy_payload["rsi_buy_min"]),
        rsi_buy_max=float(strategy_payload["rsi_buy_max"]),
        breakout_lookback=int(strategy_payload["breakout_lookback"]),
        max_candle_pct=float(strategy_payload["max_candle_pct"]),
        max_distance_from_ema20_pct=float(strategy_payload["max_distance_from_ema20_pct"]),
        min_atr_pct=float(strategy_payload["min_atr_pct"]),
        require_breakout=bool(strategy_payload["require_breakout"]),
        rebound_enabled=bool(strategy_payload.get("rebound_enabled", True)),
        rebound_trend_strength_ratio=float(strategy_payload.get("rebound_trend_strength_ratio", 0.997)),
        rebound_rsi_min=float(strategy_payload.get("rebound_rsi_min", 38.0)),
        rebound_rsi_max=float(strategy_payload.get("rebound_rsi_max", 58.0)),
        rebound_volume_ratio_min=float(strategy_payload.get("rebound_volume_ratio_min", 0.75)),
        rebound_min_atr_pct=float(strategy_payload.get("rebound_min_atr_pct", 0.00025)),
        rebound_max_distance_from_ema20_pct=float(strategy_payload.get("rebound_max_distance_from_ema20_pct", 0.012)),
        rebound_macd_threshold=float(strategy_payload.get("rebound_macd_threshold", -0.0006)),
        rvol_override_threshold=float(strategy_payload.get("rvol_override_threshold", 6.0)),
        spread_limit_pct=float(strategy_payload.get("spread_limit_pct", 0.002)),
        slippage_limit_pct=float(strategy_payload.get("slippage_limit_pct", 0.0025)),
        trailing_activation_pct=float(strategy_payload.get("trailing_activation_pct", 0.01)),
        trailing_distance_pct=float(strategy_payload.get("trailing_distance_pct", 0.006)),
        trailing_profit_giveback_ratio=float(strategy_payload.get("trailing_profit_giveback_ratio", 0.20)),
        support_break_min_profit_pct=float(strategy_payload.get("support_break_min_profit_pct", 0.004)),
        breakeven_trigger_pct=float(strategy_payload.get("breakeven_trigger_pct", 0.008)),
        breakeven_spread_multiplier=float(strategy_payload.get("breakeven_spread_multiplier", 1.25)),
        breakeven_fee_sides=float(strategy_payload.get("breakeven_fee_sides", 2.0)),
        breakeven_safety_buffer_pct=float(strategy_payload.get("breakeven_safety_buffer_pct", 0.00005)),
        atr_stop_loss_multiplier=float(strategy_payload.get("atr_stop_loss_multiplier", 1.8)),
        atr_take_profit_multiplier=float(strategy_payload.get("atr_take_profit_multiplier", 2.8)),
        leverage_min=float(strategy_payload.get("leverage_min", 1.0)),
        leverage_mid=float(strategy_payload.get("leverage_mid", 1.5)),
        leverage_max=float(strategy_payload.get("leverage_max", 3.0)),
        leverage_cap=float(strategy_payload.get("leverage_cap", 10.0)),
        leverage_mid_score=float(strategy_payload.get("leverage_mid_score", 75.0)),
        leverage_high_score=float(strategy_payload.get("leverage_high_score", 90.0)),
        maintenance_margin_pct=float(strategy_payload.get("maintenance_margin_pct", 0.10)),
        pre_liquidation_buffer_pct=float(strategy_payload.get("pre_liquidation_buffer_pct", 0.03)),
        circuit_breaker_daily_loss_pct=float(strategy_payload.get("circuit_breaker_daily_loss_pct", 0.05)),
        circuit_breaker_daily_loss_usd=float(strategy_payload.get("circuit_breaker_daily_loss_usd", 0.0)),
        max_simultaneous_positions=int(strategy_payload.get("max_simultaneous_positions", 1)),
        open_fee_rate=float(strategy_payload.get("open_fee_rate", 0.0002)),
        funding_fee_rate_per_4h=float(strategy_payload.get("funding_fee_rate_per_4h", 0.0001)),
        god_candle_volume_multiplier=float(strategy_payload.get("god_candle_volume_multiplier", 3.0)),
        take_profit_ladder=[
            TakeProfitLevelConfig(
                target_pct=float(item["target_pct"]),
                close_ratio=float(item["close_ratio"]),
            )
            for item in ladder_payload
        ],
        second_position_min_score=float(strategy_payload.get("second_position_min_score", 60.0)),
        second_position_requires_protected=bool(strategy_payload.get("second_position_requires_protected", True)),
        third_position_min_score=float(strategy_payload.get("third_position_min_score", 68.0)),
        third_position_requires_protected=bool(strategy_payload.get("third_position_requires_protected", True)),
        correlation_guard_enabled=bool(strategy_payload.get("correlation_guard_enabled", True)),
        max_unprotected_per_bucket=int(strategy_payload.get("max_unprotected_per_bucket", 2)),
        high_vol_max_unprotected_per_bucket=int(strategy_payload.get("high_vol_max_unprotected_per_bucket", 1)),
        high_vol_atr_ratio_threshold=float(strategy_payload.get("high_vol_atr_ratio_threshold", 2.0)),
        min_entry_score=float(strategy_payload.get("min_entry_score", 0.0)),
        max_daily_entries=int(
            strategy_payload.get("demo_max_daily_entries", strategy_payload.get("max_daily_entries", 0))
            if str(payload.get("trading_mode", "")).lower() == "demo"
            else strategy_payload.get("max_daily_entries", 0)
        ),
        daily_profit_target_usd=float(strategy_payload.get("daily_profit_target_usd", 0.0)),
        daily_profit_lock_activation_usd=float(strategy_payload.get("daily_profit_lock_activation_usd", 0.0)),
        daily_profit_lock_retain_ratio=float(strategy_payload.get("daily_profit_lock_retain_ratio", 0.0)),
        profit_lock_activation_usd=float(strategy_payload.get("profit_lock_activation_usd", 0.0)),
        profit_lock_floor_usd=float(strategy_payload.get("profit_lock_floor_usd", 0.0)),
        profit_lock_retain_ratio=float(strategy_payload.get("profit_lock_retain_ratio", 0.70)),
        profit_lock_r_multiple=float(strategy_payload.get("profit_lock_r_multiple", 1.0)),
        breakeven_cost_multiplier=float(strategy_payload.get("breakeven_cost_multiplier", 3.0)),
        breakeven_r_multiple=float(strategy_payload.get("breakeven_r_multiple", 0.5)),
        profit_stagnation_ceiling_usd=float(strategy_payload.get("profit_stagnation_ceiling_usd", 0.0)),
        profit_stagnation_minutes=float(strategy_payload.get("profit_stagnation_minutes", 0.0)),
        profit_peak_improvement_usd=float(strategy_payload.get("profit_peak_improvement_usd", 0.0)),
        reentry_cooldown_minutes=float(strategy_payload.get("reentry_cooldown_minutes", 3.0)),
        loss_reentry_cooldown_minutes=float(strategy_payload.get("loss_reentry_cooldown_minutes", 5.0)),
        symbol_overrides={
            str(symbol): dict(values)
            for symbol, values in strategy_payload.get("symbol_overrides", {}).items()
        },
    )
    accounts: List[AccountConfig] = []

    for account_payload in payload.get("accounts", []):
        account = AccountConfig(
            name=str(account_payload.get("name", "cuenta_mt5")),
            trade_amount_usdt=float(account_payload.get("trade_amount_usdt", 5.0)),
            paper_balance_usdt=float(account_payload.get("paper_balance_usdt", 1000.0)),
            enabled=bool(account_payload.get("enabled", True)),
        )
        accounts.append(account)

    database_path = Path(payload["database_path"])
    log_path = Path(payload["log_path"])
    database_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    return AppConfig(
        exchange=str(payload.get("exchange", "binance")).lower(),
        symbols=[str(s) for s in payload.get("symbols", [payload.get("symbol", "XRP/USDT:USDT")])],
        market_type=str(payload.get("market_type", "spot")).lower(),
        margin_mode=str(payload.get("margin_mode", "cross")).lower(),
        exchange_leverage=int(payload.get("exchange_leverage", 1)),
        display_currency=str(payload.get("display_currency", "S/")),
        quote_to_display_rate=float(payload.get("quote_to_display_rate", 3.8)),
        scalp_reference_profit_display=float(payload.get("scalp_reference_profit_display", 23.0)),
        analysis_timezone=str(payload.get("analysis_timezone", "America/Lima")),
        session_start_hour=(
            None
            if payload.get("session_start_hour") is None
            else int(payload.get("session_start_hour", 7))
        ),
        session_lookback_minutes=int(payload.get("session_lookback_minutes", 240)),
        neutral_probability_floor=float(payload.get("neutral_probability_floor", 45.0)),
        neutral_probability_ceiling=float(payload.get("neutral_probability_ceiling", 56.0)),
        small_timeframe_min_probability=float(payload.get("small_timeframe_min_probability", 55.0)),
        low_probability_no_trade_threshold=float(payload.get("low_probability_no_trade_threshold", 45.0)),
        low_probability_zone_threshold=float(payload.get("low_probability_zone_threshold", 45.0)),
        post_profit_cooldown_minutes=int(payload.get("post_profit_cooldown_minutes", 20)),
        post_loss_cooldown_minutes=int(payload.get("post_loss_cooldown_minutes", 30)),
        post_profit_min_pnl_usdt=float(payload.get("post_profit_min_pnl_usdt", 0.25)),
        post_profit_min_pnl_pct=float(payload.get("post_profit_min_pnl_pct", 3.0)),
        high_score_cooldown_minutes=int(payload.get("high_score_cooldown_minutes", 10)),
        high_score_threshold=float(payload.get("high_score_threshold", 90.0)),
        timeframe=payload["timeframe"],
        poll_interval_seconds=int(payload["poll_interval_seconds"]),
        trading_mode=payload["trading_mode"].lower(),
        database_path=database_path,
        log_path=log_path,
        strategy=strategy,
        accounts=[item for item in accounts if item.enabled],
        mt5=MT5Config(
            login=int(payload.get("mt5", {}).get("login", 0)),
            password_env_var=str(payload.get("mt5", {}).get("password_env_var", "EXNESS_MT5_PASSWORD")),
            server=str(payload.get("mt5", {}).get("server", "Exness-MT5Demo")),
            terminal_path=str(payload.get("mt5", {}).get("terminal_path", "")).strip(),
            password=_read_first_env([
                payload.get("mt5", {}).get("password_env_var", "EXNESS_MT5_PASSWORD"),
                "EXNESS_MT5_PASSWORD",
            ], default=str(payload.get("mt5", {}).get("password", ""))),
            enabled=bool(payload.get("mt5", {}).get("enabled", True)),
            trade_volume_lots=float(payload.get("mt5", {}).get("trade_volume_lots", 0.0)),
            paper_fixed_lot_enabled=bool(payload.get("mt5", {}).get("paper_fixed_lot_enabled", False)),
            demo_risk_sized_lots=bool(payload.get("mt5", {}).get("demo_risk_sized_lots", False)),
            magic_number=int(payload.get("mt5", {}).get("magic_number", 26082401)),
            managed_comment=str(payload.get("mt5", {}).get("managed_comment", "NEXUS")),
        ),
        telegram=TelegramConfig(
            enabled=bool(payload.get("telegram", {}).get("enabled", False)),
            bot_token=_read_first_env(["TELEGRAM_BOT_TOKEN", "TELEGRAM_TOKEN"]),
            chat_id=_read_first_env(["TELEGRAM_CHAT_ID", "CHAT_ID"]),
            notify_startup=bool(payload.get("telegram", {}).get("notify_startup", True)),
            notify_errors=bool(payload.get("telegram", {}).get("notify_errors", True)),
            notify_buys=bool(payload.get("telegram", {}).get("notify_buys", True)),
            notify_sells=bool(payload.get("telegram", {}).get("notify_sells", True)),
            notify_news_blocks=bool(payload.get("telegram", {}).get("notify_news_blocks", True)),
            notify_status_summary=bool(payload.get("telegram", {}).get("notify_status_summary", True)),
            notify_circuit_breaker=bool(payload.get("telegram", {}).get("notify_circuit_breaker", True)),
            status_interval_minutes=int(payload.get("telegram", {}).get("status_interval_minutes", 30)),
            allow_commands=bool(payload.get("telegram", {}).get("allow_commands", True)),
        ),
        news=NewsConfig(
            enabled=bool(payload.get("news", {}).get("enabled", False)),
            provider=str(payload.get("news", {}).get("provider", "gnews")).lower(),
            api_key=_read_first_env(["NEWS_API_KEY", "GNEWS_API_KEY", "NEWSAPI_API_KEY"]),
            query=str(payload.get("news", {}).get("query", "XRP OR Ripple OR crypto market")),
            language=str(payload.get("news", {}).get("language", "en")),
            country=str(payload.get("news", {}).get("country", "us")),
            check_interval_minutes=int(payload.get("news", {}).get("check_interval_minutes", 15)),
            max_headlines=int(payload.get("news", {}).get("max_headlines", 5)),
            block_on_negative_news=bool(payload.get("news", {}).get("block_on_negative_news", True)),
            negative_threshold=float(payload.get("news", {}).get("negative_threshold", -0.35)),
            notify_headlines=bool(payload.get("news", {}).get("notify_headlines", True)),
            macro_shield_enabled=bool(payload.get("news", {}).get("macro_shield_enabled", True)),
            macro_pre_news_minutes=int(payload.get("news", {}).get("macro_pre_news_minutes", 15)),
            macro_post_news_minutes=int(payload.get("news", {}).get("macro_post_news_minutes", 15)),
        ),
        web=WebConfig(
            enabled=bool(payload.get("web", {}).get("enabled", True)),
            host=str(payload.get("web", {}).get("host", "127.0.0.1")),
            port=int(payload.get("web", {}).get("port", 8080)),
            access_token=_read_first_env(
                ["WEB_DASHBOARD_TOKEN", "WEB_CONTROL_TOKEN"],
                default=str(payload.get("web", {}).get("access_token", "")),
            ),
            api_enabled=bool(payload.get("web", {}).get("api_enabled", False)),
            api_port=int(payload.get("web", {}).get("api_port", 8081)),
        ),
        database=DatabaseConfig(
            engine=str(payload.get("database", {}).get("engine", "postgres")).lower(),
            host=str(payload.get("database", {}).get("host", "127.0.0.1")),
            port=int(payload.get("database", {}).get("port", 5432)),
            database=str(payload.get("database", {}).get("database", "trading_bot")),
            user=str(payload.get("database", {}).get("user", "postgres")),
            password_env_var=str(payload.get("database", {}).get("password_env_var", "POSTGRES_PASSWORD")),
            password=_read_first_env([
                payload.get("database", {}).get("password_env_var", "POSTGRES_PASSWORD"),
                "POSTGRES_PASSWORD",
                "PGPASSWORD",
            ], default=str(payload.get("database", {}).get("password", ""))),
            fallback_to_sqlite=bool(payload.get("database", {}).get("fallback_to_sqlite", False)),
        ),
        experiment=ExperimentConfig(
            enabled=bool(payload.get("experiment", {}).get("enabled", False)),
            bypass_entry_filters=bool(payload.get("experiment", {}).get("bypass_entry_filters", True)),
            bypass_monetary_risk=bool(payload.get("experiment", {}).get("bypass_monetary_risk", True)),
            bypass_cooldowns=bool(payload.get("experiment", {}).get("bypass_cooldowns", True)),
            confluence_enabled=bool(payload.get("experiment", {}).get("confluence_enabled", True)),
            require_htf_ltf_confirmation=bool(
                payload.get("experiment", {}).get("require_htf_ltf_confirmation", False)
            ),
            minimum_confirmation_groups=int(payload.get("experiment", {}).get("minimum_confirmation_groups", 2)),
            minimum_body_atr_ratio=float(payload.get("experiment", {}).get("minimum_body_atr_ratio", 0.30)),
            breakout_penetration_atr_ratio=float(payload.get("experiment", {}).get("breakout_penetration_atr_ratio", 0.25)),
            minimum_volume_ratio=float(payload.get("experiment", {}).get("minimum_volume_ratio", 1.05)),
            enabled_setups=[
                str(item)
                for item in payload.get("experiment", {}).get(
                    "enabled_setups",
                    ExperimentConfig().enabled_setups,
                )
            ],
        ),
        ml_filter=MLFilterConfig(
            enabled=bool(payload.get("ml_filter", {}).get("enabled", False)),
            paper_only=bool(payload.get("ml_filter", {}).get("paper_only", True)),
            model_path=str(payload.get("ml_filter", {}).get("model_path", "data/models/entry_quality.joblib")),
            report_path=str(payload.get("ml_filter", {}).get("report_path", "data/models/entry_quality_report.json")),
            minimum_probability=float(payload.get("ml_filter", {}).get("minimum_probability", 0.0)),
            fail_open=bool(payload.get("ml_filter", {}).get("fail_open", True)),
        ),
        loss_learning=LossLearningConfig(
            enabled=bool(payload.get("loss_learning", {}).get("enabled", False)),
            paper_only=bool(payload.get("loss_learning", {}).get("paper_only", True)),
            policy_path=str(payload.get("loss_learning", {}).get("policy_path", "data/audit/loss_learning_policy.json")),
        ),
        grid=GridConfig(
            enabled=bool(payload.get("grid", {}).get("enabled", True)),
            grid_levels=int(payload.get("grid", {}).get("grid_levels", 6)),
            grid_spacing_atr_multiplier=float(payload.get("grid", {}).get("grid_spacing_atr_multiplier", 0.5)),
            grid_take_profit_pct=float(payload.get("grid", {}).get("grid_take_profit_pct", 0.003)),
            grid_range_atr_multiplier=float(payload.get("grid", {}).get("grid_range_atr_multiplier", 2.5)),
            grid_stop_loss_pct=float(payload.get("grid", {}).get("grid_stop_loss_pct", 0.012)),
            grid_max_open_levels=int(payload.get("grid", {}).get("grid_max_open_levels", 3)),
            min_range_quality=float(payload.get("grid", {}).get("min_range_quality", 40.0)),
        ),
        strategy_mode=str(payload.get("strategy_mode", "hybrid_auto")).lower(),
        default_capital_fraction=float(payload.get("default_capital_fraction", 0.01)),
        demo_capital_fraction=float(payload.get("demo_capital_fraction", 0.01)),
        llm_auto_enabled=bool(payload.get("llm_auto_enabled", False)),
        llm_auto_provider=str(payload.get("llm_auto_provider", "gemini")),
        whale_flow=WhaleFlowConfig(
            enabled=bool(payload.get("whale_flow", {}).get("enabled", False)),
            paper_only=bool(payload.get("whale_flow", {}).get("paper_only", True)),
            symbol_map={
                str(local_symbol): str(feed_symbol).upper()
                for local_symbol, feed_symbol in payload.get("whale_flow", {}).get(
                    "symbol_map", {"BTCUSDTm": "BTCUSDT"}
                ).items()
            },
            window_seconds=int(payload.get("whale_flow", {}).get("window_seconds", 30)),
            baseline_seconds=int(payload.get("whale_flow", {}).get("baseline_seconds", 300)),
            volume_multiple=float(payload.get("whale_flow", {}).get("volume_multiple", 2.0)),
            min_aggressor_ratio=float(payload.get("whale_flow", {}).get("min_aggressor_ratio", 0.70)),
            min_price_change_pct=float(payload.get("whale_flow", {}).get("min_price_change_pct", 0.0003)),
            min_book_imbalance=float(payload.get("whale_flow", {}).get("min_book_imbalance", 0.10)),
            large_trade_quote_usd=float(payload.get("whale_flow", {}).get("large_trade_quote_usd", 25_000.0)),
            depth_refresh_seconds=float(payload.get("whale_flow", {}).get("depth_refresh_seconds", 10.0)),
            max_data_age_seconds=float(payload.get("whale_flow", {}).get("max_data_age_seconds", 10.0)),
        ),
    )


def validate_config(config: AppConfig) -> None:
    if config.exchange != "exness":
        raise ValueError("Esta versión sólo soporta exchange='exness' mediante MetaTrader 5.")
    if config.trading_mode not in {"paper", "demo", "real"}:
        raise ValueError("trading_mode debe ser 'paper', 'demo' o 'real'.")
    if config.whale_flow.enabled and config.whale_flow.paper_only and config.trading_mode == "real":
        raise ValueError("whale_flow solo puede habilitarse en modo paper.")
    if config.whale_flow.window_seconds < 5 or config.whale_flow.baseline_seconds < config.whale_flow.window_seconds * 3:
        raise ValueError("whale_flow requiere ventana >= 5s y línea base de al menos 3 ventanas.")
    if config.whale_flow.volume_multiple <= 0:
        raise ValueError("whale_flow.volume_multiple debe ser positivo.")
    if not 0.5 < config.whale_flow.min_aggressor_ratio <= 1:
        raise ValueError("whale_flow.min_aggressor_ratio debe estar entre 0.5 y 1.")
    if not 0 <= config.whale_flow.min_book_imbalance < 1:
        raise ValueError("whale_flow.min_book_imbalance debe estar entre 0 y 1.")
    if not 0 <= config.whale_flow.min_price_change_pct < 1:
        raise ValueError("whale_flow.min_price_change_pct debe estar entre 0 y 1.")
    if config.whale_flow.large_trade_quote_usd <= 0:
        raise ValueError("whale_flow.large_trade_quote_usd debe ser positivo.")
    if config.whale_flow.depth_refresh_seconds < 1 or config.whale_flow.max_data_age_seconds < 1:
        raise ValueError("Los intervalos de whale_flow deben ser de al menos un segundo.")
    if any(not symbol.strip() or not feed_symbol.strip() for symbol, feed_symbol in config.whale_flow.symbol_map.items()):
        raise ValueError("whale_flow.symbol_map no puede contener símbolos vacíos.")
    if config.strategy_mode not in {"scalper_smc", "adaptive_grid", "hybrid_auto", "conservative", "zone_bos_retest"}:
        raise ValueError("strategy_mode debe ser 'scalper_smc', 'adaptive_grid', 'hybrid_auto', 'conservative' o 'zone_bos_retest'.")
    if config.experiment.enabled and config.trading_mode != "paper":
        raise ValueError("experiment.enabled sólo puede usarse con trading_mode='paper'.")
    if config.ml_filter.enabled and config.ml_filter.paper_only and config.trading_mode == "real":
        raise ValueError("ml_filter solo puede usarse en modo paper con esta configuracion.")
    if not 0 <= config.ml_filter.minimum_probability <= 1:
        raise ValueError("ml_filter.minimum_probability debe estar entre 0 y 1.")
    if config.experiment.enabled and not config.experiment.enabled_setups:
        raise ValueError("experiment.enabled_setups no puede estar vacío.")
    if config.experiment.enabled:
        try:
            from backend.signals.experiment import EXPERIMENT_SETUPS
        except ImportError:
            from bot.experiment import EXPERIMENT_SETUPS

        unknown_setups = set(config.experiment.enabled_setups) - EXPERIMENT_SETUPS
        if unknown_setups:
            raise ValueError(
                f"Setups experimentales desconocidos: {', '.join(sorted(unknown_setups))}."
            )
        if not 1 <= config.experiment.minimum_confirmation_groups <= 4:
            raise ValueError("experiment.minimum_confirmation_groups debe estar entre 1 y 4.")
        if not 0 < config.experiment.minimum_body_atr_ratio <= 2:
            raise ValueError("experiment.minimum_body_atr_ratio debe estar entre 0 y 2.")
        if not 0 < config.experiment.breakout_penetration_atr_ratio <= 2:
            raise ValueError("experiment.breakout_penetration_atr_ratio debe estar entre 0 y 2.")
        if config.experiment.minimum_volume_ratio < 0:
            raise ValueError("experiment.minimum_volume_ratio no puede ser negativo.")
    if not config.accounts:
        raise ValueError("No hay cuentas habilitadas.")
    if config.exchange == "exness" and len(config.accounts) != 1:
        raise ValueError(
            "MetaTrader5 usa una sesión global por terminal; configura exactamente una cuenta."
        )
    if config.exchange == "exness" and not config.mt5.enabled:
        raise ValueError("mt5.enabled debe estar activo para usar Exness.")
    if not config.symbols:
        raise ValueError("No hay símbolos configurados.")
    if len(set(config.symbols)) != len(config.symbols):
        raise ValueError("Hay símbolos duplicados en la configuración.")
    if not 1 <= config.web.port <= 65535:
        raise ValueError("El puerto web debe estar entre 1 y 65535.")
    if config.strategy.max_simultaneous_positions < 1:
        raise ValueError("max_simultaneous_positions debe ser al menos 1.")
    if not 1 <= config.strategy.high_vol_max_unprotected_per_bucket <= config.strategy.max_unprotected_per_bucket:
        raise ValueError("Los límites de exposición deben ser positivos y el de alta volatilidad no puede ser mayor.")
    if not 0 < config.strategy.high_vol_atr_ratio_threshold < float("inf"):
        raise ValueError("high_vol_atr_ratio_threshold debe ser positivo y finito.")
    if not 0 <= config.strategy.second_position_min_score <= 100:
        raise ValueError("second_position_min_score debe estar entre 0 y 100.")
    if not 0 <= config.strategy.third_position_min_score <= 100:
        raise ValueError("third_position_min_score debe estar entre 0 y 100.")
    if config.strategy.third_position_min_score < config.strategy.second_position_min_score:
        raise ValueError("third_position_min_score no puede ser menor que second_position_min_score.")
    if not 0 <= config.strategy.min_entry_score <= 100:
        raise ValueError("min_entry_score debe estar entre 0 y 100.")
    if config.strategy.max_daily_entries < 0:
        raise ValueError("max_daily_entries no puede ser negativo.")
    if config.strategy.daily_profit_target_usd < 0:
        raise ValueError("daily_profit_target_usd no puede ser negativo.")
    if config.strategy.daily_profit_lock_activation_usd < 0:
        raise ValueError("daily_profit_lock_activation_usd no puede ser negativo.")
    if not 0 <= config.strategy.daily_profit_lock_retain_ratio <= 1:
        raise ValueError("daily_profit_lock_retain_ratio debe estar entre 0 y 1.")
    for key in (
        "profit_lock_activation_usd",
        "profit_lock_floor_usd",
        "profit_stagnation_ceiling_usd",
        "profit_stagnation_minutes",
        "profit_peak_improvement_usd",
    ):
        if float(getattr(config.strategy, key)) < 0:
            raise ValueError(f"{key} no puede ser negativo.")
    if (
        config.strategy.profit_lock_activation_usd > 0
        and config.strategy.profit_lock_floor_usd >= config.strategy.profit_lock_activation_usd
    ):
        raise ValueError("profit_lock_floor_usd debe ser menor que profit_lock_activation_usd.")
    if (
        config.strategy.profit_stagnation_ceiling_usd > 0
        and config.strategy.profit_stagnation_ceiling_usd < config.strategy.profit_lock_activation_usd
    ):
        raise ValueError("profit_stagnation_ceiling_usd no puede ser menor que la activacion.")
    if not 0.001 <= config.default_capital_fraction <= 0.50:
        raise ValueError("default_capital_fraction debe estar entre 0.001 y 0.50.")
    if not 0.001 <= config.demo_capital_fraction <= 0.50:
        raise ValueError("demo_capital_fraction debe estar entre 0.001 y 0.50.")
    if config.llm_auto_provider not in {"gemini", "groq"}:
        raise ValueError("llm_auto_provider debe ser gemini o groq.")
    if config.mt5.trade_volume_lots < 0:
        raise ValueError("mt5.trade_volume_lots no puede ser negativo.")
    if config.mt5.paper_fixed_lot_enabled and config.trading_mode != "paper":
        raise ValueError("mt5.paper_fixed_lot_enabled solo puede usarse en modo paper.")
    if config.mt5.magic_number <= 0:
        raise ValueError("mt5.magic_number debe ser positivo.")
    if not config.mt5.managed_comment.strip():
        raise ValueError("mt5.managed_comment no puede estar vacío.")
    if not 0 < config.strategy.stop_loss_pct < 1:
        raise ValueError("stop_loss_pct debe estar entre 0 y 1.")
    allowed_overrides = {
        "trade_volume_lots", "min_trade_volume_lots", "max_trade_volume_lots", "max_initial_loss_usd", "fixed_stop_loss_pct", "take_profit_pct", "max_risk_per_trade_pct",
        "paper_max_trade_risk_usd", "demo_fixed_lot_enabled",
        "breakeven_trigger_pct", "trailing_activation_pct", "trailing_distance_pct", "open_fee_rate",
        "execution_enabled", "analysis_enabled", "max_unprotected_hold_minutes", "structure_exit_enabled", "reentry_cooldown_minutes",
        "loss_reentry_cooldown_minutes", "profit_lock_activation_usd",
        "profit_lock_floor_usd", "profit_stagnation_ceiling_usd",
        "profit_stagnation_minutes", "profit_peak_improvement_usd",
        "second_position_min_score", "second_position_requires_protected",
        "portfolio_priority_bonus", "exceptional_m1_body_atr_ratio",
        "exceptional_m1_volume_ratio", "exceptional_m1_requires_both_higher_timeframes",
        "min_entry_score", "blocked_utc_hours", "allowed_utc_hours",
    }
    for symbol, overrides in config.strategy.symbol_overrides.items():
        unknown = set(overrides) - allowed_overrides
        if unknown:
            raise ValueError(f"Overrides desconocidos para {symbol}: {', '.join(sorted(unknown))}.")
        for hour_key in ("blocked_utc_hours", "allowed_utc_hours"):
            if hour_key in overrides and overrides[hour_key] is not None:
                StrategyConfig._parse_utc_hours(overrides[hour_key], hour_key, symbol)
        if "structure_exit_enabled" in overrides and not isinstance(overrides["structure_exit_enabled"], bool):
            raise ValueError(f"structure_exit_enabled de {symbol} debe ser booleano.")
        if overrides.get("structure_exit_enabled", False) and config.timeframe != "1m":
            raise ValueError(f"La salida estructural de {symbol} requiere timeframe 1m.")
        demo_fixed_lot = overrides.get("demo_fixed_lot_enabled", False)
        if not isinstance(demo_fixed_lot, bool):
            raise ValueError(f"demo_fixed_lot_enabled de {symbol} debe ser booleano.")
        if demo_fixed_lot and not float(overrides.get("trade_volume_lots", 0.0)) > 0:
            raise ValueError(f"demo_fixed_lot_enabled de {symbol} requiere trade_volume_lots positivo.")
        if float(overrides.get("trade_volume_lots", 0.0)) < 0:
            raise ValueError(f"trade_volume_lots de {symbol} no puede ser negativo.")
        if float(overrides.get("max_initial_loss_usd", 0.0)) < 0:
            raise ValueError(f"max_initial_loss_usd de {symbol} no puede ser negativo.")
        paper_risk_cap = float(overrides.get("paper_max_trade_risk_usd", 0.0))
        if paper_risk_cap < 0:
            raise ValueError(f"paper_max_trade_risk_usd de {symbol} no puede ser negativo.")
        if paper_risk_cap > 0 and config.trading_mode != "paper":
            raise ValueError(
                f"paper_max_trade_risk_usd de {symbol} solo puede usarse en modo paper."
            )
        for key in ("fixed_stop_loss_pct", "breakeven_trigger_pct", "trailing_activation_pct", "trailing_distance_pct"):
            if key in overrides and not 0 < float(overrides[key]) < 1:
                raise ValueError(f"{key} de {symbol} debe estar entre 0 y 1.")
        if "take_profit_pct" in overrides and not 0 <= float(overrides["take_profit_pct"]) < 1:
            raise ValueError(f"take_profit_pct de {symbol} debe estar entre 0 y 1.")
        if float(overrides.get("open_fee_rate", 0.0)) < 0:
            raise ValueError(f"open_fee_rate de {symbol} no puede ser negativo.")
        if float(overrides.get("max_unprotected_hold_minutes", 0.0)) < 0:
            raise ValueError(f"max_unprotected_hold_minutes de {symbol} no puede ser negativo.")
        if float(overrides.get("reentry_cooldown_minutes", 0.0)) < 0:
            raise ValueError(f"reentry_cooldown_minutes de {symbol} no puede ser negativo.")
        if float(overrides.get("loss_reentry_cooldown_minutes", 0.0)) < 0:
            raise ValueError(f"loss_reentry_cooldown_minutes de {symbol} no puede ser negativo.")
        for key in (
            "profit_lock_activation_usd", "profit_lock_floor_usd",
            "profit_stagnation_ceiling_usd", "profit_stagnation_minutes",
            "profit_peak_improvement_usd",
        ):
            if float(overrides.get(key, 0.0)) < 0:
                raise ValueError(f"{key} de {symbol} no puede ser negativo.")
    if not 0 <= config.strategy.take_profit_pct < 1:
        raise ValueError("take_profit_pct debe estar entre 0 (desactivado) y 1.")
    if config.strategy.breakeven_spread_multiplier < 1:
        raise ValueError("breakeven_spread_multiplier debe ser al menos 1.")
    if config.strategy.breakeven_fee_sides < 0:
        raise ValueError("breakeven_fee_sides no puede ser negativo.")
    if not 0 <= config.strategy.breakeven_safety_buffer_pct < 1:
        raise ValueError("breakeven_safety_buffer_pct debe estar entre 0 y 1.")
    ladder = config.strategy.take_profit_ladder
    if any(level.target_pct <= 0 or level.close_ratio <= 0 for level in ladder):
        raise ValueError("Los niveles de take-profit deben ser positivos.")
    if any(a.target_pct >= b.target_pct for a, b in zip(ladder, ladder[1:])):
        raise ValueError("Los objetivos de take-profit deben estar en orden ascendente.")
    if sum(level.close_ratio for level in ladder) > 1.000001:
        raise ValueError("La suma de close_ratio del take-profit no puede superar 1.0.")
    if config.trading_mode == "paper" and any(a.paper_balance_usdt <= 0 for a in config.accounts):
        raise ValueError("Cada cuenta paper debe tener un balance inicial positivo.")
    if any(a.trade_amount_usdt <= 0 for a in config.accounts):
        raise ValueError("trade_amount_usdt debe ser positivo para cada cuenta.")
    if config.exchange == "exness" and uses_mt5_orders(config.trading_mode):
        if not config.mt5.enabled:
            raise ValueError("Los modos demo/real MT5 requieren que mt5.enabled esté activo.")
        if config.trading_mode == "demo" and (config.mt5.login <= 0 or not config.mt5.terminal_path):
            raise ValueError("Modo demo MT5 requiere login y terminal_path explícitos.")
    if config.web.enabled and config.web.host not in {"127.0.0.1", "localhost", "::1"} and not config.web.access_token:
        raise ValueError(
            "WEB_DASHBOARD_TOKEN es obligatorio cuando el dashboard escucha fuera de localhost."
        )
