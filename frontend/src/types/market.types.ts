export interface Candle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ema20?: number;
  ema50?: number;
  rsi?: number;
}

export interface MarketSnapshot {
  symbol?: string;
  price?: number;
  analysis_price?: number;
  bid?: number | null;
  ask?: number | null;
  spread?: number | null;
  tick_timestamp_ms?: number | null;
  last_tick_age_seconds?: number | null;
  live_price?: boolean;
  rsi?: number;
  macd?: number;
  volume_ratio?: number;
  atr_pct?: number;
  equity?: number;
  status?: string;
  position_qty?: number;
  position_entry?: number;
  position_side?: string;
  position_sl?: number;
  position_tp?: number;
  market_regime?: string;
  risk_state?: string;
  trend_15m_aligned?: boolean | string;
  trend_15m_bearish?: boolean | string;
  trend_1h_bearish?: boolean | string;
  trend_1h_aligned?: boolean | string;
  zone_long_probability?: number;
  zone_short_probability?: number;
  zone_long_grade?: number;
  zone_short_grade?: number;
  zone_long_price?: number;
  zone_short_price?: number;
  next_long_liquidity?: number;
  next_short_liquidity?: number;
  session_direction?: string;
  session_continuation_probability?: number;
  whale_flow?: WhaleFlowSnapshot;
  institutional_setups?: InstitutionalSetup[];
}

export interface WhaleFlowSnapshot {
  provider?: string;
  symbol?: string;
  source?: string;
  status?: string;
  direction?: string;
  reason?: string;
  confidence?: string;
  window_seconds?: number;
  trade_age_seconds?: number | null;
  buy_quote_usd?: number;
  sell_quote_usd?: number;
  buy_pressure_pct?: number;
  volume_ratio?: number;
  volume_multiple?: number | null;
  baseline_quote_usd?: number | null;
  price_change_pct?: number;
  book_imbalance?: number | null;
  large_trade_count?: number;
  baseline_windows?: number;
  broker_proxy?: WhaleFlowSnapshot;
}

export interface MarketResponse {
  symbol: string;
  snapshot: MarketSnapshot;
  timeframe: string;
  poll_interval: number;
}

export interface CandlesResponse {
  symbol: string;
  timeframe: string;
  candles: Candle[];
}

// Institutional Setups Types (SMC / ICT Multitimeframe)

export type SetupStateString =
  | 'Esperando Retesteo'
  | 'Gatillo Confirmado'
  | 'Idea Muerta/Invalidada';

export type SetupStatusCode =
  | 'WAITING_RETEST'
  | 'TRIGGER_CONFIRMED'
  | 'INVALIDATED'
  | 'IN_MANAGEMENT';

export type SetupState = SetupStatusCode | SetupStateString | string;

export type OverlayZoneType = 'FVG' | 'VOLUME_IMBALANCE' | 'fvg' | 'volume_imbalance';

export interface OverlayZone {
  id?: string;
  type: OverlayZoneType;
  top: number;
  bottom: number;
  direction?: 'LONG' | 'SHORT' | 'bullish' | 'bearish';
  startTime?: number;
  endTime?: number | null;
  timeframe?: string;
  label?: string;
  active?: boolean;
  state?: SetupState;
}

export interface Equilibrium50Line {
  price: number;
  h1High?: number;
  h1Low?: number;
  direction?: 'LONG' | 'SHORT';
  startTime?: number;
  active?: boolean;
  label?: string; // e.g. "50% H1 Eq"
}

export interface VolumeProfileBin {
  price_low: number;
  price_high: number;
  volume: number;
  relative_ratio: number;
  is_poc?: boolean;
}

export interface VolumeProfilePOC {
  pocPrice: number;
  rangeHigh?: number;
  rangeLow?: number;
  valueAreaHigh?: number;
  valueAreaLow?: number;
  bins?: VolumeProfileBin[];
  startTime?: number;
  endTime?: number | null;
  active?: boolean;
  label?: string; // e.g. "POC"
}

export interface InstitutionalSetupLevels {
  sweep_price?: number;
  bos_price?: number;
  fvg_top?: number;
  fvg_bottom?: number;
  h1_high?: number;
  h1_low?: number;
  eq_50?: number;
  poc_price?: number;
  range_high?: number;
  range_low?: number;
  value_area_high?: number;
  value_area_low?: number;
  vi_top?: number;
  vi_bottom?: number;
  entry_price?: number;
  stop_loss?: number;
  take_profit?: number;
}

export interface InstitutionalSetup {
  id?: string;
  setup_id?: string;
  setup_code?: string; // e.g. "SETUP_1_HAMMER_M5_FVG", "SETUP_2_INSTITUTIONAL_50_H1", "SETUP_3_POC_VOLUME_PROFILE", "SETUP_4_VOLUME_IMBALANCE_M15"
  setup_type?: string;
  name?: string;
  direction?: 'LONG' | 'SHORT' | string;
  timeframe?: string; // "H1", "M15", "M5"
  state?: SetupState;
  state_label?: SetupStateString | string;
  created_at_ms?: number;
  time_bounds?: {
    start_time?: number;
    end_time?: number | null;
    h1_start_time?: number;
    projection_start_time?: number;
    range_start_time?: number;
    range_end_time?: number;
  };
  levels?: InstitutionalSetupLevels;
  // Flat schema fields support
  zone_high?: number;
  zone_low?: number;
  fvg_top?: number;
  fvg_bottom?: number;
  eq_50?: number;
  poc_price?: number;
  vi_top?: number;
  vi_bottom?: number;
  sweep_price?: number;
  bos_price?: number;
  entry_price?: number;
  stop_loss?: number;
  take_profit?: number;
  volume_profile?: {
    bins_count?: number;
    max_bin_volume?: number;
    bins: VolumeProfileBin[];
  };
  invalidation_rule?: string;
  zone?: OverlayZone;
  eq50Line?: Equilibrium50Line;
  pocProfile?: VolumeProfilePOC;
  [key: string]: any;
}

export interface ActiveSetupsResponse {
  symbol: string;
  server_time_ms: number;
  setups: InstitutionalSetup[];
}
