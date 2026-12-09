import { useState, useEffect, useCallback } from 'react';
import { botApi } from '../api/botApi';
import type { MarketResponse } from '../types/market.types';
import type { AIEvaluationResponse } from '../types/audit.types';

export function useMarketData(symbol: string, intervalMs: number = 2500) {
  const [market, setMarket] = useState<MarketResponse | null>(null);
  const [aiEval, setAiEval] = useState<AIEvaluationResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const fetchMarket = useCallback(async () => {
    if (!symbol) return;
    try {
      const [marketRes, aiRes] = await Promise.all([
        botApi.getMarket(symbol),
        botApi.getAIEvaluation(symbol),
      ]);
      setMarket(marketRes);
      setAiEval(aiRes);
      setError(null);
    } catch (err: any) {
      setError(err?.message || 'Error al obtener datos de mercado');
    } finally {
      setLoading(false);
    }
  }, [symbol]);

  useEffect(() => {
    fetchMarket();
    const timer = setInterval(fetchMarket, intervalMs);
    return () => clearInterval(timer);
  }, [fetchMarket, intervalMs]);

  return { market, aiEval, loading, error, refetch: fetchMarket };
}
