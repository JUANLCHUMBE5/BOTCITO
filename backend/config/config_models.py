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
    max_risk_usd_cap: float = 25.0
    min_position_multiplier: float = 1.0
    symbol_daily_loss_limit_usd: float = 0.0
    session_slow_score_bonus: float = 10.0
    session_slow_risk_factor: float = 1.0
    max_floating_drawdown_pct: float = 0.0
    structure_exit_enabled: float = 0.0
    market_breadth_enabled: float = 0.0
    breadth_counter_score_bonus: float = 15.0
    breadth_aligned_score_bonus: float = -5.0
    stagnant_exit_enabled: float = 0.0
    stagnant_exit_minutes: float = 45.0
    stagnant_exit_max_adverse_r: float = -0.3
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
class ManualBiasStrictShadowConfig:
    enabled: bool = False
    shadow_only: bool = True
    trace_db_path: str = "data/prospective_trace.db"
    max_trades_per_day: int = 1
    max_assets_per_day: int = 1
    min_displacement_atr_ratio: float = 0.45
    max_ob_age_bars: int = 20
    retest_tolerance_atr: float = 0.15
    rr_target: float = 2.0
    record_rejections: bool = True
    allowed_symbols: list[str] = field(default_factory=list)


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
    manual_bias_strict_shadow: ManualBiasStrictShadowConfig = field(
        default_factory=ManualBiasStrictShadowConfig
    )

__all__ = [
    "MT5_ORDER_MODES",
    "uses_mt5_orders",
    "TakeProfitLevelConfig",
    "StrategyConfig",
    "AccountConfig",
    "TelegramConfig",
    "NewsConfig",
    "WebConfig",
    "MT5Config",
    "DatabaseConfig",
    "ExperimentConfig",
    "MLFilterConfig",
    "LossLearningConfig",
    "GridConfig",
    "WhaleFlowConfig",
    "ManualBiasStrictShadowConfig",
    "AppConfig",
]
