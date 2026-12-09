export interface TradeRecord {
  id: number;
  account_name: string;
  symbol: string;
  side: string;
  quantity: number;
  price: number;
  reason: string;
  mode: string;
  pnl: number;
  created_at: string;
  context_json?: string;
  record_type?: 'trade' | 'balance_adjustment';
  amount_usdt?: number;
}

export const isInvalidatedTrade = (trade: TradeRecord): boolean => {
  if (!trade.context_json) return false;
  try {
    const context = JSON.parse(trade.context_json) as { invalidated?: boolean };
    return context.invalidated === true;
  } catch {
    return false;
  }
};

export interface TradesResponse {
  trades: TradeRecord[];
}
