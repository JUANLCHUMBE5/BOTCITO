import React, { useState, useEffect, useRef } from 'react';
import {
  Header,
  KpiTickerBar,
  Footer,
  useBotStatus,
  useBotControls,
} from '../features/bot-control';
import {
  CandleChart,
  TechAnalysisPanel,
  useCandleData,
  useMarketData,
} from '../features/chart-market';
import { PositionsTable } from '../features/positions';
import {
  TradesHistoryTable,
  SymbolPerformance,
  useTradesHistory,
} from '../features/trades';
import { AuditLogTable, useAuditLog } from '../features/audit-log';
import { AIEnginePanel } from '../features/ai-engine';
import { botApi } from '../api/botApi';
import { APP_CONFIG } from '../core/config';

export const DashboardPage: React.FC = () => {
  const [selectedSymbol, setSelectedSymbol] = useState<string>(APP_CONFIG.DEFAULT_SYMBOL);
  const [symbols, setSymbols] = useState<string[]>([APP_CONFIG.DEFAULT_SYMBOL]);
  const [timeframe, setTimeframe] = useState<string>(APP_CONFIG.DEFAULT_TIMEFRAME);
  const [bottomTab, setBottomTab] = useState<'positions' | 'history' | 'performance' | 'audit'>('positions');

  const { status, lastUpdated, refetch: refetchStatus } = useBotStatus(APP_CONFIG.DEFAULT_POLL_INTERVAL_MS);
  const { market, aiEval } = useMarketData(selectedSymbol, APP_CONFIG.DEFAULT_POLL_INTERVAL_MS);
  const { candles } = useCandleData(selectedSymbol, timeframe, APP_CONFIG.SLOW_POLL_INTERVAL_MS);
  const { trades } = useTradesHistory(APP_CONFIG.SLOW_POLL_INTERVAL_MS);
  const { events, filter, setFilter } = useAuditLog(selectedSymbol, APP_CONFIG.SLOW_POLL_INTERVAL_MS);
  const { togglePause, forceClose, changeProfile, changeStrategyMode, submitting } = useBotControls(refetchStatus);

  const statusSymbolsKey = status?.symbols?.join(',') ?? '';
  // Sync available symbols from API or status
  useEffect(() => {
    botApi.getSymbols().then((res) => {
      if (res.symbols && res.symbols.length > 0) {
        setSymbols(res.symbols);
        if (!res.symbols.includes(selectedSymbol)) {
          setSelectedSymbol(res.symbols[0]);
        }
      }
    }).catch(() => {
      if (status?.symbols && status.symbols.length > 0) {
        setSymbols(status.symbols);
      }
    });
  }, [statusSymbolsKey]);

  const chartSectionRef = useRef<HTMLDivElement | null>(null);
  const currentPrice = market?.snapshot?.price ?? 0;
  const openPositions = status?.open_positions ?? [];
  const activePosition = openPositions.find(position => position.symbol === selectedSymbol) ?? null;

  const handleSelectPositionSymbol = (symbol: string) => {
    setSelectedSymbol(symbol);
    chartSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  return (
    <div className="app-container">
      {/* Top Header */}
      <Header
        status={status}
        selectedSymbol={selectedSymbol}
        selectedTickAge={market?.symbol === selectedSymbol ? market.snapshot.last_tick_age_seconds : null}
        symbols={symbols}
        openSymbols={openPositions.map((p) => p.symbol)}
        onSelectSymbol={setSelectedSymbol}
        onTogglePause={() => togglePause(status?.paused ?? false)}
        onForceClose={forceClose}
        onChangeProfile={changeProfile}
        onChangeStrategyMode={changeStrategyMode}
        submitting={submitting}
      />

      {/* KPI Ticker Bar */}
      <KpiTickerBar
        status={status}
        riskState={market?.snapshot?.risk_state || 'Normal'}
      />

      {/* Main Workspace */}
      <main className="dashboard-workspace">
        {/* Left Column: Candlestick Chart + Tabbed Positions / Leaderboard / Audit Table */}
        <div className="workspace-main">
          <div ref={chartSectionRef}>
            <CandleChart
              candles={candles}
              positions={openPositions}
              symbol={selectedSymbol}
              price={currentPrice}
              timeframe={timeframe}
              onChangeTimeframe={setTimeframe}
              setups={market?.snapshot?.institutional_setups}
            />
          </div>

          <div className="glass-panel bottom-tabs-panel">
            <div className="panel-header tabbed-header">
              <div className="workspace-nav-tabs">
                <button
                  type="button"
                  className={`nav-tab ${bottomTab === 'positions' ? 'active' : ''}`}
                  onClick={() => setBottomTab('positions')}
                >
                  <span>🟢 Posición Activa</span>
                  <span className="panel-badge">{openPositions.length}</span>
                </button>
                <button
                  type="button"
                  className={`nav-tab ${bottomTab === 'history' ? 'active' : ''}`}
                  onClick={() => setBottomTab('history')}
                >
                  <span>📜 Historial de Operaciones</span>
                  <span className="panel-badge">{trades.length}</span>
                </button>
                <button
                  type="button"
                  className={`nav-tab ${bottomTab === 'performance' ? 'active' : ''}`}
                  onClick={() => setBottomTab('performance')}
                >
                  <span>📊 Rendimiento por Activo</span>
                  <span className="panel-badge">{symbols.length}</span>
                </button>
                <button
                  type="button"
                  className={`nav-tab ${bottomTab === 'audit' ? 'active' : ''}`}
                  onClick={() => setBottomTab('audit')}
                >
                  <span>⚙️ Auditoría IA</span>
                </button>
              </div>
            </div>

            <div className="tab-content">
              {bottomTab === 'positions' && (
                <PositionsTable
                  positions={openPositions}
                  selectedSymbol={selectedSymbol}
                  onSelectSymbol={handleSelectPositionSymbol}
                />
              )}
              {bottomTab === 'history' && <TradesHistoryTable trades={trades} />}
              {bottomTab === 'performance' && (
                <SymbolPerformance
                  trades={trades}
                  rate={status?.quote_rate}
                  currency={status?.display_currency}
                />
              )}
              {bottomTab === 'audit' && (
                <AuditLogTable
                  events={events}
                  filter={filter}
                  onFilterChange={setFilter}
                />
              )}
            </div>
          </div>
        </div>

        {/* Right Column: AI Signal Engine + Technical Analysis Panel */}
        <div className="workspace-sidebar">
          <AIEnginePanel
            symbol={selectedSymbol}
            automaticLLM={aiEval?.automatic_llm}
            marketNews={aiEval?.market_news}
            decision={aiEval?.symbol === selectedSymbol ? aiEval.decision : null}
            hasOpenPosition={activePosition !== null}
            openPositionSide={activePosition?.side}
            activePosition={activePosition}
          />
          <TechAnalysisPanel snapshot={market?.snapshot} tradingMode={status?.mode} />
        </div>
      </main>

      {/* Footer */}
      <Footer
        lastUpdated={lastUpdated}
        pollInterval={APP_CONFIG.DEFAULT_POLL_INTERVAL_MS / 1000}
        mt5Connected={status?.mt5_connected === true}
        tickAgeSeconds={status?.last_tick_age_seconds}
      />
    </div>
  );
};

export default DashboardPage;
