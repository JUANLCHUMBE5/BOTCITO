from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import pandas as pd

from backend.markets.base.base_strategy import BaseMarketStrategy
from backend.markets.base.market_types import (
    MarketCategory,
    MarketAnalysisResult,
    MarketRiskParameters,
    MarketSessionState,
)
from backend.markets.indices.risk_profile import IndicesRiskProfile
from backend.signals.indicators import candle_size_ratios


class IndicesMarketStrategy(BaseMarketStrategy):
    """Estrategia de Opening Range Breakout (ORB) e Impulso Institucional para Índices (USTEC)."""

    def __init__(self, symbol: str = "USTECm", config: Any | None = None) -> None:
        super().__init__(symbol=symbol, category=MarketCategory.INDICES, config=config)

    def get_risk_parameters(self) -> MarketRiskParameters:
        trade_volume = self.configured_trade_volume()
        return IndicesRiskProfile.get_parameters(self.symbol, trade_volume)

    def _symbol_label_and_prefix(self) -> tuple[str, str]:
        """Devuelve (etiqueta legible, prefijo de setup) según el símbolo de índice."""
        sym_upper = self.symbol.upper()
        if any(k in sym_upper for k in ("US30", "DJ30", "DJ", "WALL", "WS30")):
            return "US30 (Dow Jones)", "us30"
        if any(k in sym_upper for k in ("500", "SPX", "SP500", "US500")):
            return "SPX500 (S&P 500)", "spx500"
        return "USTEC (Nasdaq 100)", "nasdaq"

    def _check_m1_momentum_confirmation(
        self,
        live_candle: pd.Series,
        closed_df: pd.DataFrame,
        atr: float,
        direction: str,
    ) -> tuple[bool, str]:
        """Verifica que el momentum M1 actual esté alineado con la dirección propuesta."""
        last_closed = closed_df.iloc[-1]
        close_price = float(live_candle.get("close", last_closed.get("close", 0.0)))
        last_open = float(last_closed.get("open", close_price))
        live_open = float(live_candle.get("open", close_price))
        
        if len(closed_df) >= 3:
            recent_3 = closed_df.iloc[-3:]
            prev_close = float(recent_3.iloc[0]["close"])
            mid_close = float(recent_3.iloc[1]["close"])
            curr_close = float(recent_3.iloc[2]["close"])
            m1_trend_up = curr_close > mid_close > prev_close
            m1_trend_down = curr_close < mid_close < prev_close
            m1_momentum = (curr_close - prev_close) / max(prev_close, 1e-9)
        else:
            m1_trend_up = close_price > last_open
            m1_trend_down = close_price < last_open
            m1_momentum = (close_price - last_open) / max(last_open, 1e-9)

        if direction.upper() == "LONG":
            if m1_trend_down and m1_momentum < -0.0005:
                return False, f"Momentum M1 bajista activo ({m1_momentum:.4f}) contradice señal LONG"
            if close_price < live_open and (live_open - close_price) / live_open > 0.0003:
                return False, f"Vela M1 en caída activa - riesgo de entrada LONG"
            return True, "Momentum M1 alineado con LONG"
        
        elif direction.upper() == "SHORT":
            if m1_trend_up and m1_momentum > 0.0005:
                return False, f"Momentum M1 alcista activo ({m1_momentum:.4f}) contradice señal SHORT"
            if close_price > live_open and (close_price - live_open) / live_open > 0.0003:
                return False, f"Vela M1 en subida activa - riesgo de entrada SHORT"
            return True, "Momentum M1 alineado con SHORT"
        
        return False, "Dirección no reconocida"

    def _check_htf_reversal_risk(
        self,
        closed_df: pd.DataFrame,
        market_context: dict[str, Any],
        direction: str,
    ) -> tuple[bool, str]:
        """Detecta si el precio está girando en contra de la tendencia HTF."""
        if len(closed_df) < 5:
            return False, ""
        
        last_closed = closed_df.iloc[-1]
        close_price = float(last_closed.get("close", 0.0))
        prev_closed = closed_df.iloc[-5]
        prev_close = float(prev_closed.get("close", close_price))
        
        price_change_pct = (close_price - prev_close) / max(prev_close, 1e-9)
        
        h1_aligned = bool(market_context.get("trend_1h_aligned", False))
        h1_bearish = bool(market_context.get("trend_1h_bearish", False))
        m15_aligned = bool(market_context.get("trend_15m_aligned", False))
        m15_bearish = bool(market_context.get("trend_15m_bearish", False))
        
        htf_bullish = h1_aligned or m15_aligned
        htf_bearish = h1_bearish or m15_bearish
        
        if direction.upper() == "LONG":
            if htf_bullish and price_change_pct < -0.0015:
                return True, f"Reversión detectada: HTF alcista pero precio cayó {price_change_pct:.4f}"
        
        elif direction.upper() == "SHORT":
            if htf_bearish and price_change_pct > 0.0015:
                return True, f"Reversión detectada: HTF bajista pero precio subió {price_change_pct:.4f}"
        
        return False, ""

    def analyze_market(
        self,
        live_candle: pd.Series,
        closed_df: pd.DataFrame,
        market_context: dict[str, Any],
        account_state: Any | None = None,
    ) -> MarketAnalysisResult:
        now = self.candle_time(live_candle)
        session_info = self.get_session_info(now)
        reasons: list[str] = []

        # 1. Filtro estricto de sesión (No operar índices fuera de sesión de contado / pre-mercado líquido)
        if not session_info.is_tradable:
            return MarketAnalysisResult(
                symbol=self.symbol,
                category=self.category,
                timestamp=now,
                session_info=session_info,
                action="HOLD",
                score=0.0,
                confidence=0.0,
                setup_name="session_veto",
                reasons=[f"Operativa en Índices bloqueada: {session_info.reason}"],
            )

        if len(closed_df) < 20:
            return MarketAnalysisResult(
                symbol=self.symbol,
                category=self.category,
                timestamp=now,
                session_info=session_info,
                action="HOLD",
                score=0.0,
                confidence=0.0,
                setup_name="insufficient_data",
                reasons=["Datos históricos insuficientes para análisis de Índices."],
            )

        last_closed = closed_df.iloc[-1]
        close_price = float(live_candle.get("close", last_closed.get("close", 0.0)))
        atr = float(last_closed.get("atr_14", close_price * 0.002))
        ema20 = float(last_closed.get("ema_20", close_price))
        ema50 = float(last_closed.get("ema_50", close_price))
        rsi = float(last_closed.get("rsi_14", 50.0))

        body_to_range, body_atr, _ = candle_size_ratios(last_closed, atr)
        if body_to_range < 0.25 or body_atr < 0.25:
            return MarketAnalysisResult(
                symbol=self.symbol, category=self.category, timestamp=now,
                session_info=session_info, action="HOLD", score=0.0, confidence=0.0,
                setup_name="weak_candle", reasons=["Vela M1 sin cuerpo suficiente."],
            )

        index_label, setup_prefix = self._symbol_label_and_prefix()

        # Rango de 10 velas para ruptura rápida en Índices
        signal_time = live_candle.get("timestamp")
        includes_signal = signal_time is None or signal_time == last_closed.get("timestamp")
        previous = closed_df.iloc[:-1] if includes_signal else closed_df
        range_high = float(previous["high"].tail(10).max())
        range_low = float(previous["low"].tail(10).min())

        regime = str(market_context.get("market_regime", "")).upper()
        h1_aligned = bool(market_context.get("trend_1h_aligned", False)) or market_context.get("trend_1h") == "BULLISH"
        h1_bearish = bool(market_context.get("trend_1h_bearish", False)) or market_context.get("trend_1h") == "BEARISH"
        m15_aligned = bool(market_context.get("trend_15m_aligned", False)) or market_context.get("trend_15m") == "BULLISH"
        m15_bearish = bool(market_context.get("trend_15m_bearish", False)) or market_context.get("trend_15m") == "BEARISH"

        htf_bullish = h1_aligned and not h1_bearish
        htf_bearish = h1_bearish and not h1_aligned
        is_chop = "RANGING" in regime or "CHOP" in regime or "MIXTO" in regime

        score = 0.0
        action = "HOLD"
        setup = "none"

        # LONG en Índices
        breakout_long = close_price > range_high and not is_chop
        trend_long = ema20 > ema50 and close_price >= ema20
        breakout_short = close_price < range_low and not is_chop
        trend_short = ema20 < ema50 and close_price <= ema20

        live_open = float(live_candle.get("open", close_price))
        volume = float(live_candle.get("volume", last_closed.get("volume", 0.0)))
        volume_ma = float(last_closed.get("volume_ma_20", 0.0))
        rvol = float(live_candle.get("volume_ratio", volume / volume_ma if volume_ma > 0 else 0.0))
        dist_from_ema_atr = abs(close_price - ema20) / max(atr, 1e-9)
        displacement = (
            not is_chop and body_atr >= 1.2 and body_to_range >= 0.60
            and rvol >= 1.25 and dist_from_ema_atr <= 2.8 and 15.0 <= rsi <= 85.0
        )
        displacement_long = (
            displacement and close_price > max(live_open, ema20)
            and htf_bullish and m15_aligned and not m15_bearish
        )
        displacement_short = (
            displacement and close_price < min(live_open, ema20)
            and htf_bearish and m15_bearish and not m15_aligned
        )

        # LONG en Índices
        if displacement_long or (
            not h1_bearish and (breakout_long or trend_long)
            and (htf_bullish or m15_aligned) and 42.0 <= rsi <= 74.0
        ):
            # NUEVO FILTRO: Confirmación de momentum M1
            m1_confirmed, m1_reason = self._check_m1_momentum_confirmation(
                live_candle, closed_df, atr, "LONG"
            )
            if not m1_confirmed:
                reasons.append(f"LONG descartado por momentum M1: {m1_reason}")
            else:
                # NUEVO FILTRO: Detección de reversión HTF
                has_reversal_risk, reversal_reason = self._check_htf_reversal_risk(
                    closed_df, market_context, "LONG"
                )
                if has_reversal_risk:
                    reasons.append(f"LONG descartado por riesgo de reversión: {reversal_reason}")
                else:
                    score = 65.0
                    if displacement_long:
                        setup = f"{setup_prefix}_impulse_breakout_long"
                    elif breakout_long:
                        setup = f"{setup_prefix}_orb_breakout_long"
                    else:
                        setup = f"{setup_prefix}_trend_long"
                    reasons.append(f"Señal alcista institucional en {index_label}.")

                    if displacement_long:
                        score += 15.0
                        reasons.append("Vela de desplazamiento con volumen y contexto M15/H1.")
                    elif breakout_long:
                        score += 15.0
                        reasons.append("Ruptura de rango de 10 velas.")
                    if session_info.current_session == "US_CASH_MARKET":
                        score += 15.0
                        reasons.append("Sesión oficial de contado de Wall Street.")
                    if htf_bullish:
                        score += 10.0
                        reasons.append("Alineación alcista confirmada en temporalidades superiores (HTF).")

                    if score >= 65.0:
                        action = "LONG"

        # SHORT en Índices
        elif displacement_short or (
            not h1_aligned and (breakout_short or trend_short)
            and (htf_bearish or m15_bearish) and 26.0 <= rsi <= 58.0
        ):
            # NUEVO FILTRO: Confirmación de momentum M1
            m1_confirmed, m1_reason = self._check_m1_momentum_confirmation(
                live_candle, closed_df, atr, "SHORT"
            )
            if not m1_confirmed:
                reasons.append(f"SHORT descartado por momentum M1: {m1_reason}")
            else:
                # NUEVO FILTRO: Detección de reversión HTF
                has_reversal_risk, reversal_reason = self._check_htf_reversal_risk(
                    closed_df, market_context, "SHORT"
                )
                if has_reversal_risk:
                    reasons.append(f"SHORT descartado por riesgo de reversión: {reversal_reason}")
                else:
                    score = 65.0
                    if displacement_short:
                        setup = f"{setup_prefix}_impulse_breakout_short"
                    elif breakout_short:
                        setup = f"{setup_prefix}_orb_breakout_short"
                    else:
                        setup = f"{setup_prefix}_trend_short"
                    reasons.append(f"Señal bajista institucional en {index_label}.")

                    if displacement_short:
                        score += 15.0
                        reasons.append("Vela de desplazamiento con volumen y contexto M15/H1.")
                    elif breakout_short:
                        score += 15.0
                        reasons.append("Ruptura bajista de rango de 10 velas.")
                    if session_info.current_session == "US_CASH_MARKET":
                        score += 15.0
                        reasons.append("Sesión oficial de contado de Wall Street.")
                    if htf_bearish:
                        score += 10.0
                        reasons.append("Alineación bajista confirmada en temporalidades superiores (HTF).")

                    if score >= 65.0:
                        action = "SHORT"

        sl_price = None
        tp_price = None
        risk_params = self.get_risk_parameters()
        sl_pct = max(risk_params.fixed_stop_loss_pct, self.configured_fixed_stop_loss_pct(0.0))
        min_stop_pts = risk_params.min_stop_distance_points

        if action == "LONG":
            sl_distance = max(atr * 1.8, close_price * sl_pct, min_stop_pts)
            sl_price = close_price - sl_distance
            tp_price = close_price + sl_distance * 2.0
        elif action == "SHORT":
            sl_distance = max(atr * 1.8, close_price * sl_pct, min_stop_pts)
            sl_price = close_price + sl_distance
            tp_price = close_price - sl_distance * 2.0

        return MarketAnalysisResult(
            symbol=self.symbol,
            category=self.category,
            timestamp=now,
            session_info=session_info,
            action=action,
            score=score,
            confidence=min(score / 100.0, 1.0),
            setup_name=setup,
            entry_price=close_price,
            stop_loss_price=sl_price,
            take_profit_price=tp_price,
            reasons=reasons,
            indicators_snapshot={
                "close": close_price,
                "atr": atr,
                "rsi": rsi,
                "ema20": ema20,
                "ema50": ema50,
            },
        )

    def evaluate_exit(
        self,
        position: Any,
        current_price: float,
        current_candle: pd.Series,
        market_context: dict[str, Any],
    ) -> tuple[bool, str, float]:
        session_info = self.get_session_info(self.candle_time(current_candle))
        if session_info.state == MarketSessionState.CLOSED or session_info.state == MarketSessionState.ROLLOVER_PAUSE:
            return True, f"{self.category.value}_market_close_exit", current_price
        return False, "", 0.0
