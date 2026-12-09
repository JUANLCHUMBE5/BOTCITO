import React from 'react';
import { Target, Shield } from 'lucide-react';
import type { BotStatus } from '../../types/bot.types';

interface KpiTickerBarProps {
  status: BotStatus | null;
  riskState?: string;
}

export const KpiTickerBar: React.FC<KpiTickerBarProps> = ({ status, riskState = 'Normal' }) => {
  const balance = status?.total_balance ?? 0;
  const equity = status?.total_equity ?? 0;
  const todayPnl = status?.today_pnl ?? 0;
  const winRate = status?.win_rate ?? 0;
  const tradesCount = status?.today_trades_count ?? 0;
  const winsCount = status?.wins_count ?? 0;
  const lossesCount = status?.losses_count ?? 0;
  const openPositionsCount = status?.open_positions?.length ?? 0;
  const rate = status?.quote_rate ?? 3.8;
  const currency = status?.display_currency ?? 'S/';

  const step = 50.0;
  const targetAmount = Math.max(150.0, (Math.floor(balance / step) + 1) * step);
  const startAmount = targetAmount === 150.0 ? 50.0 : targetAmount - step;
  const progressPct = Math.max(0, Math.min(100, (balance / targetAmount) * 100));

  const getPnlClass = (val: number) => {
    if (val > 0) return 'pnl-positive';
    if (val < 0) return 'pnl-negative';
    return 'pnl-neutral';
  };

  return (
    <section className="kpi-ticker-bar">
      {/* Meta de $100 USD */}
      <div className="kpi-item goal-kpi-item" style={{ minWidth: '220px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%', marginBottom: 3 }}>
          <span className="kpi-label" style={{ display: 'inline-flex', alignItems: 'center', gap: 4, color: 'var(--primary-orange)', fontWeight: 700 }}>
            <Target size={13} />
            META: ${targetAmount.toFixed(2)}
          </span>
          <span style={{ fontSize: '11px', fontWeight: 800, color: 'var(--color-green)' }}>
            {progressPct.toFixed(2)}%
          </span>
        </div>
        <div style={{ width: '100%', height: '6px', background: 'rgba(255,255,255,0.08)', borderRadius: '4px', overflow: 'hidden', margin: '3px 0' }}>
          <div style={{ width: `${progressPct}%`, height: '100%', background: 'linear-gradient(90deg, #10b981, #34d399)', borderRadius: '4px', transition: 'width 0.4s ease' }} />
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', width: '100%', fontSize: '10px', color: 'var(--text-dim)' }}>
          <span>Inicio: ${startAmount.toFixed(2)}</span>
          <span style={{ color: 'var(--text-main)', fontWeight: 600 }}>Actual: ${balance.toFixed(2)}</span>
          <span>Objetivo: ${targetAmount.toFixed(2)}</span>
        </div>
      </div>

      <div className="kpi-item">
        <span className="kpi-label">BALANCE / EQUITY</span>
        <div className="kpi-values-group">
          <span className="kpi-val" style={{ fontWeight: 800 }}>${balance.toFixed(2)}</span>
          <span className="kpi-sub">Equity: ${equity.toFixed(2)} (~{currency} {(equity * rate).toFixed(2)})</span>
        </div>
      </div>

      <div className="kpi-item">
        <span className="kpi-label">GANANCIA HOY (PNL)</span>
        <div className="kpi-values-group">
          <span className={`kpi-val ${getPnlClass(todayPnl)}`} style={{ fontWeight: 800 }}>
            {todayPnl >= 0 ? '+' : ''}${todayPnl.toFixed(2)} USD
          </span>
          <span className="kpi-sub" style={{ fontWeight: 600 }}>
            ~{currency} {(todayPnl * rate).toFixed(2)}
          </span>
        </div>
      </div>

      <div className="kpi-item">
        <span className="kpi-label">OPERACIONES HOY</span>
        <div className="kpi-values-group">
          <span className="kpi-val">{tradesCount} cerradas</span>
          <span className="kpi-sub" style={{ fontSize: '11px' }}>
            <span style={{ color: '#10b981', fontWeight: 700 }}>{winsCount} Ganadas</span> • <span style={{ color: '#ef4444', fontWeight: 700 }}>{lossesCount} Perdidas</span>
          </span>
        </div>
      </div>

      <div className="kpi-item">
        <span className="kpi-label">EFECTIVIDAD (WIN RATE)</span>
        <div className="kpi-values-group">
          <span className={`kpi-val ${winRate >= 50 ? 'pnl-positive' : (winRate > 0 ? 'highlight-rate' : '')}`} style={{ fontWeight: 800 }}>
            {winRate.toFixed(2)}%
          </span>
          <span className="kpi-sub">
            {winRate >= 60 ? '🔥 Excelente precisión' : winRate > 0 ? '⚖️ En rango esperado' : 'Esperando trades'}
          </span>
        </div>
      </div>

      <div className="kpi-item">
        <span className="kpi-label">ESTADO DE RIESGO</span>
        <div className="kpi-values-group">
          <span className="kpi-val highlight-orange" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            <Shield size={13} color="var(--primary-orange)" />
            {openPositionsCount} / 10 Posiciones
          </span>
          <span className="kpi-sub">Régimen: {riskState.toUpperCase()}</span>
        </div>
      </div>
    </section>
  );
};
