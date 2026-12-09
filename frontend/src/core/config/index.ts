/**
 * Global application constants and configuration.
 */

export const APP_CONFIG = {
  TITLE: 'Nexus Quantum Trading Terminal',
  VERSION: '2.0.0',
  DEFAULT_SYMBOL: 'BTCUSDTm',
  DEFAULT_TIMEFRAME: '5m',
  DEFAULT_POLL_INTERVAL_MS: 1000,
  SLOW_POLL_INTERVAL_MS: 2500,
  MAX_HISTORY_ITEMS: 200,
} as const;
