import React from 'react';
import type { AuditEvent } from '../../types/audit.types';
import type { AuditFilterType } from '../../hooks/useAuditLog';

interface AuditLogTableProps {
  events: AuditEvent[];
  filter: AuditFilterType;
  onFilterChange: (f: AuditFilterType) => void;
}

export const AuditLogTable: React.FC<AuditLogTableProps> = ({ events, filter, onFilterChange }) => {
  return (
    <div className="audit-table-container">
      <div className="audit-toolbar">
        <span className="audit-toolbar-label">Filtro de Evaluaciones:</span>
        <div className="audit-filters">
          <button
            type="button"
            className={`filter-btn ${filter === 'all' ? 'active' : ''}`}
            onClick={() => onFilterChange('all')}
          >
            Todos
          </button>
          <button
            type="button"
            className={`filter-btn ${filter === 'approved' ? 'active' : ''}`}
            onClick={() => onFilterChange('approved')}
          >
            Aprobados
          </button>
          <button
            type="button"
            className={`filter-btn ${filter === 'rejected' ? 'active' : ''}`}
            onClick={() => onFilterChange('rejected')}
          >
            Filtrados
          </button>
        </div>
      </div>

      <div className="table-responsive compact-table-wrap">
        <table className="custom-table">
          <thead>
            <tr>
              <th>HORA</th>
              <th>PAR</th>
              <th>DECISIÓN</th>
              <th>SCORE</th>
              <th>CONFIANZA</th>
              <th>PRECIO</th>
              <th>RSI / MACD</th>
              <th>MOTIVO DETALLADO / REGLAS</th>
            </tr>
          </thead>
          <tbody>
            {events.length === 0 ? (
              <tr>
                <td colSpan={8} className="text-center text-muted" style={{ textAlign: 'center', padding: '16px' }}>
                  No hay registros de auditoría para el filtro seleccionado.
                </td>
              </tr>
            ) : (
              events.slice(0, 30).map((e, idx) => {
                const isApproved = e.approved === 1 || e.approved === true;
                const timeStr = e.created_at ? e.created_at.split(' ')[1] || e.created_at : '--:--';
                return (
                  <tr key={`${e.created_at}-${idx}`}>
                    <td>{timeStr}</td>
                    <td><strong>{e.symbol}</strong></td>
                    <td>
                      <span className={`side-badge ${isApproved ? 'long' : 'short'}`}>
                        {isApproved ? 'APROBADO' : 'BLOQUEADO'}
                      </span>
                    </td>
                    <td style={{ fontWeight: 700, color: e.decision_score >= 75 ? 'var(--color-green)' : 'var(--text-muted)' }}>
                      {Number(e.decision_score).toFixed(1)}
                    </td>
                    <td>{(e.confidence || 'media').toUpperCase()}</td>
                    <td>${Number(e.close_price).toFixed(e.close_price > 100 ? 2 : 4)}</td>
                    <td>
                      {e.rsi ? Number(e.rsi).toFixed(1) : '—'} / {e.macd ? Number(e.macd).toFixed(4) : '—'}
                    </td>
                    <td className="reason-cell" title={e.reason || 'Sin detalles'}>
                      {e.reason || 'Evaluación de condiciones'}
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
