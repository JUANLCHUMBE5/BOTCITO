import { useState, useEffect, useCallback } from 'react';
import { botApi } from '../api/botApi';
import type { Candle } from '../types/market.types';

export function useCandleData(symbol: string, timeframe: string = '1m', intervalMs: number = 3000) {
  const [series, setSeries] = useState<{ symbol: string; timeframe: string; candles: Candle[] } | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const fetchCandles = useCallback(async () => {
    if (!symbol) return;
    try {
      const data = await botApi.getCandles(symbol, timeframe);
      if (data && data.candles) {
        setSeries({ symbol, timeframe, candles: data.candles });
      }
      setError(null);
    } catch (err: any) {
      setError(err?.message || 'Error al obtener velas');
    } finally {
      setLoading(false);
    }
  }, [symbol, timeframe]);

  useEffect(() => {
    fetchCandles();
    const timer = setInterval(fetchCandles, intervalMs);
    return () => clearInterval(timer);
  }, [fetchCandles, intervalMs]);

  const candles = series?.symbol === symbol && series.timeframe === timeframe ? series.candles : [];
  return { candles, loading, error, refetch: fetchCandles };
}
