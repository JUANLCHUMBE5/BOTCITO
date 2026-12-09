import React from 'react';
import { ShieldCheck, Crosshair } from 'lucide-react';
import type { OpenPosition } from '../../types/bot.types';

interface PositionsTableProps {
  positions: OpenPosition[];
  selectedSymbol?: string;
  onSelectSymbol: (symbol: string) => void;
}

export const PositionsTable: React.FC<PositionsTableProps> = ({ positions, selectedSymbol, onSelectSymbol }) => {
  if (!positions || positions.length === 0) {
    return (
      <div className="table-empty-state">
        <Crosshair size={22} style={{ color: 'var(--primary-orange)', marginBottom: 6 }} />
        <span>No hay posiciones abiertas en este momento. Buscando oportunidad óptima de entrada...</span>
      </div>
    );
  }

  return (
    <div className="table-responsive compact-table-wrap">
      <table className="custom-table">
        <thead>
          <tr>
            <th>SÍMBOLO</th>
            <th>LADO & LOTAJE</th>
            <th>SETUP IA</th>
            <th>ENTRADA</th>
            <th>PRECIO ACTUAL</th>
            <th>PROTECCIÓN & CICLO</th>
            <th>RIESGO MAX (USD)</th>
            <th>MARGEN USADO</th>
            <th>PNL FLOTANTE</th>
          </tr>
        </thead>
        <tbody>
          {positions.map((p, idx) => {
            const isLong = p.side === 'LONG';
            const pnlClass = p.pnl >= 0 ? 'pnl-positive' : 'pnl-negative';
            const protectionText = p.protection_state || (p.trailing_sl ? 'Trailing Activo 🎯' : 'SL Inicial 🛑');
            const setupName = p.setup_name ? p.setup_name.toUpperCase() : '—';
            const isSelected = p.symbol === selectedSymbol;

            return (
              <tr
                key={`${p.symbol}-${idx}`}
                onClick={() => onSelectSymbol(p.symbol)}
                title={`Clic para ver ${p.symbol} en el gráfico`}
                style={{
                  cursor: 'pointer',
                  background: isSelected ? 'rgba(249, 115, 22, 0.08)' : undefined,
                }}
              >
                <td>
                  <span
                    className={`symbol-tab ${isSelected ? 'active' : ''}`}
                    style={{ display: 'inline-block', padding: '2px 8px' }}
                  >
                    <strong>{p.symbol}</strong>
                  </span>
                  {p.opened_at && <div style={{ fontSize: '10px', color: 'var(--text-dim)', marginTop: 2 }}>{new Date(p.opened_at).toLocaleString()}</div>}
                </td>
                <td>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                    <span className={`side-badge ${isLong ? 'long' : 'short'}`}>
                      {p.side} · {p.quantity.toFixed(2)} lotes
                    </span>
                    <span style={{ fontSize: '9.5px', color: 'var(--text-dim)' }}>
                      Cuenta 1:{p.account_leverage || 2000}
                    </span>
                  </div>
                </td>
                <td>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                    <span className="tag-pill tag-active" style={{ fontWeight: 700 }}>
                      {setupName}
                    </span>
                    {p.entry_reason ? (
                      <span style={{ fontSize: '9.5px', color: 'var(--text-muted)', maxWidth: 160, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={p.entry_reason}>
                        {p.entry_reason}
                      </span>
                    ) : null}
                  </div>
                </td>
                <td>${p.entry_price.toFixed(p.entry_price > 100 ? 2 : 4)}</td>
                <td>${p.current_price.toFixed(p.current_price > 100 ? 2 : 4)}</td>
                <td>
                  <span className="tag-pill" style={{ background: '#f0fdf4', color: '#166534', borderColor: '#bbf7d0', fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                    <ShieldCheck size={11} />
                    {protectionText}
                  </span>
                </td>
                <td>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                    <span style={{ color: 'var(--color-red)', fontWeight: 700 }}>
                      {p.max_loss_usd ? `-$${p.max_loss_usd.toFixed(2)}` : (p.sl ? `$${p.sl.toFixed(2)}` : '—')}
                    </span>
                    {p.account_risk_pct ? (
                      <span style={{ fontSize: '9.5px', color: 'var(--text-dim)' }}>
                        {p.account_risk_pct.toFixed(2)}% cuenta
                      </span>
                    ) : null}
                  </div>
                </td>
                <td>
                  <span style={{ fontWeight: 600 }}>
                    ${(p.margin_used || 0).toFixed(2)} USD
                  </span>
                </td>
                <td className={pnlClass} style={{ fontWeight: 800, fontSize: '12px' }}>
                  {p.pnl >= 0 ? '+' : ''}${p.pnl.toFixed(2)} ({p.pnl_pct.toFixed(2)}%)
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};
