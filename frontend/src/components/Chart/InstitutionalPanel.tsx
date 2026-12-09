import React from 'react';
import { Target, ChevronDown, ChevronUp, CheckCircle2, AlertTriangle, XCircle, TrendingUp, TrendingDown, Eye, EyeOff } from 'lucide-react';
import type {
  InstitutionalSetup,
} from '../../types/market.types';

export interface OverlayVisibility {
  showFvg: boolean;
  showEq50: boolean;
  showPoc: boolean;
  showVolumeImbalance: boolean;
}

export interface InstitutionalPanelProps {
  setups: InstitutionalSetup[];
  symbol?: string;
  timeframe?: string;
  currentPrice?: number;
  visibility?: OverlayVisibility;
  onToggleVisibility?: (key: keyof OverlayVisibility) => void;
  onSelectSetup?: (setup: InstitutionalSetup) => void;
  selectedSetupId?: string | null;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
}

/**
 * Renders status badge with appropriate styling and color coding:
 * - "Esperando Retesteo" (amber/yellow)
 * - "Gatillo Confirmado" (emerald green)
 * - "Idea Muerta/Invalidada" (crimson red / strikethrough)
 */
export const SetupStatusBadge: React.FC<{
  state: string;
  label?: string;
}> = ({ state, label }) => {
  const normalized = (state || label || '').toLowerCase();

  const isTriggered =
    normalized.includes('gatillo') ||
    normalized.includes('confirmado') ||
    normalized.includes('trigger_confirmed');

  const isInvalidated =
    normalized.includes('muerta') ||
    normalized.includes('invalidada') ||
    normalized.includes('invalidated');

  const isWaiting =
    normalized.includes('retesteo') ||
    normalized.includes('esperando') ||
    normalized.includes('waiting');

  let badgeStyle: React.CSSProperties = {
    display: 'inline-flex',
    alignItems: 'center',
    gap: '5px',
    padding: '3px 9px',
    borderRadius: '6px',
    fontSize: '11px',
    fontWeight: 700,
    fontFamily: 'var(--font-mono, monospace)',
    transition: 'all 0.2s ease',
  };

  if (isTriggered) {
    badgeStyle = {
      ...badgeStyle,
      background: '#ecfdf5',
      color: '#059669',
      border: '1px solid #a7f3d0',
      boxShadow: '0 0 10px rgba(5, 150, 105, 0.28)',
    };
    return (
      <span style={badgeStyle} title="Disparador activado a favor de la tendencia">
        <CheckCircle2 size={12} className="animate-pulse" />
        <span>Gatillo Confirmado</span>
      </span>
    );
  }

  if (isInvalidated) {
    badgeStyle = {
      ...badgeStyle,
      background: '#fef2f2',
      color: '#dc2626',
      border: '1px solid #fecaca',
      textDecoration: 'line-through',
      opacity: 0.85,
    };
    return (
      <span style={badgeStyle} title="Setup invalidado por rompimiento en contra">
        <XCircle size={12} />
        <span>Idea Muerta/Invalidada</span>
      </span>
    );
  }

  if (isWaiting) {
    badgeStyle = {
      ...badgeStyle,
      background: '#fffbeb',
      color: '#d97706',
      border: '1px solid #fde68a',
    };
    return (
      <span style={badgeStyle} title="Esperando regreso del precio a la zona institucional">
        <span
          style={{
            width: '6px',
            height: '6px',
            borderRadius: '50%',
            background: '#d97706',
            boxShadow: '0 0 6px #d97706',
            display: 'inline-block',
          }}
        />
        <span>Esperando Retesteo</span>
      </span>
    );
  }

  // Generic fallback
  return (
    <span
      style={{
        ...badgeStyle,
        background: '#eff6ff',
        color: '#2563eb',
        border: '1px solid #bfdbfe',
      }}
    >
      <AlertTriangle size={12} />
      <span>{label || state || 'En Análisis'}</span>
    </span>
  );
};

