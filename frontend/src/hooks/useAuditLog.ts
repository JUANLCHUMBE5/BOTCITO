import { useState, useEffect, useCallback, useMemo } from 'react';
import { botApi } from '../api/botApi';
import type { AuditEvent } from '../types/audit.types';

export type AuditFilterType = 'all' | 'approved' | 'rejected';

export function useAuditLog(symbol?: string, intervalMs: number = 3000) {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [filter, setFilter] = useState<AuditFilterType>('all');
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const fetchAudit = useCallback(async () => {
    try {
      const data = await botApi.getAuditLog(symbol, 50);
      if (data && data.audit_events) {
        setEvents(data.audit_events);
      }
      setError(null);
    } catch (err: any) {
      setError(err?.message || 'Error al obtener auditoría');
    } finally {
      setLoading(false);
    }
  }, [symbol]);

  useEffect(() => {
    fetchAudit();
    const timer = setInterval(fetchAudit, intervalMs);
    return () => clearInterval(timer);
  }, [fetchAudit, intervalMs]);

  const filteredEvents = useMemo(() => {
    if (filter === 'approved') {
      return events.filter((e) => e.approved === 1 || e.approved === true);
    }
    if (filter === 'rejected') {
      return events.filter((e) => e.approved === 0 || e.approved === false);
    }
    return events;
  }, [events, filter]);

  return { events: filteredEvents, rawCount: events.length, filter, setFilter, loading, error, refetch: fetchAudit };
}
