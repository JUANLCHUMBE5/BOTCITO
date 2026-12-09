import React from 'react';
import { FlaskConical, Trophy } from 'lucide-react';
import type { ExperimentLeaderboardItem } from '../../types/bot.types';

interface ExperimentsTableProps {
  leaderboard: ExperimentLeaderboardItem[];
  loading?: boolean;
}

export const ExperimentsTable: React.FC<ExperimentsTableProps> = ({ leaderboard, loading }) => {
  if (loading && (!leaderboard || leaderboard.length === 0)) {
    return (
      <div className="table-empty-state">
        <FlaskConical size={20} className="animate-spin" style={{ color: 'var(--primary-orange)', marginBottom: 8 }} />
        <span>Cargando datos del Centro de Experimentos y Leaderboard...</span>
      </div>
    );
  }

  if (!leaderboard || leaderboard.length === 0) {
    return (
      <div className="table-empty-state">
        <FlaskConical size={24} style={{ color: 'var(--primary-orange)', marginBottom: 8 }} />
        <div>
          <strong>MODO EXPERIMENTO ACTIVO: RANKING DE SETUPS</strong>
          <p style={{ fontSize: '11px', color: 'var(--text-muted)', marginTop: 4 }}>
            El bot está evaluando y comparando en tiempo real qué setups cortos/largos (EMA_CROSS, BREAKOUT, REBOUND, DEMAND_ZONE) obtienen mayor Win Rate y Profit Factor.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="table-responsive compact-table-wrap">
      <table className="custom-table">
        <thead>
          <tr>
            <th>RANK</th>
            <th>SETUP / ESTRATEGIA</th>
            <th>TRADES</th>
            <th>W / L</th>
            <th>WIN RATE</th>
            <th>PNL TOTAL</th>
            <th>PROFIT FACTOR</th>
            <th>PNL PROMEDIO</th>
            <th>MEJOR / PEOR</th>
          </tr>
        </thead>
        <tbody>
          {leaderboard.map((item, idx) => {
            const isWinner = item.net_pnl >= 0;
            const pnlClass = isWinner ? 'pnl-positive' : 'pnl-negative';
            const winRateColor =
              item.win_rate >= 60
                ? 'var(--color-green)'
                : item.win_rate >= 40
                ? 'var(--color-amber)'
                : 'var(--color-red)';

            return (
              <tr key={item.setup}>
                <td>
                  <span style={{ fontWeight: 800, color: idx === 0 ? 'var(--primary-orange)' : 'var(--text-muted)' }}>
                    {idx === 0 ? <Trophy size={13} style={{ display: 'inline', marginRight: 4 }} /> : null}
                    #{idx + 1}
                  </span>
                </td>
                <td>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <span className="side-badge long" style={{ background: 'var(--primary-orange-bg)', color: 'var(--primary-orange)', borderColor: 'var(--primary-orange-border)' }}>
                      {item.setup}
                    </span>
                  </div>
                </td>
                <td><strong>{item.trades}</strong></td>
                <td>
                  <span style={{ color: 'var(--color-green)', fontWeight: 700 }}>{item.wins}W</span> /{' '}
                  <span style={{ color: 'var(--color-red)', fontWeight: 700 }}>{item.losses}L</span>
                </td>
                <td>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <div style={{ flex: 1, height: 5, background: '#e2e8f0', borderRadius: 3, overflow: 'hidden', minWidth: 40 }}>
                      <div style={{ width: `${Math.min(100, item.win_rate)}%`, height: '100%', background: winRateColor }} />
                    </div>
                    <span style={{ fontWeight: 700, color: winRateColor, fontSize: '11px' }}>
                      {item.win_rate.toFixed(2)}%
                    </span>
                  </div>
                </td>
                <td className={pnlClass} style={{ fontWeight: 800 }}>
                  {item.net_pnl >= 0 ? '+' : ''}${item.net_pnl.toFixed(2)}
                </td>
                <td>
                  <span className={`tag-pill ${item.profit_factor >= 1.5 ? 'tag-active' : ''}`} style={{ fontWeight: 700 }}>
                    {item.profit_factor >= 90 ? '∞' : item.profit_factor.toFixed(2)}
                  </span>
                </td>
                <td className={pnlClass} style={{ fontSize: '11px' }}>
                  {item.avg_pnl >= 0 ? '+' : ''}${item.avg_pnl.toFixed(2)}
                </td>
                <td style={{ fontSize: '10.5px', color: 'var(--text-secondary)' }}>
                  <span style={{ color: 'var(--color-green)' }}>+${item.best_pnl.toFixed(2)}</span> /{' '}
                  <span style={{ color: 'var(--color-red)' }}>-${Math.abs(item.worst_pnl).toFixed(2)}</span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};
