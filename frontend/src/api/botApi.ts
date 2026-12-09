import { apiFetch } from './apiClient';
import type { BotStatus, SymbolResponse, ControlResponse, BotProfile, StrategyMode } from '../types/bot.types';
import type { MarketResponse, CandlesResponse } from '../types/market.types';
import type { AuditResponse, AIEvaluationResponse } from '../types/audit.types';

const apiPrefix = import.meta.env.VITE_API_PREFIX || '/api';

export const botApi = {
  getSymbols: () => apiFetch<SymbolResponse>(`${apiPrefix}/symbols`),
  
  getStatus: () => apiFetch<BotStatus>(`${apiPrefix}/status`),
  
  getMarket: (symbol: string) => 
    apiFetch<MarketResponse>(`${apiPrefix}/market?symbol=${encodeURIComponent(symbol)}`),
  
  getAIEvaluation: (symbol: string) => 
    apiFetch<AIEvaluationResponse>(`${apiPrefix}/ai_evaluation?symbol=${encodeURIComponent(symbol)}`),

  reviewWithLLM: (symbol: string, provider: 'gemini' | 'groq' | 'anthropic') =>
    apiFetch<{ provider: string; model: string; explanation: string; role: string }>(`${apiPrefix}/llm_review`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ symbol, provider }),
    }),
  
  getCandles: (symbol: string, timeframe: string = '1m') => 
    apiFetch<CandlesResponse>(
      `${apiPrefix}/candles?symbol=${encodeURIComponent(symbol)}&timeframe=${encodeURIComponent(timeframe)}`
    ),
  
  getAuditLog: (symbol?: string, limit: number = 40) => {
    const params = new URLSearchParams({ limit: String(limit) });
    if (symbol) params.set('symbol', symbol);
    return apiFetch<AuditResponse>(`${apiPrefix}/audit?${params.toString()}`);
  },

  getTrades: (limit: number = 100) =>
    apiFetch<{ trades: any[] }>(`${apiPrefix}/trades?limit=${limit}`),

  getExperiments: (account?: string) => {
    const params = new URLSearchParams();
    if (account) params.set('account', account);
    return apiFetch<import('../types/bot.types').ExperimentResponse>(`${apiPrefix}/experiments?${params.toString()}`);
  },

  sendControlAction: (action: 'pause' | 'resume' | 'force_close') =>
    apiFetch<ControlResponse>(`${apiPrefix}/control`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    }),

  setProfile: (profile: BotProfile) =>
    apiFetch<ControlResponse>(`${apiPrefix}/control`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'profile', profile }),
    }),

  setStrategyMode: (mode: StrategyMode) =>
    apiFetch<ControlResponse>(`${apiPrefix}/control`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'strategy_mode', mode }),
    }),

  setRisk: (risk: number) =>
    apiFetch<ControlResponse>(`${apiPrefix}/control`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'risk', risk }),
    }),
};
