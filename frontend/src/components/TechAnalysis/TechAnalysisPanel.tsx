import React, { useState } from 'react';
import type { MarketSnapshot } from '../../types/market.types';

interface TechAnalysisPanelProps {
  snapshot?: MarketSnapshot;
  tradingMode?: string;
}

export const TechAnalysisPanel: React.FC<TechAnalysisPanelProps> = ({ snapshot = {}, tradingMode = 'demo' }) => {
  const [activeTab, setActiveTab] = useState<'mtf' | 'zones' | 'micro' | 'flow'>('mtf');

  const regime = (snapshot.market_regime || 'normal').replace('_', ' ').toUpperCase();
  const is15mAligned = snapshot.trend_15m_aligned === 'True' || snapshot.trend_15m_aligned === true;
  const is1hAligned = snapshot.trend_1h_aligned === 'True' || snapshot.trend_1h_aligned === true;
  const trendLabel = (bull: unknown, bear: unknown) => {
    const yes = (value: unknown) => value === true || value === 'True';
    if (bull == null && bear == null) return 'SIN DATOS';
    if (yes(bull) && yes(bear)) return 'CONFLICTO';
    return yes(bull) ? 'ALCISTA' : yes(bear) ? 'BAJISTA' : 'NEUTRAL';
  };

  const demandProb = snapshot.zone_long_probability ?? 0;
  const demandGrade = snapshot.zone_long_grade ?? 0;
  const supplyProb = snapshot.zone_short_probability ?? 0;
  const supplyGrade = snapshot.zone_short_grade ?? 0;

  const nextLiq = snapshot.next_long_liquidity || snapshot.next_short_liquidity;
  const whaleFlow = snapshot.whale_flow;
  const flowLabels: Record<string, string> = {
    BUY_FLOW_IMPULSE: 'IMPULSO COMPRADOR',
    SELL_FLOW_IMPULSE: 'IMPULSO VENDEDOR',
    NO_IMPULSE: 'SIN IMPULSO CONFIRMADO',
    WARMING_UP: 'FORMANDO LÍNEA BASE',
    UNAVAILABLE: 'FUENTE NO DISPONIBLE',
    STALE: 'DATOS DESACTUALIZADOS',
    BUY_ACTIVITY_PROXY: 'ACTIVIDAD COMPRADORA · PROXY',
    SELL_ACTIVITY_PROXY: 'ACTIVIDAD VENDEDORA · PROXY',
    NO_PROXY_IMPULSE: 'SIN IMPULSO · PROXY',
  };

  return (
    <div className="glass-panel tech-analysis-panel">
      <div className="panel-header compact-header tabbed-sub-header">
        <div className="sub-nav-tabs">
          <button
            type="button"
            className={`sub-tab ${activeTab === 'mtf' ? 'active' : ''}`}
            onClick={() => setActiveTab('mtf')}
          >
            Multi-TF
          </button>
          <button
            type="button"
            className={`sub-tab ${activeTab === 'zones' ? 'active' : ''}`}
            onClick={() => setActiveTab('zones')}
          >
            Zonas SMC
          </button>
          <button
            type="button"
            className={`sub-tab ${activeTab === 'micro' ? 'active' : ''}`}
            onClick={() => setActiveTab('micro')}
          >
            Microestructura
          </button>
          <button
            type="button"
            className={`sub-tab ${activeTab === 'flow' ? 'active' : ''}`}
            onClick={() => setActiveTab('flow')}
          >
            Flujo
          </button>
        </div>
        <span className="tag-pill">{regime}</span>
      </div>

      <div className="tech-tab-content">
        {activeTab === 'mtf' && (
          <div className="mtf-grid-compact">
            <div className="mtf-card">
              <div className="mtf-tf">5 MINUTOS</div>
              <div className="mtf-state">{typeof snapshot.rsi === 'number' ? `RSI ${snapshot.rsi.toFixed(1)}` : 'RSI —'}</div>
              <div className="mtf-sub">Micro-Timeframe</div>
            </div>

            <div className={`mtf-card ${is15mAligned ? 'aligned' : ''}`}>
              <div className="mtf-tf">15 MINUTOS</div>
              <div className="mtf-state">{trendLabel(snapshot.trend_15m_aligned, snapshot.trend_15m_bearish)}</div>
              <div className="mtf-sub">Tendencia</div>
            </div>

            <div className={`mtf-card ${is1hAligned ? 'aligned' : ''}`}>
              <div className="mtf-tf">1 HORA</div>
              <div className="mtf-state">{trendLabel(snapshot.trend_1h_aligned, snapshot.trend_1h_bearish)}</div>
              <div className="mtf-sub">Macro</div>
            </div>
          </div>
        )}

        {activeTab === 'zones' && (
          <div className="zones-content-compact">
            <div className="zone-row">
              <div className="zone-info">
                <span className="zone-label demand">🟢 DEMANDA (LONG)</span>
                <span className="zone-grade">{'🔥'.repeat(demandGrade) || '—'}</span>
              </div>
              <div className="zone-prob-bar-wrapper">
                <div className="zone-prob-bar demand-bar" style={{ width: `${Math.min(100, demandProb)}%` }} />
              </div>
              <div className="zone-metrics">
                <span>{demandProb.toFixed(0)}% Prob</span>
                <span>{snapshot.zone_long_price ? `Soporte: $${Number(snapshot.zone_long_price).toFixed(2)}` : '—'}</span>
              </div>
            </div>

            <div className="zone-row">
              <div className="zone-info">
                <span className="zone-label supply">🔴 OFERTA (SHORT)</span>
                <span className="zone-grade">{'🔥'.repeat(supplyGrade) || '—'}</span>
              </div>
              <div className="zone-prob-bar-wrapper">
                <div className="zone-prob-bar supply-bar" style={{ width: `${Math.min(100, supplyProb)}%` }} />
              </div>
              <div className="zone-metrics">
                <span>{supplyProb.toFixed(0)}% Prob</span>
                <span>{snapshot.zone_short_price ? `Resist: $${Number(snapshot.zone_short_price).toFixed(2)}` : '—'}</span>
              </div>
            </div>

            <div className="compact-liq">
              <div className="liq-title">Próxima Liquidez Clave</div>
              <div className="liq-data">
                {nextLiq ? `Nivel en $${Number(nextLiq).toFixed(2)}` : 'Fluidez de liquidez normal'}
              </div>
            </div>
          </div>
        )}

        {activeTab === 'micro' && (
          <div className="micro-stats-grid-compact">
            <div className="micro-stat-item">
              <span className="stat-label">Volatilidad ATR</span>
              <span className="stat-value">{((snapshot.atr_pct || 0) * 100).toFixed(3)}%</span>
            </div>
            <div className="micro-stat-item">
              <span className="stat-label">Ratio Volumen</span>
              <span className="stat-value">{typeof snapshot.volume_ratio === 'number' ? `${snapshot.volume_ratio.toFixed(2)}x` : '—'}</span>
            </div>
            <div className="micro-stat-item">
              <span className="stat-label">Sesión Horaria</span>
              <span className="stat-value">{snapshot.session_direction || 'NEUTRAL'}</span>
            </div>
            <div className="micro-stat-item">
              <span className="stat-label">Cont. Sesión</span>
              <span className="stat-value">{typeof snapshot.session_continuation_probability === 'number' ? `${snapshot.session_continuation_probability.toFixed(0)}%` : '—'}</span>
            </div>
          </div>
        )}

        {activeTab === 'flow' && (
          <div className="zones-content-compact">
            <div className="compact-liq">
              <div className="liq-title">Flujo agresor · modo {tradingMode.toUpperCase()}</div>
              <div className="liq-data">
                {flowLabels[whaleFlow?.status || ''] || 'ESPERANDO DATOS'}
                {whaleFlow?.provider ? ` · ${whaleFlow.provider}` : ''}
              </div>
              <div className="mtf-sub">
                {whaleFlow?.reason || 'El detector todavía no publicó una lectura.'}
              </div>
              {whaleFlow?.provider === 'Binance Spot' ? (
                <div className="micro-stats-grid-compact" style={{ marginTop: 10 }}>
                  <div className="micro-stat-item">
                    <span className="stat-label">Compra agresora</span>
                    <span className="stat-value">{(whaleFlow.buy_pressure_pct ?? 50).toFixed(1)}%</span>
                  </div>
                  <div className="micro-stat-item">
                    <span className="stat-label">Volumen vs base</span>
                    <span className="stat-value">{whaleFlow.volume_multiple == null ? '—' : `${whaleFlow.volume_multiple.toFixed(2)}x`}</span>
                  </div>
                  <div className="micro-stat-item">
                    <span className="stat-label">Cambio precio</span>
                    <span className="stat-value">{(whaleFlow.price_change_pct ?? 0).toFixed(4)}%</span>
                  </div>
                  <div className="micro-stat-item">
                    <span className="stat-label">Libro ±</span>
                    <span className="stat-value">{whaleFlow.book_imbalance == null ? '—' : `${(whaleFlow.book_imbalance * 100).toFixed(1)}%`}</span>
                  </div>
                  <div className="micro-stat-item">
                    <span className="stat-label">Órdenes grandes*</span>
                    <span className="stat-value">{whaleFlow.large_trade_count ?? 0}</span>
                  </div>
                  <div className="micro-stat-item">
                    <span className="stat-label">Ventana</span>
                    <span className="stat-value">{whaleFlow.window_seconds ?? 30}s</span>
                  </div>
                </div>
              ) : (
                <div className="micro-stats-grid-compact" style={{ marginTop: 10 }}>
                  <div className="micro-stat-item">
                    <span className="stat-label">Volumen MT5</span>
                    <span className="stat-value">{(whaleFlow?.volume_ratio ?? 0).toFixed(2)}x</span>
                  </div>
                  <div className="micro-stat-item">
                    <span className="stat-label">Desequilibrio libro</span>
                    <span className="stat-value">{whaleFlow?.book_imbalance == null ? '—' : `${(whaleFlow.book_imbalance * 100).toFixed(1)}%`}</span>
                  </div>
                  <div className="micro-stat-item">
                    <span className="stat-label">Confianza</span>
                    <span className="stat-value">{whaleFlow?.confidence || '—'}</span>
                  </div>
                </div>
              )}
              {whaleFlow?.broker_proxy && (
                <div className="mtf-sub" style={{ marginTop: 8 }}>
                  Proxy MT5: {flowLabels[whaleFlow.broker_proxy.status || ''] || 'sin lectura'} · no representa volumen global.
                </div>
              )}
              <div className="mtf-sub" style={{ marginTop: 8 }}>
                *Umbral heurístico, no identifica al operador. Solo informa; no aprueba ni abre operaciones.
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
