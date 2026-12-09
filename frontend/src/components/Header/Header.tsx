import React from 'react';
import { Zap, Pause, Play, Flame, Radio } from 'lucide-react';
import type { BotStatus, BotProfile, StrategyMode } from '../../types/bot.types';

interface HeaderProps {
  status: BotStatus | null;
  selectedSymbol: string;
  selectedTickAge?: number | null;
  symbols: string[];
  openSymbols?: string[];
  onSelectSymbol: (symbol: string) => void;
  onTogglePause: () => void;
  onForceClose: () => void;
  onChangeProfile: (profile: BotProfile) => void;
  onChangeStrategyMode: (mode: StrategyMode) => void;
  submitting: boolean;
}

export const Header: React.FC<HeaderProps> = ({
  status,
  selectedSymbol,
  selectedTickAge,
  symbols,
  openSymbols = [],
  onSelectSymbol,
  onTogglePause,
  onForceClose,
  onChangeProfile,
  onChangeStrategyMode,
  submitting,
}) => {
  const isPaused = status?.paused ?? false;
  const mode = (status?.mode || 'demo').toUpperCase();
  const exchange = (status?.exchange || 'exness').toUpperCase();
  const strategyMode = status?.strategy_mode || 'hybrid_auto';
  const mt5Connected = status?.mt5_connected === true;
  const tickAge = selectedTickAge;
  const hasTick = mt5Connected && typeof tickAge === 'number';
  const tickFresh = hasTick && tickAge <= 5;
  const tickBlocksEntry = hasTick && tickAge > 15;
  const tickLabel = tickFresh
    ? 'TICK OK'
    : tickBlocksEntry ? 'TICK ATRASADO' : 'TICK LENTO';
  const connectionLabel = !mt5Connected
    ? `${exchange} · MT5 DESCONECTADO`
    : hasTick
      ? `${selectedSymbol} · ${tickLabel} · ${tickAge.toFixed(1)}s`
      : `${selectedSymbol} · ESPERANDO TICK`;

  const openSet = new Set(openSymbols);

  return (
    <div className="header-wrapper">
      <header className="app-header">
        <div className="header-left">
          <div className="brand-logo">
            <div className="logo-badge">
              <Zap className="logo-icon-svg" size={18} />
            </div>
            <div className="brand-text">
              <span className="brand-title">NEXUS QUANTUM</span>
              <span className="brand-subtitle">AI Multi-Strategy Engine</span>
            </div>
          </div>

          <div className={`connection-badge ${isPaused ? 'paused' : ''}`}>
            <span className="pulse-dot" />
            <span className="status-text">{isPaused ? 'PAUSADO' : 'EN EJECUCIÓN'}</span>
          </div>

          <div
            className="tag-badge"
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 4,
              background: tickFresh ? '#f0fdf4' : tickBlocksEntry ? '#fef2f2' : '#fff7ed',
              color: tickFresh ? '#166534' : tickBlocksEntry ? '#991b1b' : '#c2410c',
              borderColor: tickFresh ? '#bbf7d0' : tickBlocksEntry ? '#fecaca' : '#fed7aa',
              fontWeight: 700,
            }}
            title="Antigüedad del último precio de MT5 para el mercado seleccionado"
          >
            <Radio size={11} className={tickFresh ? 'animate-pulse' : ''} />
            <span>{connectionLabel}</span>
          </div>

          <div className={`tag-badge mode-badge ${mode === 'REAL' ? 'mode-real' : 'mode-paper'}`}>
            {mode}
          </div>
        </div>

        <div className="header-right">
          <div className="quick-controls">
            <button
              type="button"
              className="btn btn-action"
              onClick={onTogglePause}
              disabled={submitting}
              title="Pausar o Reanudar Bot"
            >
              {isPaused ? <Play size={13} /> : <Pause size={13} />}
              <span>{isPaused ? 'Reanudar' : 'Pausar'}</span>
            </button>

            <button
              type="button"
              className="btn btn-danger"
              onClick={onForceClose}
              disabled={submitting}
              title="Forzar Cierre Inmediato"
            >
              <Flame size={13} />
              <span>Forzar Cierre</span>
            </button>

            <div className="profile-select-wrapper">
              <label htmlFor="strategy-select">Estrategia:</label>
              <select
                id="strategy-select"
                className="custom-select"
                value={strategyMode}
                onChange={(e) => onChangeStrategyMode(e.target.value as StrategyMode)}
                disabled={submitting}
                style={{ fontWeight: 700 }}
              >
                <option value="hybrid_auto">⚡ Híbrido Auto</option>
                <option value="adaptive_grid">📊 Grid Adaptativo</option>
                <option value="scalper_smc">🚀 Scalper SMC</option>
                <option value="conservative">🛡️ Conservador</option>
              </select>
            </div>

            <div className="profile-select-wrapper">
              <label htmlFor="profile-select">Perfil:</label>
              <select
                id="profile-select"
                className="custom-select"
                value={status?.profile || 'conservador'}
                onChange={(e) => onChangeProfile(e.target.value as BotProfile)}
                disabled={submitting}
              >
                <option value="conservador">Normal</option>
                <option value="agresivo">Agresivo</option>
              </select>
            </div>
          </div>
        </div>
      </header>

      <nav className="market-watchlist-bar" aria-label="Mercados activos">
        <span className="watchlist-label">MERCADOS ({symbols.length})</span>
        <div className="symbol-tabs">
          {symbols.map((sym) => {
            const hasOpen = openSet.has(sym);
            return (
              <button
                key={sym}
                type="button"
                className={`symbol-tab ${sym === selectedSymbol ? 'active' : ''} ${hasOpen ? 'has-position' : ''}`}
                onClick={() => onSelectSymbol(sym)}
                title={hasOpen ? `${sym} (Posición abierta)` : sym}
              >
                {hasOpen && <span className="pos-dot" />}
                {sym}
              </button>
            );
          })}
        </div>
      </nav>
    </div>
  );
};
