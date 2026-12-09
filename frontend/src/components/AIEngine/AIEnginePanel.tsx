import React, { useState } from 'react';
import { ShieldAlert, Sparkles } from 'lucide-react';
import type { AIDecision, AIEvaluationResponse } from '../../types/audit.types';
import type { OpenPosition } from '../../types/bot.types';
import { botApi } from '../../api/botApi';

interface AIEnginePanelProps {
  symbol: string;
  automaticLLM?: AIEvaluationResponse['automatic_llm'];
  marketNews?: AIEvaluationResponse['market_news'];
  decision: AIDecision | null;
  hasOpenPosition?: boolean;
  openPositionSide?: string;
  activePosition?: OpenPosition | null;
}

export const AIEnginePanel: React.FC<AIEnginePanelProps> = ({
  symbol,
  automaticLLM,
  marketNews,
  decision,
  hasOpenPosition = false,
  openPositionSide = 'LONG',
  activePosition = null,
}) => {
  const [review, setReview] = useState<{ symbol: string; text: string } | null>(null);
  const [reviewBusy, setReviewBusy] = useState(false);
  const requestReview = async (provider: 'gemini' | 'groq' | 'anthropic') => {
    setReviewBusy(true);
    setReview(null);
    try {
      const result = await botApi.reviewWithLLM(symbol, provider);
      setReview({ symbol, text: `${result.provider} · ${result.explanation}` });
    } catch (error) {
      setReview({ symbol, text: error instanceof Error ? error.message : 'No se obtuvo la revisión' });
    } finally {
      setReviewBusy(false);
    }
  };
  const score = decision?.score ?? 0;
  const confidence = hasOpenPosition ? 'EN GESTIÓN' : (decision?.confidence || 'evaluando').toUpperCase();
  const direction = decision?.direction;
  const isApproved = decision?.approved ?? false;
  const noSignal = decision?.signal_state === 'NO_SIGNAL';
  const detectedSetup = decision?.experiment_setup;
  const hasDetectedSetup = detectedSetup && !['none', 'unknown', 'insufficient_data', 'session_veto'].includes(detectedSetup);
  const executed = decision?.signal_state === 'EXECUTED';
  const executionStatus = decision?.signal_state === 'EXECUTION_UNCONFIRMED'
    ? 'ORDEN SIN CONFIRMACIÓN'
    : decision?.signal_state === 'EXECUTION_REJECTED' ? 'ORDEN RECHAZADA' : null;
  const reasons = decision?.reasons ?? [];
  const confluenceConfirmations = decision?.confluence_confirmations ?? [];
  const rejectionReason = !isApproved ? decision?.rejection_reason : '';
  const baseReasons = confluenceConfirmations.length > 0 ? confluenceConfirmations : reasons;
  const displayedReasons = rejectionReason
    ? [rejectionReason, ...baseReasons.filter((reason) => reason !== rejectionReason)]
    : baseReasons;

  // Circumference for r=50 is 2 * PI * 50 = 314.15
  const circumference = 314.15;
  const strokeDashoffset = circumference - ((hasOpenPosition ? 100 : score) / 100) * circumference;

  const getGaugeColor = (val: number) => {
    if (hasOpenPosition) return 'var(--color-green)';
    if (val >= 75) return 'var(--primary-orange)';
    if (val >= 50) return '#3b82f6';
    return 'var(--color-red)';
  };

  return (
    <div className="glass-panel ai-panel">
      <div className="panel-header compact-header">
        <div className="panel-title-group">
          <Sparkles size={15} color="var(--primary-orange)" />
          <h2 className="panel-title">Evaluación de entradas</h2>
        </div>
        <span className={`ai-confidence-pill ${hasOpenPosition ? 'active-trade' : ''}`}>{confidence}</span>
      </div>

      <div className="compact-score-row">
        <div className="gauge-wrapper">
          <svg className="score-gauge" viewBox="0 0 120 120">
            <circle className="gauge-bg" cx="60" cy="60" r="50" />
            <circle
              className="gauge-progress"
              cx="60"
              cy="60"
              r="50"
              style={{
                strokeDashoffset,
                stroke: getGaugeColor(score),
              }}
            />
          </svg>
          <div className="gauge-center">
            <div className="score-num">{hasOpenPosition ? 'LIVE' : !decision || noSignal ? '—' : Math.round(score)}</div>
            <div className="score-label">{hasOpenPosition ? 'TRADE' : 'SCORE'}</div>
          </div>
        </div>

        <div className="ai-status-summary">
          {hasOpenPosition ? (
            <div className={`signal-direction-box ${openPositionSide === 'LONG' ? 'long' : 'short'}`}>
              <span className="dir-text">
                🎯 {openPositionSide} · {(activePosition?.setup_name || 'BREAKOUT_MOMENTUM').toUpperCase()}
              </span>
            </div>
          ) : isApproved ? (
            <div className={`signal-direction-box ${direction === 'LONG' ? 'long' : 'short'}`}>
              <span className="dir-text">
                {executed ? 'ORDEN EJECUTADA' : 'SEÑAL APROBADA'} · {direction}
                {decision?.confluence_count ? ` · CONFLUENCIA ${decision.confluence_count}` : ''}
              </span>
            </div>
          ) : (
            <div className="signal-direction-box">
              <ShieldAlert size={12} />
              <span className="dir-text">{!decision ? 'CARGANDO EVALUACIÓN' : noSignal ? 'SIN SEÑAL CONFIRMADA' : executionStatus ?? `FILTRADO (${direction || 'SCAN'})`}</span>
            </div>
          )}
          {hasDetectedSetup && (
            <div className="ai-verdict">
              Patrón evaluado <strong>{detectedSetup.replace(/_/g, ' ')}</strong>
              {direction && ` · ${direction}`} · {score}/100
            </div>
          )}
          <div className="ai-verdict">
            {hasOpenPosition
              ? (activePosition?.entry_reason || 'Gestionando posición con Trailing Stop dinámico y Break-Even.')
              : isApproved
              ? executed ? "Orden confirmada." : `Señal con score ${score}/100. La ejecución depende del riesgo, margen y confirmación de MT5.`
              : !decision ? 'Esperando la evaluación del motor.'
              : noSignal ? 'No hay una entrada confirmada. Consulta las condiciones evaluadas abajo.'
              : `Señal bloqueada: ${rejectionReason || 'faltan condiciones de entrada'}. Score ${score}/100; no es una probabilidad de ganar.`}
          </div>
        </div>
      </div>

      <div className="ai-breakdown-section">
        {!!decision?.timeframe_analysis?.length && (
          <details>
            <summary>Contexto por temporalidad · velas cerradas</summary>
            {decision.timeframe_analysis.map((item) => (
              <div className="reason-item neutral" key={item.timeframe} title={item.timestamp}>
                {item.timeframe} · Tendencia {item.trend.toLowerCase()} · Estructura {item.structure.toLowerCase()}
                {' · RSI '}{item.rsi.toFixed(2)}
                {item.rejection !== 'Neutral' && ` · Barrido con rechazo ${item.rejection.toLowerCase()}`}
              </div>
            ))}
          </details>
        )}
        <div className="breakdown-title">
          {hasOpenPosition ? 'Monitoreo de Protección Activa' : 'Factores Clave Evaluados'}
        </div>
        <div className="compact-reasons">
          {hasOpenPosition && activePosition ? (
            <>
              <div className="reason-item positive" style={{ fontWeight: 700 }}>
                🛡️ Ciclo: {activePosition.protection_state || 'Protección Activa'}
              </div>
              <div className="reason-item neutral">
                🛑 Stop Loss: ${activePosition.sl ? activePosition.sl.toFixed(2) : '—'} (Riesgo: -${(activePosition.max_loss_usd || 0).toFixed(2)} USD • {(activePosition.account_risk_pct || 0).toFixed(2)}%)
              </div>
              <div className="reason-item positive">
                🚀 Sin TP fijo: la ganancia queda abierta hasta tocar SL/trailing
              </div>
              <div className="reason-item neutral">
                💰 Margen: ${(activePosition.margin_used || 0).toFixed(2)} USD (Apalancamiento 1:{activePosition.account_leverage || 2000})
              </div>
            </>
          ) : displayedReasons.length === 0 ? (
            <div className="reason-item neutral">Evaluando velas y reglas de mercado...</div>
          ) : (
            displayedReasons.map((r, idx) => {
              const isNegative =
                r.includes('no') ||
                r.includes('sobre') ||
                r.includes('bajo') ||
                r.includes('caída') ||
                r.includes('sin') ||
                r.includes('alto') ||
                r.includes('veto');
              return (
                <div
                  key={`${r}-${idx}`}
                  className={`reason-item ${isNegative ? 'negative' : 'positive'}`}
                >
                  {r}
                </div>
              );
            })
          )}
        </div>
      </div>
      <div className="ai-breakdown-section">
        <div className="breakdown-title">Noticias de EE. UU. · contexto informativo</div>
        <div className="compact-reasons">
          <div className="reason-item neutral">{marketNews?.message || 'Esperando estado del asesor de noticias'}</div>
          {marketNews?.markets && (
            <details className="reason-item neutral">
              <summary>{marketNews.markets.length} mercados · última vela cerrada de 1 minuto</summary>
              {marketNews.markets_checked_at && (
                <div>Revisión {new Date(marketNews.markets_checked_at).toLocaleTimeString()}</div>
              )}
              {marketNews.markets.map(market => (
                <div key={market.symbol}>
                  <strong>{market.symbol}</strong>{' · '}
                  {market.change_pct !== null
                    ? `${market.change_pct > 0 ? '+' : ''}${market.change_pct.toFixed(3)}%`
                    : market.tick_age_seconds === null ? 'Sin cotización'
                      : market.tick_age_seconds > 5 ? 'Tick demorado' : 'Sin velas consecutivas'}
                </div>
              ))}
            </details>
          )}
          {marketNews?.received_at && (
            <div className="reason-item neutral">Recibido {new Date(marketNews.received_at).toLocaleString()}</div>
          )}
          {marketNews?.headlines?.map(item => (
            <div className="reason-item neutral" key={`${item.url}-${item.published_at}`}>
              <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a>
              {' · '}{item.source}{' · '}{new Date(item.published_at).toLocaleString()}
            </div>
          ))}
          {marketNews?.explanation && (
            <div className="reason-item neutral">
              {marketNews.provider} · {marketNews.explanation}
            </div>
          )}
        </div>
      </div>
      <div className="ai-breakdown-section">
        <div className="breakdown-title">LLM automático · filtro de entrada y consejo de salida</div>
        <div className="compact-reasons">
          <div className="reason-item neutral">{automaticLLM?.message || 'Esperando estado del LLM'}</div>
          {automaticLLM?.reviews.slice(-3).map((item, index) => (
            <div className="reason-item neutral" key={`${item.phase}-${index}`}>
              {item.phase === 'entry' ? 'Entrada' : 'Salida'}: {item.reason}
              {item.reviewed_at && ` (${new Date(item.reviewed_at).toLocaleTimeString()})`}
            </div>
          ))}
          <button type="button" disabled={reviewBusy || !decision} onClick={() => requestReview('gemini')}>Consultar Gemini</button>
          <button type="button" disabled={reviewBusy || !decision} onClick={() => requestReview('groq')}>Consultar Groq</button>
          <button type="button" disabled={reviewBusy || !decision} onClick={() => requestReview('anthropic')}>Consultar Anthropic</button>
          {reviewBusy && <div className="reason-item neutral">Consultando...</div>}
          {review?.symbol === symbol && <div className="reason-item neutral">{review.text}</div>}
        </div>
      </div>
    </div>
  );
};
