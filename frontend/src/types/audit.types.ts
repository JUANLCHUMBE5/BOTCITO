export interface AuditEvent {
  id?: number;
  account_name?: string;
  symbol: string;
  approved: boolean | number;
  decision_score: number;
  confidence: string;
  leverage?: number;
  spread_pct?: number;
  slippage_pct?: number;
  close_price: number;
  volume_ratio?: number;
  atr_pct?: number;
  rsi?: number;
  macd?: number;
  reason?: string;
  created_at: string;
}

export interface AuditResponse {
  symbol?: string;
  audit_events: AuditEvent[];
  count: number;
}

export interface AIDecision {
  score: number;
  confidence: string;
  direction?: 'LONG' | 'SHORT' | null;
  signal_state?: 'APPROVED' | 'NO_SIGNAL' | 'FILTERED' | 'EXECUTED' | 'EXECUTION_REJECTED' | 'EXECUTION_UNCONFIRMED';
  approved: boolean;
  reasons: string[];
  experiment_setup?: string;
  candidate_setups?: string[];
  confluence_groups?: string[];
  confluence_confirmations?: string[];
  confluence_count?: number;
  rejection_reason?: string;
  timeframe_analysis?: {
    timeframe: string;
    timestamp: string;
    trend: string;
    structure: string;
    rejection: string;
    rsi: number;
  }[];
  portfolio_rank_score?: number;
  sizing_preview?: {
    quantity?: number;
    margin?: number;
    fee?: number;
    required?: number;
    free?: number;
  };
}

export interface AIEvaluationResponse {
  symbol: string;
  decision: AIDecision;
  market_news?: {
    enabled: boolean;
    provider: string;
    message: string;
    received_at?: string;
    markets_checked_at?: string;
    markets?: { symbol: string; tick_age_seconds: number | null; change_pct: number | null }[];
    reviewed_at?: string;
    explanation?: string;
    headlines?: { title: string; source: string; url: string; published_at: string }[];
  } | null;
  automatic_llm?: {
    enabled: boolean;
    configured: boolean;
    provider: string;
    message: string;
    reviews: { phase: string; state: string; action: string; reason: string; reviewed_at?: string }[];
  };
}
