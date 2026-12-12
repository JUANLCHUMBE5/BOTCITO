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
from backend.markets.energy.risk_profile import EnergyRiskProfile


class EnergyMarketStrategy(BaseMarketStrategy):
    """Estrategia de Tendencia y Ruptura de Niveles Clave para Petróleo Crudo (USOIL)."""

    def __init__(self, symbol: str = "USOILm", config: Any | None = None) -> None:
        super().__init__(symbol=symbol, category=MarketCategory.ENERGY, config=config)

    def get_risk_parameters(self) -> MarketRiskParameters:
        trade_volume = self.configured_trade_volume()
        return EnergyRiskProfile.get_parameters(self.symbol, trade_volume)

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
                reasons=[f"Petróleo no operable en este horario: {session_info.reason}"],
            )

        if len(closed_df) < 21:
            return MarketAnalysisResult(
                symbol=self.symbol,
                category=self.category,
                timestamp=now,
                session_info=session_info,
                action="HOLD",
                score=0.0,
                confidence=0.0,
                setup_name="insufficient_data",
                reasons=["Datos históricos insuficientes (requiere mínimo 20 períodos para rango de consolidación en Energía)."],
            )

        last_closed = closed_df.iloc[-1]
        close_price = float(live_candle.get("close", last_closed.get("close", 0.0)))
        open_price = float(live_candle.get("open", last_closed.get("open", close_price)))
        high_price = float(live_candle.get("high", max(close_price, open_price)))
        low_price = float(live_candle.get("low", min(close_price, open_price)))

        atr = float(last_closed.get("atr_14", close_price * 0.002))
        if atr <= 0.0:
            atr = max(close_price * 0.002, 0.15)
        ema20 = float(last_closed.get("ema_20", close_price))
        ema50 = float(last_closed.get("ema_50", close_price))
        rsi = float(last_closed.get("rsi_14", 50.0))

        # 1. Rango de Consolidación de Mínimo 20 Períodos
        # Se analizan los 20 períodos previos a la vela actual para medir la base estructural
        consolidation_window = closed_df.iloc[-21:-1] if len(closed_df) >= 21 else closed_df.iloc[-20:]
        range_high = float(consolidation_window["high"].max())
        range_low = float(consolidation_window["low"].min())
        range_span = range_high - range_low
        range_mid = (range_high + range_low) / 2.0

        # Filtro de Estabilidad de Rango:
        # A) Amplitud de consolidación controlada (no nula < $0.20 ni explosión caótica descontrolada > 5.5 ATR)
        min_consolidation_span = max(0.20, atr * 0.8)
        max_consolidation_span = max(2.50, atr * 5.5)
        is_valid_range_span = min_consolidation_span <= range_span <= max_consolidation_span

        # B) Oscilación interna confirmada: al menos 3 cierres en mitad superior y 3 en inferior en las 20 velas
        upper_visits = int((consolidation_window["close"] >= range_mid).sum())
        lower_visits = int((consolidation_window["close"] <= range_mid).sum())
        has_balanced_oscillation = upper_visits >= 3 and lower_visits >= 3
        is_consolidation_stable = is_valid_range_span and has_balanced_oscillation

        # 2. Filtros Anti-Whipsaw (10 minutos / Giros bruscos y falsas rupturas en temporalidades cortas)
        # A) Régimen de Whipsaw Churn: alternancia continua de velas toro/oso en los últimos 6 períodos
        recent_bars = closed_df.iloc[-6:]
        flips = 0
        for i in range(1, len(recent_bars)):
            prev_bull = recent_bars["close"].iloc[i - 1] >= recent_bars["open"].iloc[i - 1]
            curr_bull = recent_bars["close"].iloc[i] >= recent_bars["open"].iloc[i]
            if prev_bull != curr_bull:
                flips += 1
        is_whipsaw_churn = flips >= 4

        # B) Giros bruscos en contra: caída o subida violenta en las 3 últimas velas (> 1.8 ATR)
        sharp_drop = False
        sharp_rally = False
        if len(closed_df) >= 4:
            prior_close_3 = float(closed_df["close"].iloc[-4])
            delta_3 = float(last_closed["close"]) - prior_close_3
            if delta_3 < -1.8 * atr:
                sharp_drop = True
            elif delta_3 > 1.8 * atr:
                sharp_rally = True

        # C) Confirmación de Vela para Rupturas Limpias (Evitar falsas rupturas por mechas)
        candle_range = max(high_price - low_price, 0.001)
        upper_wick = high_price - max(open_price, close_price)
        lower_wick = min(open_price, close_price) - low_price
        upper_wick_ratio = upper_wick / candle_range
        lower_wick_ratio = lower_wick / candle_range

        breakout_buffer = max(0.04, atr * 0.12)
        confirmed_breakout_long = (
            close_price >= range_high + breakout_buffer
            and close_price > open_price
            and upper_wick_ratio <= 0.35
            and (close_price - low_price) / candle_range >= 0.60
        )

        confirmed_breakout_short = (
            close_price <= range_low - breakout_buffer
            and close_price < open_price
            and lower_wick_ratio <= 0.35
            and (high_price - close_price) / candle_range >= 0.60
        )

        # D) Continuación Tendencial con Pendiente Favorable y sin rechazo adverso
        ema20_slope_bullish = False
        ema20_slope_bearish = False
        if len(closed_df) >= 4:
            ema20_slope_bullish = ema20 >= float(closed_df["ema_20"].iloc[-3])
            ema20_slope_bearish = ema20 <= float(closed_df["ema_20"].iloc[-3])

        trend_long_valid = (
            ema20 > ema50
            and close_price >= ema20
            and ema20_slope_bullish
            and close_price >= open_price
            and upper_wick_ratio <= 0.40
        )

        trend_short_valid = (
            ema20 < ema50
            and close_price <= ema20
            and ema20_slope_bearish
            and close_price <= open_price
            and lower_wick_ratio <= 0.40
        )

        # Contexto de Tendencia HTF (15m y 1h)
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

        # 3. Validación de Entrada LONG en USOIL
        if (
            is_consolidation_stable
            and not is_whipsaw_churn
            and not sharp_drop
            and not htf_bearish
            and 42.0 <= rsi <= 70.0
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
                    if confirmed_breakout_long:
                        score = 70.0
                        setup = "oil_range_breakout_long"
                        reasons.append("Ruptura alcista confirmada de rango de consolidación de 20 períodos con filtro anti-falsa ruptura.")
                        if session_info.current_session == "US_ENERGY_PIT":
                            score += 15.0
                            reasons.append("Sesión americana de energía US_ENERGY_PIT con alto volumen.")
                        if htf_bullish:
                            score += 15.0
                            reasons.append("Confluencia alcista HTF.")
                        action = "LONG"
                    elif trend_long_valid:
                        score = 65.0
                        setup = "oil_trend_long"
                        reasons.append("Continuación tendencial alcista sobre rango consolidado previo con pendiente EMA20 positiva.")
                        if session_info.current_session == "US_ENERGY_PIT":
                            score += 15.0
                            reasons.append("Sesión americana de energía.")
                        if htf_bullish:
                            score += 15.0
                            reasons.append("Confluencia alcista HTF.")
                        if score >= 65.0:
                            action = "LONG"

        # 4. Validación de Entrada SHORT en USOIL
        if action == "HOLD" and (
            is_consolidation_stable
            and not is_whipsaw_churn
            and not sharp_rally
            and not htf_bullish
            and 30.0 <= rsi <= 58.0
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
                    if confirmed_breakout_short:
                        score = 70.0
                        setup = "oil_range_breakout_short"
                        reasons.append("Ruptura bajista confirmada de rango de consolidación de 20 períodos con filtro anti-falsa ruptura.")
                        if session_info.current_session == "US_ENERGY_PIT":
                            score += 15.0
                            reasons.append("Sesión americana de energía US_ENERGY_PIT con alto volumen.")
                        if htf_bearish:
                            score += 15.0
                            reasons.append("Confluencia bajista HTF.")
                        action = "SHORT"
                    elif trend_short_valid:
                        score = 65.0
                        setup = "oil_trend_short"
                        reasons.append("Continuación tendencial bajista sobre rango consolidado previo con pendiente EMA20 negativa.")
                        if session_info.current_session == "US_ENERGY_PIT":
                            score += 15.0
                            reasons.append("Sesión americana de energía.")
                        if htf_bearish:
                            score += 15.0
                            reasons.append("Confluencia bajista HTF.")
                        if score >= 65.0:
                            action = "SHORT"

        # Si no se activó señal, registrar motivo en reasons si está vacío
        if action == "HOLD" and not reasons:
            if not is_valid_range_span:
                reasons.append("Rango de 20 períodos fuera de límites de volatilidad saludable.")
            elif not has_balanced_oscillation:
                reasons.append("Rango de 20 períodos sin oscilación balanceada previa.")
            elif is_whipsaw_churn:
                reasons.append("Filtro anti-whipsaw activo: alternancia continua de velas (ruido intradía).")
            elif sharp_drop or sharp_rally:
                reasons.append("Filtro anti-giro brusco activo: movimiento vertical reciente sin estabilidad.")
            else:
                reasons.append("Sin setup confirmado en rango o continuación de Petróleo.")

        # 5. Cálculo de Stop Loss Holgado (Mínimo $0.35 para absorber spread y ruido volátil de USOIL)
        sl_price = None
        tp_price = None
        risk_params = self.get_risk_parameters()
        sl_pct = max(risk_params.fixed_stop_loss_pct, self.configured_fixed_stop_loss_pct(0.0))
        min_oil_distance = max(0.35, getattr(EnergyRiskProfile, "MIN_STOP_DISTANCE_USD", 0.35))

        if action == "LONG":
            sl_dist = max(atr * 2.0, close_price * sl_pct, min_oil_distance)
            sl_price = close_price - sl_dist
            tp_price = close_price + sl_dist * 2.0
        elif action == "SHORT":
            sl_dist = max(atr * 2.0, close_price * sl_pct, min_oil_distance)
            sl_price = close_price + sl_dist
            tp_price = close_price - sl_dist * 2.0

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
                "range_high": range_high,
                "range_low": range_low,
                "range_span": range_span,
                "is_consolidation_stable": is_consolidation_stable,
                "is_whipsaw_churn": is_whipsaw_churn,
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
        if session_info.state == MarketSessionState.ROLLOVER_PAUSE or session_info.state == MarketSessionState.CLOSED:
            return True, "energy_session_close_exit", current_price
        return False, "", 0.0
