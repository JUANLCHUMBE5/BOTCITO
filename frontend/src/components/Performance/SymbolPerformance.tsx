import React, { useMemo } from 'react';
import { isInvalidatedTrade, type TradeRecord } from '../../types/trade.types';
import { CheckCircle2, XCircle } from 'lucide-react';

interface SymbolPerformanceProps {
  trades: TradeRecord[];
  rate?: number;
  currency?: string;
}

export const SymbolPerformance: React.FC<SymbolPerformanceProps> = ({
  trades,
  rate = 3.8,
  currency = 'S/',
}) => {
  const stats = useMemo(() => {
    const symbolMap: Record<
      string,
      {
        total: number;
        wins: number;
        losses: number;
        pnl: number;
        grossWin: number;
        grossLoss: number;
      }
    > = {};

    trades.forEach((t) => {
      if (!t.symbol || !t.side.includes('CLOSE') || isInvalidatedTrade(t)) return;
      const s = symbolMap[t.symbol] || {
        total: 0,
        wins: 0,
        losses: 0,
        pnl: 0,
        grossWin: 0,
        grossLoss: 0,
      };
      const pnl = typeof t.pnl === 'number' ? t.pnl : 0;
      s.total += 1;
      s.pnl += pnl;
      if (pnl >= 0) {
        s.wins += 1;
        s.grossWin += pnl;
      } else {
        s.losses += 1;
        s.grossLoss += Math.abs(pnl);
      }
      symbolMap[t.symbol] = s;
    });

    return symbolMap;
  }, [trades]);

  const symbolNames: Record<string, { label: string; icon: string; desc: string }> = {
    BTCUSDTm: { label: 'Bitcoin (BTC)', icon: '₿', desc: 'Scalping rápido de rupturas e impulsos' },
    EURUSDm: { label: 'Euro / Dólar (EUR)', icon: '€', desc: 'Forex de alta liquidez y bajo spread' },
    XAUUSDm: { label: 'Oro (XAUUSD)', icon: '🥇', desc: 'Metales con alta volatilidad y trailing' },
  };

  return (
    <div className="symbol-performance-container" style={{ padding: '16px' }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '16px' }}>
        {Object.entries(stats).map(([symbol, data]) => {
          const info = symbolNames[symbol] || { label: symbol, icon: '📈', desc: 'Activo de trading' };
          const winRate = data.total > 0 ? (data.wins / data.total) * 100 : 0;
          const isProfit = data.pnl >= 0;

          return (
            <div
              key={symbol}
              className="glass-panel"
              style={{
                background: 'rgba(255, 255, 255, 0.03)',
                borderRadius: '12px',
                border: '1px solid rgba(255, 255, 255, 0.08)',
                padding: '16px',
                display: 'flex',
                flexDirection: 'column',
                gap: '12px',
              }}
            >
              {/* Header */}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <span style={{ fontSize: '20px' }}>{info.icon}</span>
                  <div>
                    <div style={{ fontWeight: 800, fontSize: '14px', color: 'var(--text-main)' }}>{info.label}</div>
                    <div style={{ fontSize: '10px', color: 'var(--text-dim)' }}>{info.desc}</div>
                  </div>
                </div>
                <span
                  style={{
                    fontSize: '11px',
                    fontWeight: 700,
                    padding: '2px 8px',
                    borderRadius: '6px',
                    background: data.total > 0 ? 'rgba(59, 130, 246, 0.15)' : 'rgba(255, 255, 255, 0.05)',
                    color: data.total > 0 ? '#60a5fa' : 'var(--text-dim)',
                  }}
                >
                  {data.total} Trades
                </span>
              </div>

              {/* PnL Big Metric */}
              <div
                style={{
                  background: isProfit ? 'rgba(16, 185, 129, 0.08)' : 'rgba(239, 68, 68, 0.08)',
                  border: `1px solid ${isProfit ? 'rgba(16, 185, 129, 0.2)' : 'rgba(239, 68, 68, 0.2)'}`,
                  borderRadius: '8px',
                  padding: '12px',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                }}
              >
                <div>
                  <div style={{ fontSize: '10px', color: 'var(--text-dim)', fontWeight: 600 }}>BENEFICIO NETO</div>
                  <div
                    style={{
                      fontSize: '20px',
                      fontWeight: 900,
                      color: isProfit ? '#10b981' : '#ef4444',
                      fontFamily: 'var(--font-mono)',
                    }}
                  >
                    {isProfit ? '+' : ''}${data.pnl.toFixed(2)} USD
                  </div>
                  <div style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                    ~{currency} {(data.pnl * rate).toFixed(2)}
                  </div>
                </div>

                <div style={{ textAlign: 'right' }}>
                  <div style={{ fontSize: '10px', color: 'var(--text-dim)', fontWeight: 600 }}>TASA DE ÉXITO</div>
                  <div style={{ fontSize: '18px', fontWeight: 800, color: winRate >= 50 ? '#10b981' : (winRate > 0 ? '#f59e0b' : 'var(--text-dim)') }}>
                    {winRate.toFixed(0)}%
                  </div>
                </div>
              </div>

              {/* Stats Bar */}
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '8px', fontSize: '11px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#10b981' }}>
                  <CheckCircle2 size={13} />
                  <span><strong>{data.wins}</strong> Ganadas (+${data.grossWin.toFixed(2)})</span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px', color: '#ef4444' }}>
                  <XCircle size={13} />
                  <span><strong>{data.losses}</strong> Perdidas (-${data.grossLoss.toFixed(2)})</span>
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