export const InstitutionalPanel: React.FC<InstitutionalPanelProps> = ({
  setups,
  symbol = 'BTCUSDTm',
  currentPrice = 0,
  visibility = {
    showFvg: true,
    showEq50: true,
    showPoc: true,
    showVolumeImbalance: true,
  },
  onToggleVisibility,
  onSelectSetup,
  selectedSetupId,
  collapsed = false,
  onToggleCollapse,
}) => {
  const activeCount = (setups || []).filter(
    (s) =>
      !String(s.state || '').toLowerCase().includes('invalid') &&
      !String(s.state_label || '').toLowerCase().includes('invalid')
  ).length;

  return (
    <div
      className="institutional-panel"
      style={{
        background: '#ffffff',
        border: '1px solid var(--border-color, #e2e8f0)',
        borderRadius: '8px',
        overflow: 'hidden',
        boxShadow: '0 1px 3px rgba(0,0,0,0.04)',
        marginTop: '8px',
      }}
    >
      {/* Panel Header */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '8px 14px',
          background: '#f8fafc',
          borderBottom: collapsed ? 'none' : '1px solid var(--border-color, #e2e8f0)',
          userSelect: 'none',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              width: '24px',
              height: '24px',
              borderRadius: '6px',
              background: 'rgba(255, 122, 0, 0.1)',
              color: 'var(--primary-orange, #ff7a00)',
            }}
          >
            <Target size={14} />
          </div>
          <div>
            <span
              style={{
                fontSize: '12px',
                fontWeight: 800,
                color: 'var(--text-main, #0f172a)',
                fontFamily: 'var(--font-display, sans-serif)',
                letterSpacing: '0.4px',
              }}
            >
              RADAR INSTITUCIONAL SMC / ICT
            </span>
            <span
              style={{
                marginLeft: '8px',
                fontSize: '10px',
                fontWeight: 700,
                padding: '1px 6px',
                borderRadius: '10px',
                background: activeCount > 0 ? '#ecfdf5' : '#f1f5f9',
                color: activeCount > 0 ? '#059669' : '#64748b',
                border: `1px solid ${activeCount > 0 ? '#a7f3d0' : '#e2e8f0'}`,
              }}
            >
              {activeCount} {activeCount === 1 ? 'setup activo' : 'setups activos'}
            </span>
            {currentPrice > 0 && (
              <span
                style={{
                  marginLeft: '6px',
                  fontSize: '10px',
                  fontFamily: 'var(--font-mono, monospace)',
                  color: 'var(--text-muted, #64748b)',
                }}
              >
                ${currentPrice.toFixed(currentPrice > 100 ? 2 : 4)}
              </span>
            )}
          </div>
        </div>

        {/* Quick Layer Toggles & Collapse Button */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          {onToggleVisibility && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
              <button
                type="button"
                onClick={() => onToggleVisibility('showFvg')}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '3px',
                  padding: '2px 7px',
                  borderRadius: '4px',
                  fontSize: '10px',
                  fontWeight: 700,
                  cursor: 'pointer',
                  background: visibility.showFvg ? 'rgba(16, 185, 129, 0.12)' : '#f1f5f9',
                  color: visibility.showFvg ? '#059669' : '#94a3b8',
                  border: `1px solid ${visibility.showFvg ? '#a7f3d0' : '#e2e8f0'}`,
                }}
                title="Mostrar/Ocultar Franjas FVG en Canvas"
              >
                {visibility.showFvg ? <Eye size={10} /> : <EyeOff size={10} />}
                <span>FVG</span>
              </button>

              <button
                type="button"
                onClick={() => onToggleVisibility('showEq50')}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '3px',
                  padding: '2px 7px',
                  borderRadius: '4px',
                  fontSize: '10px',
                  fontWeight: 700,
                  cursor: 'pointer',
                  background: visibility.showEq50 ? 'rgba(56, 189, 248, 0.15)' : '#f1f5f9',
                  color: visibility.showEq50 ? '#0284c7' : '#94a3b8',
                  border: `1px solid ${visibility.showEq50 ? '#7dd3fc' : '#e2e8f0'}`,
                }}
                title="Mostrar/Ocultar Línea 50% Equilibrium en Canvas"
              >
                {visibility.showEq50 ? <Eye size={10} /> : <EyeOff size={10} />}
                <span>50% Eq</span>
              </button>

              <button
                type="button"
                onClick={() => onToggleVisibility('showPoc')}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '3px',
                  padding: '2px 7px',
                  borderRadius: '4px',
                  fontSize: '10px',
                  fontWeight: 700,
                  cursor: 'pointer',
                  background: visibility.showPoc ? 'rgba(234, 179, 8, 0.15)' : '#f1f5f9',
                  color: visibility.showPoc ? '#b45309' : '#94a3b8',
                  border: `1px solid ${visibility.showPoc ? '#fde68a' : '#e2e8f0'}`,
                }}
                title="Mostrar/Ocultar Línea POC e Histograma de Volumen"
              >
                {visibility.showPoc ? <Eye size={10} /> : <EyeOff size={10} />}
                <span>POC</span>
              </button>

              <button
                type="button"
                onClick={() => onToggleVisibility('showVolumeImbalance')}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '3px',
                  padding: '2px 7px',
                  borderRadius: '4px',
                  fontSize: '10px',
                  fontWeight: 700,
                  cursor: 'pointer',
                  background: visibility.showVolumeImbalance ? 'rgba(168, 85, 247, 0.12)' : '#f1f5f9',
                  color: visibility.showVolumeImbalance ? '#9333ea' : '#94a3b8',
                  border: `1px solid ${visibility.showVolumeImbalance ? '#d8b4fe' : '#e2e8f0'}`,
                }}
                title="Mostrar/Ocultar Franjas de Volume Imbalance M15"
              >
                {visibility.showVolumeImbalance ? <Eye size={10} /> : <EyeOff size={10} />}
                <span>VI M15</span>
              </button>
            </div>
          )}

          {onToggleCollapse && (
            <button
              type="button"
              onClick={onToggleCollapse}
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                width: '24px',
                height: '24px',
                background: 'transparent',
                border: 'none',
                color: 'var(--text-muted, #64748b)',
                cursor: 'pointer',
              }}
              title={collapsed ? 'Desplegar panel' : 'Colapsar panel'}
            >
              {collapsed ? <ChevronDown size={14} /> : <ChevronUp size={14} />}
            </button>
          )}
        </div>
      </div>

      {/* Panel Content (Active Setups Cards) */}
      {!collapsed && (
        <div
          style={{
            padding: '10px 12px',
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
            gap: '10px',
            maxHeight: '260px',
            overflowY: 'auto',
          }}
        >
          {(!setups || setups.length === 0) ? (
            <div
              style={{
                gridColumn: '1 / -1',
                padding: '18px',
                textAlign: 'center',
                color: 'var(--text-dim, #94a3b8)',
                fontSize: '12px',
              }}
            >
              Buscando formaciones institucionales activas en {symbol}...
            </div>
          ) : (
            setups.map((setup, sIdx) => {
              const setupId = setup.id || setup.setup_id || `setup_${sIdx}`;
              const isSelected = selectedSetupId === setupId;
              const dir = (setup.direction || 'LONG').toUpperCase();
              const isLong = dir === 'LONG';
              const setupCode = setup.setup_code || setup.setup_type || `SETUP_${sIdx + 1}`;
              const setupName = setup.name || setupCode.replace('SETUP_', 'S');
              const state = setup.state || setup.state_label || 'Esperando Retesteo';
              const stateLabel = setup.state_label || setup.state || 'Esperando Retesteo';

              // Defensive level extraction supporting both nested levels.* and flat schemas
              const fvgTop = setup.levels?.fvg_top ?? setup.fvg_top ?? (setupCode.includes('FVG') ? setup.zone_high : undefined);
              const fvgBottom = setup.levels?.fvg_bottom ?? setup.fvg_bottom ?? (setupCode.includes('FVG') ? setup.zone_low : undefined);
              const eq50 = setup.levels?.eq_50 ?? setup.eq_50;
              const pocPrice = setup.levels?.poc_price ?? setup.poc_price;
              const viTop = setup.levels?.vi_top ?? setup.vi_top ?? (setupCode.includes('VOLUME_IMBALANCE') ? setup.zone_high : undefined);
              const viBottom = setup.levels?.vi_bottom ?? setup.vi_bottom ?? (setupCode.includes('VOLUME_IMBALANCE') ? setup.zone_low : undefined);
              const entryPrice = setup.levels?.entry_price ?? setup.entry_price;
              const stopLoss = setup.levels?.stop_loss ?? setup.stop_loss;

              return (
                <div
                  key={setupId}
                  onClick={() => onSelectSetup && onSelectSetup(setup)}
                  style={{
                    background: isSelected ? 'rgba(255, 122, 0, 0.04)' : '#ffffff',
                    border: `1px solid ${isSelected ? 'var(--primary-orange, #ff7a00)' : '#e2e8f0'}`,
                    borderRadius: '6px',
                    padding: '9px 11px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '7px',
                    cursor: onSelectSetup ? 'pointer' : 'default',
                    transition: 'all 0.15s ease',
                  }}
                >
                  {/* Card Header */}
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <span
                        style={{
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: '2px',
                          padding: '1px 5px',
                          borderRadius: '4px',
                          fontSize: '10px',
                          fontWeight: 800,
                          background: isLong ? '#ecfdf5' : '#fef2f2',
                          color: isLong ? '#059669' : '#dc2626',
                          border: `1px solid ${isLong ? '#a7f3d0' : '#fecaca'}`,
                        }}
                      >
                        {isLong ? <TrendingUp size={10} /> : <TrendingDown size={10} />}
                        {dir}
                      </span>

                      <span
                        style={{
                          fontSize: '10px',
                          fontWeight: 700,
                          background: '#f1f5f9',
                          color: '#475569',
                          padding: '1px 5px',
                          borderRadius: '4px',
                        }}
                      >
                        {setup.timeframe || 'M5'}
                      </span>

                      <span
                        style={{
                          fontSize: '11px',
                          fontWeight: 800,
                          color: 'var(--text-main, #0f172a)',
                          whiteSpace: 'nowrap',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          maxWidth: '130px',
                        }}
                        title={setupName}
                      >
                        {setupName}
                      </span>
                    </div>

                    <SetupStatusBadge state={state} label={stateLabel} />
                  </div>

                  {/* Level Metrics */}
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: 'repeat(2, 1fr)',
                      gap: '4px',
                      fontSize: '10.5px',
                      fontFamily: 'var(--font-mono, monospace)',
                      background: '#f8fafc',
                      padding: '5px 7px',
                      borderRadius: '4px',
                      border: '1px solid #edf2f7',
                    }}
                  >
                    {/* Setup 1: FVG bounds */}
                    {fvgTop !== undefined && fvgBottom !== undefined && (
                      <div>
                        <span style={{ color: '#64748b' }}>FVG: </span>
                        <span style={{ fontWeight: 700, color: '#059669' }}>
                          ${fvgBottom.toFixed(2)} - ${fvgTop.toFixed(2)}
                        </span>
                      </div>
                    )}

                    {/* Setup 2: 50% Eq */}
                    {eq50 !== undefined && (
                      <div>
                        <span style={{ color: '#64748b' }}>50% Eq: </span>
                        <span style={{ fontWeight: 700, color: '#0284c7' }}>
                          ${eq50.toFixed(2)}
                        </span>
                      </div>
                    )}

                    {/* Setup 3: POC */}
                    {pocPrice !== undefined && (
                      <div>
                        <span style={{ color: '#64748b' }}>POC: </span>
                        <span style={{ fontWeight: 700, color: '#b45309' }}>
                          ${pocPrice.toFixed(2)}
                        </span>
                      </div>
                    )}

                    {/* Setup 4: Volume Imbalance */}
                    {viTop !== undefined && viBottom !== undefined && (
                      <div>
                        <span style={{ color: '#64748b' }}>VI: </span>
                        <span style={{ fontWeight: 700, color: '#9333ea' }}>
                          ${viBottom.toFixed(2)} - ${viTop.toFixed(2)}
                        </span>
                      </div>
                    )}

                    {/* Entry / Stop Loss */}
                    {entryPrice !== undefined && (
                      <div>
                        <span style={{ color: '#64748b' }}>Entrada: </span>
                        <span style={{ fontWeight: 700 }}>${entryPrice.toFixed(2)}</span>
                      </div>
                    )}
                    {stopLoss !== undefined && (
                      <div>
                        <span style={{ color: '#64748b' }}>SL: </span>
                        <span style={{ fontWeight: 700, color: '#dc2626' }}>${stopLoss.toFixed(2)}</span>
                      </div>
                    )}
                  </div>

                  {/* Invalidation note */}
                  {setup.invalidation_rule && (
                    <div
                      style={{
                        fontSize: '9.5px',
                        color: 'var(--text-muted, #64748b)',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '4px',
                        lineHeight: 1.2,
                      }}
                      title={setup.invalidation_rule}
                    >
                      <span style={{ color: '#dc2626', fontWeight: 800 }}>Regla:</span>
                      <span style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                        {setup.invalidation_rule}
                      </span>
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>
      )}
    </div>
  );
};
