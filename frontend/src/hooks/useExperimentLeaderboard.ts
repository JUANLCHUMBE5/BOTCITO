import { useCallback, useEffect, useState } from 'react';
import { botApi } from '../api/botApi';
import type { ExperimentLeaderboardItem } from '../types/bot.types';

export function useExperimentLeaderboard(intervalMs: number = 3000, account?: string) {
  const [leaderboard, setLeaderboard] = useState<ExperimentLeaderboardItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const refetch = useCallback(async () => {
    try {
      const response = await botApi.getExperiments(account);
      setLeaderboard(response.leaderboard ?? []);
      setError(null);
    } catch (err: any) {
      setError(err?.message || 'Error al obtener ranking de estrategias');
    } finally {
      setLoading(false);
    }
  }, [account]);

  useEffect(() => {
    refetch();
    const timer = setInterval(refetch, intervalMs);
    return () => clearInterval(timer);
  }, [refetch, intervalMs]);

  return { leaderboard, loading, error, refetch };
}
