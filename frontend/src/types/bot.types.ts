export type TradingMode = 'paper' | 'real';
export type BotProfile = 'conservador' | 'agresivo';
export type StrategyMode = 'scalper_smc' | 'adaptive_grid' | 'hybrid_auto' | 'conservative';

export interface BotStatus {
  exchange: string;
  mode: TradingMode;
  paused: boolean;
  profile: BotProfile;
  strategy_mode?: StrategyMode;
  capital_fraction: number;
  history_weight: number;
  symbols: string[];
  total_balance: number;
  total_equity: number;
  today_pnl: number;
  today_trades_count: number;
  wins_count?: number;
  losses_count?: number;
  win_rate: number;
  display_currency: string;
  quote_rate: number;
  open_positions: OpenPosition[];
  experiment_mode?: boolean;
  experiment_setups?: string[];
  mt5_connected?: boolean;
  last_tick_age_seconds?: number;
}

export interface OpenPosition {
  account?: string;
  symbol: string;
  side: 'LONG' | 'SHORT';
  quantity: number;
  entry_price: number;
  current_price: number;
  bid?: number | null;
  ask?: number | null;
  spread?: number | null;
  tick_timestamp_ms?: number | null;
  tick_age_seconds?: number | null;
  margin_used?: number;
  leverage?: number;
  account_leverage?: number;
  sl: number | null;
  tp: number | null;
  trailing_sl?: number | null;
  pnl: number;
  pnl_pct: number;
  opened_at?: string;
  setup_name?: string;
  entry_reason?: string;
  protection_state?: string;
  max_loss_usd?: number;
  sl_distance?: number;
  sl_distance_pct?: number;
  account_risk_pct?: number;
}

export interface ExperimentLeaderboardItem {
  setup: string;
  trades: number;
  wins: number;
  losses: number;
  win_rate: number;
  net_pnl: number;
  avg_pnl: number;
  profit_factor: number;
  best_pnl: number;
  worst_pnl: number;
  symbols: string[];
}

export interface ExperimentResponse {
  enabled: boolean;
  paper_only: boolean;
  leaderboard: ExperimentLeaderboardItem[];
}

export interface SymbolResponse {
  symbols: string[];
  exchange?: string;
}

export interface ControlResponse {
  success: boolean;
  status?: string;
  profile?: string;
  strategy_mode?: StrategyMode;
  capital_fraction?: number;
  error?: string;
}
