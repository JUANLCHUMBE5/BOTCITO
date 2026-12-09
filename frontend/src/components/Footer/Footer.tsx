import React from 'react';

interface FooterProps {
  lastUpdated: Date;
  pollInterval?: number;
  mt5Connected?: boolean;
  tickAgeSeconds?: number | null;
}

export const Footer: React.FC<FooterProps> = ({
  lastUpdated,
  pollInterval = 1,
  mt5Connected = false,
  tickAgeSeconds,
}) => {
  const tickLabel = mt5Connected && typeof tickAgeSeconds === 'number'
    ? `Tick más antiguo de MT5: ${tickAgeSeconds.toFixed(1)}s`
    : mt5Connected ? 'Tick más antiguo de MT5: sin datos' : 'MT5 sin conexión';

  return (
    <footer className="app-footer">
      <div className="footer-left">
        <span>Auto-refresco: <strong>{pollInterval}s</strong></span>
        <span>•</span>
        <span>Última actualización: {lastUpdated.toLocaleTimeString()}</span>
        <span>•</span>
        <span><strong>{tickLabel}</strong></span>
      </div>
      <div className="footer-right">
        <span>Nexus Quantum Terminal • Exness MT5 Engine</span>
      </div>
    </footer>
  );
};
