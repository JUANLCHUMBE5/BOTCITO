import React, { useState, useMemo } from 'react';
import { isInvalidatedTrade, type TradeRecord } from '../../types/trade.types';
import { ArrowUp, ArrowDown, ArrowUpDown, Clock, Filter, ListOrdered } from 'lucide-react';

interface TradesHistoryTableProps {
  trades: TradeRecord[];
}

type SortField = 'time' | 'symbol' | 'side' | 'quantity' | 'price' | 'pnl' | 'reason';
type SortOrder = 'asc' | 'desc';
type TradeFilter = 'all' | 'entries' | 'closes' | 'wins' | 'losses';

export const TradesHistoryTable: React.FC<TradesHistoryTableProps> = ({ trades }) => {
  const [sortField, setSortField] = useState<SortField>('time');
  const [sortOrder, setSortOrder] = useState<SortOrder>('desc'); // 'desc' = más recientes primero, 'asc' = de lo primero a lo último
  const [filter, setFilter] = useState<TradeFilter>('all');

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      // Alternar orden
      setSortOrder((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortField(field);
      // Si cambia a 'time', por defecto 'desc' salvo que el usuario prefiera 'asc'
      setSortOrder(field === 'time' ? 'desc' : 'desc');
    }
  };

  const parseTimestamp = (val: string | number) => {
    if (!val) return 0;
    if (typeof val === 'number') return val;
    try {
      const isoStr = val.includes('T') ? val : val.replace(' ', 'T');
      const time = new Date(isoStr).getTime();
      return isNaN(time) ? 0 : time;
    } catch {
      return 0;
    }
  };

  const filteredTrades = useMemo(() => {
    if (!trades || trades.length === 0) return [];

    return trades.filter((t) => {
      const isBalanceAdjustment = t.record_type === 'balance_adjustment';
      const isEntry = t.side === 'LONG' || t.side === 'SHORT' || t.side === 'BUY' || t.side === 'SELL';
      const isClose = t.side.includes('CLOSE') || t.side === 'RECONCILE_CLOSE';
      const isInvalidated = isInvalidatedTrade(t);
      const hasPnl = typeof t.pnl === 'number' && isClose;
      const isWin = hasPnl && (t.pnl || 0) > 0;
      const isLoss = hasPnl && (t.pnl || 0) <= 0;

      if (filter === 'entries') return isEntry && !isBalanceAdjustment;
      if (filter === 'closes') return isClose && !isBalanceAdjustment;
      if (isInvalidated && (filter === 'wins' || filter === 'losses')) return false;
      if (filter === 'wins') return isWin && !isBalanceAdjustment;
      if (filter === 'losses') return isLoss && !isBalanceAdjustment;
      return true;
    });
  }, [trades, filter]);

  const sortedTrades = useMemo(() => {
    return [...filteredTrades].sort((a, b) => {
      let comparison = 0;

      switch (sortField) {
        case 'time': {
          const timeA = parseTimestamp(a.created_at) || a.id || 0;
          const timeB = parseTimestamp(b.created_at) || b.id || 0;
          comparison = timeA - timeB;
          break;
        }
        case 'symbol':
          comparison = (a.symbol || '').localeCompare(b.symbol || '');
          break;
        case 'side':
          comparison = (a.side || '').localeCompare(b.side || '');
          break;
        case 'quantity':
          comparison = (a.quantity || 0) - (b.quantity || 0);
          break;
        case 'price':
          comparison = (a.price || 0) - (b.price || 0);
          break;
        case 'pnl': {
          const pnlA = typeof a.pnl === 'number' ? a.pnl : -999999;
          const pnlB = typeof b.pnl === 'number' ? b.pnl : -999999;
          comparison = pnlA - pnlB;
          break;
        }
        case 'reason':
          comparison = (a.reason || '').localeCompare(b.reason || '');
          break;
        default:
          comparison = 0;
      }

      return sortOrder === 'asc' ? comparison : -comparison;
    });
  }, [filteredTrades, sortField, sortOrder]);

  const formatTime = (raw: string) => {
    if (!raw) return '--:--:--';
    try {
      const isoStr = raw.includes('T') ? raw : raw.replace(' ', 'T');
      const d = new Date(isoStr);
      if (!isNaN(d.getTime())) {
        return d.toLocaleTimeString([], { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });
      }
      const parts = raw.split(' ');
      return parts.length > 1 ? parts[1] : raw;
    } catch {
      return raw;
    }
  };

  const translateReason = (r: string) => {
    if (!r) return 'Ejecución bot';
    if (r.includes('trailing_stop')) return '🎯 Trailing Stop Ganador';
    if (r.includes('breakeven_stop')) return '🛡️ Break-Even (Riesgo Cero)';
    if (r.includes('profit_lock') || r.includes('profit_giveback')) return '💰 Ganancia Asegurada';
    if (r.includes('stop_loss')) return '🛑 Stop Loss Corto';
    if (r.includes('time_stop')) return '⏱️ Cierre por Tiempo';
    if (r.includes('circuit_breaker')) return '⚠️ Límite Diario';
    if (r.includes('force_close')) return '🧯 Cierre Manual';
    if (r.includes('bot_long_entry') || r === 'LONG' || r === 'BUY') return '🚀 Entrada Long';
    if (r.includes('bot_short_entry') || r === 'SHORT' || r === 'SELL') return '🔻 Entrada Short';
    return r.replace(/_/g, ' ');
  };

  const renderSortIndicator = (field: SortField) => {
    if (sortField !== field) {
      return <ArrowUpDown size={11} style={{ opacity: 0.35, marginLeft: 4 }} />;
    }
    return sortOrder === 'asc' ? (
      <ArrowUp size={11} style={{ color: 'var(--primary-orange)', marginLeft: 4 }} />
    ) : (
      <ArrowDown size={11} style={{ color: 'var(--primary-orange)', marginLeft: 4 }} />
    );
  };

  const totalFilteredPnl = useMemo(() => {
    return filteredTrades.reduce((acc, t) => {
      if (!isInvalidatedTrade(t) && typeof t.pnl === 'number' && (t.side.includes('CLOSE') || t.side === 'RECONCILE_CLOSE')) {
        return acc + t.pnl;
      }
      return acc;
    }, 0);
  }, [filteredTrades]);

  if (!trades || trades.length === 0) {
    return (
      <div className="table-empty-state">
        <Clock size={20} style={{ color: 'var(--primary-orange)', marginBottom: 8 }} />
        <span>No hay operaciones registradas aún. El bot registrará cada entrada y salida automáticamente...</span>
      </div>
    );
  }

  return (
    <div className="trades-table-container">
      {/* Toolbar con controles de orden cronológico y filtros */}
      <div className="trades-toolbar">
        <div className="trades-toolbar-group">
          <span className="trades-toolbar-label" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <ListOrdered size={12} color="var(--primary-orange)" />
            Orden por Hora / Registro:
          </span>
          <div className="trades-filters">
            <button
              type="button"
              className={`filter-btn ${sortField === 'time' && sortOrder === 'asc' ? 'active' : ''}`}
              onClick={() => {
                setSortField('time');
                setSortOrder('asc');
              }}
              title="Muestra desde la primera operación registrada hasta la última (orden cronológico ascendente por hora)"
            >
              <ArrowUp size={11} style={{ display: 'inline', marginRight: 3 }} />
              Primero a Último (Cronológico)
            </button>
            <button
              type="button"
              className={`filter-btn ${sortField === 'time' && sortOrder === 'desc' ? 'active' : ''}`}
              onClick={() => {
                setSortField('time');
                setSortOrder('desc');
              }}
              title="Muestra las operaciones más recientes primero (orden descendente)"
            >
              <ArrowDown size={11} style={{ display: 'inline', marginRight: 3 }} />
              Últimos primero
            </button>
          </div>
        </div>

        <div className="trades-toolbar-group">
          <span className="trades-toolbar-label" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <Filter size={11} />
            Filtro:
          </span>
          <div className="trades-filters">
            <button
              type="button"
              className={`filter-btn ${filter === 'all' ? 'active' : ''}`}
              onClick={() => setFilter('all')}
            >
              Todos ({trades.length})
            </button>
            <button
              type="button"
              className={`filter-btn ${filter === 'entries' ? 'active' : ''}`}
              onClick={() => setFilter('entries')}
            >
              Entradas
            </button>
            <button
              type="button"
              className={`filter-btn ${filter === 'closes' ? 'active' : ''}`}
              onClick={() => setFilter('closes')}
            >
              Cierres
            </button>
            <button
              type="button"
              className={`filter-btn ${filter === 'wins' ? 'active' : ''}`}
              onClick={() => setFilter('wins')}
            >
              Ganadas
            </button>
            <button
              type="button"
              className={`filter-btn ${filter === 'losses' ? 'active' : ''}`}
              onClick={() => setFilter('losses')}
            >
              Perdidas
            </button>
          </div>
        </div>

        <div className="trades-toolbar-summary">
          <span className="trades-summary-badge">
            Mostrando {sortedTrades.length} ops • PnL: {' '}
              <strong className={totalFilteredPnl >= 0 ? 'pnl-positive' : 'pnl-negative'}>
              {totalFilteredPnl >= 0 ? '+' : ''}${totalFilteredPnl.toFixed(2)} USD
            </strong>
          </span>
        </div>
      </div>

      {/* Tabla con encabezados ordenables por click */}
      <div className="table-responsive compact-table-wrap">
        <table className="custom-table">
          <thead>
            <tr>
              <th
                className={`sortable-th ${sortField === 'time' ? 'active-sort' : ''}`}
                onClick={() => handleSort('time')}
                title="Haga clic para alternar orden por hora (Primero a Último / Último a Primero)"
              >
                <div className="sort-th-content">
                  <span>HORA</span>
                  {renderSortIndicator('time')}
                </div>
              </th>
              <th
                className={`sortable-th ${sortField === 'symbol' ? 'active-sort' : ''}`}
                onClick={() => handleSort('symbol')}
                title="Haga clic para ordenar por símbolo"
              >
                <div className="sort-th-content">
                  <span>SÍMBOLO</span>
                  {renderSortIndicator('symbol')}
                </div>
              </th>
              <th
                className={`sortable-th ${sortField === 'side' ? 'active-sort' : ''}`}
                onClick={() => handleSort('side')}
                title="Haga clic para ordenar por acción"
              >
                <div className="sort-th-content">
                  <span>ACCIÓN</span>
                  {renderSortIndicator('side')}
                </div>
              </th>
              <th
                className={`sortable-th ${sortField === 'quantity' ? 'active-sort' : ''}`}
                onClick={() => handleSort('quantity')}
                title="Haga clic para ordenar por volumen / lotaje"
              >
                <div className="sort-th-content">
                  <span>CANTIDAD</span>
                  {renderSortIndicator('quantity')}
                </div>
              </th>
              <th
                className={`sortable-th ${sortField === 'price' ? 'active-sort' : ''}`}
                onClick={() => handleSort('price')}
                title="Haga clic para ordenar por precio"
              >
                <div className="sort-th-content">
                  <span>PRECIO</span>
                  {renderSortIndicator('price')}
                </div>
              </th>
              <th
                className={`sortable-th ${sortField === 'pnl' ? 'active-sort' : ''}`}
                onClick={() => handleSort('pnl')}
                title="Haga clic para ordenar por PnL"
              >
                <div className="sort-th-content">
                  <span>PNL (USD)</span>
                  {renderSortIndicator('pnl')}
                </div>
              </th>
              <th
                className={`sortable-th ${sortField === 'reason' ? 'active-sort' : ''}`}
                onClick={() => handleSort('reason')}
                title="Haga clic para ordenar por motivo / estado"
              >
                <div className="sort-th-content">
                  <span>MOTIVO / ESTADO</span>
                  {renderSortIndicator('reason')}
                </div>
              </th>
            </tr>
          </thead>
          <tbody>
            {sortedTrades.length === 0 ? (
              <tr>
                <td colSpan={7} style={{ textAlign: 'center', padding: '16px', color: 'var(--text-muted)' }}>
                  No hay operaciones para el filtro seleccionado.
                </td>
              </tr>
            ) : (
              sortedTrades.map((t, idx) => {
                const isBalanceAdjustment = t.record_type === 'balance_adjustment';
                const isEntry = t.side === 'LONG' || t.side === 'SHORT' || t.side === 'BUY' || t.side === 'SELL';
                const isClose = t.side.includes('CLOSE') || t.side === 'RECONCILE_CLOSE';
                const isInvalidated = isInvalidatedTrade(t);
                const hasPnl = typeof t.pnl === 'number' && isClose;
                const pnlPositive = (t.pnl || 0) >= 0;

                return (
                  <tr key={t.id || `${t.symbol}-${idx}`}>
                    <td
                      style={{ color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}
                      title={`Fecha completa: ${t.created_at || 'Sin fecha'}`}
                    >
                      <span style={{ fontWeight: 600, color: 'var(--text-main)', marginRight: 4 }}>
                        {formatTime(t.created_at)}
                      </span>
                    </td>
                    <td>
                      <strong>{t.symbol}</strong>
                    </td>
                    <td>
                      <span className={`side-badge ${isEntry ? (t.side.includes('SHORT') ? 'short' : 'long') : 'neutral'}`}>
                        {isBalanceAdjustment ? 'AJUSTE CAPITAL' : t.side}
                      </span>
                    </td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>{isBalanceAdjustment ? '—' : t.quantity.toFixed(2)}</td>
                    <td style={{ fontFamily: 'var(--font-mono)' }}>{isBalanceAdjustment ? '—' : `$${t.price.toFixed(t.price > 100 ? 2 : 4)}`}</td>
                    <td style={{ fontWeight: 700, fontFamily: 'var(--font-mono)' }}>
                      {isBalanceAdjustment ? (
                        <span className="pnl-positive">{(t.amount_usdt || 0) >= 0 ? '+' : ''}${(t.amount_usdt || 0).toFixed(2)} USD</span>
                      ) : isInvalidated ? (
                        <span
                          style={{ color: 'var(--text-muted)' }}
                          title={`Importe histórico excluido: ${t.pnl >= 0 ? '+' : ''}$${t.pnl.toFixed(2)} USD`}
                        >
                          Excluida
                        </span>
                      ) : hasPnl ? (
                        <span className={pnlPositive ? 'pnl-positive' : 'pnl-negative'}>
                          {pnlPositive ? '+' : ''}${t.pnl.toFixed(2)} USD
                        </span>
                      ) : (
                        <span style={{ color: 'var(--text-muted)' }}>—</span>
                      )}
                    </td>
                    <td>
                      <span
                        className={`tag-pill ${isInvalidated ? 'tag-entry' : hasPnl ? (pnlPositive ? 'tag-profit' : 'tag-loss') : 'tag-entry'}`}
                        title={isInvalidated ? 'Registro conservado para auditoría; excluido de PnL y efectividad.' : undefined}
                      >
                        {isBalanceAdjustment ? t.reason : isInvalidated ? 'EXCLUIDA · AUDITORÍA' : translateReason(t.reason)}
                      </span>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
