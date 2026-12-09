import { useState, useEffect, useCallback } from 'react';
import { botApi } from '../api/botApi';
import type { TradeRecord } from '../types/trade.types';

export const useTradesHistory = (pollIntervalMs: number = 2500) => {
  const [trades, setTrades] = useState<TradeRecord[]>([]);
  const [loading, setLoading] = useState<boolean>(true);

  const fetchTrades = useCallback(async () => {
    try {
      const res = await botApi.getTrades(100);
      if (res.trades) {
        setTrades(res.trades);
      }
    } catch (err) {
      console.error('Error al obtener historial de trades:', err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchTrades();
    const timer = setInterval(fetchTrades, pollIntervalMs);
    return () => clearInterval(timer);
  }, [fetchTrades, pollIntervalMs]);

  return { trades, loading, refetch: fetchTrades };
};
