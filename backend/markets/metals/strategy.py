from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import pandas as pd

from backend.signals.indicators import candle_size_ratios
from backend.markets.base.base_strategy import BaseMarketStrategy
from backend.markets.base.market_types import (
    MarketCategory,
    MarketAnalysisResult,
    MarketRiskParameters,
    MarketSessionState,
)
from backend.markets.metals.risk_profile import GoldRiskProfile


class GoldMarketStrategy(BaseMarketStrategy):
    """Estrategia de Smart Money Concepts y Cazador de Liquidez especializada para Oro (XAUUSD)."""

    def __init__(self, symbol: str = "XAUUSDm", config: Any | None = None) -> None:
        super().__init__(symbol=symbol, category=MarketCategory.GOLD, config=config)

    def get_risk_parameters(self) -> MarketRiskParameters:
        trade_volume = self.configured_trade_volume()
        return GoldRiskProfile.get_parameters(self.symbol, trade_volume)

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

        # 1. Filtro de Sesión y Rollover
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
                reasons=[f"Operativa pausada por sesión: {session_info.reason}"],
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
                reasons=["Datos históricos insuficientes para análisis de Oro."],
            )

        # Las decisiones usan exclusivamente la última vela M1 cerrada. El tick
        # vivo se usa después para ejecutar, nunca para confirmar un patrón.
        last_closed = closed_df.iloc[-1]
        history = closed_df.iloc[:-1]
        close_price = float(last_closed.get("close", 0.0))
        atr = float(last_closed.get("atr_14", close_price * 0.002))
        ema20 = float(last_closed.get("ema_20", close_price))
        ema50 = float(last_closed.get("ema_50", close_price))
        rsi = float(last_closed.get("rsi_14", 50.0))
        adx = float(last_closed.get("adx", last_closed.get("adx_14", 20.0)))

        # 2. Contexto direccional M5/M15/M30/H1/H4. Una reversión M1 aislada no
        # puede imponerse a los marcos mayores que todavía siguen tendenciales.
        long_context_votes = sum(bool(market_context.get(key, False)) for key in (
            "trend_5m_aligned", "trend_15m_aligned", "trend_30m_aligned", "trend_1h_aligned", "trend_4h_aligned",
        ))
        short_context_votes = sum(bool(market_context.get(key, False)) for key in (
            "trend_5m_bearish", "trend_15m_bearish", "trend_30m_bearish", "trend_1h_bearish", "trend_4h_bearish",
        ))
        strong_macro_long = long_context_votes >= 2 and long_context_votes > short_context_votes
        strong_macro_short = short_context_votes >= 2 and short_context_votes > long_context_votes
        m5_structure_long = bool(market_context.get("m5_structure_confirmation_long", False))
        m5_structure_short = bool(market_context.get("m5_structure_confirmation_short", False))

        # 3. Detección de Barridos de Liquidez (SFP) y Order Blocks SMC (incluyendo M30)
        sfp_bullish = (
            market_context.get("sfp_15m_bullish", False)
            or market_context.get("sfp_30m_bullish", False)
            or market_context.get("sfp_1h_bullish", False)
        )
        sfp_bearish = (
            market_context.get("sfp_15m_bearish", False)
            or market_context.get("sfp_30m_bearish", False)
            or market_context.get("sfp_1h_bearish", False)
        )
        near_pdl = market_context.get("near_pdl", False)
        near_pdh = market_context.get("near_pdh", False)
        pdl_sweep = market_context.get("pdl_sweep_bullish", False) and near_pdl  # Requiere estar cerca del PDL
        pdh_sweep = market_context.get("pdh_sweep_bearish", False) and near_pdh  # Requiere estar cerca del PDH

        # Veto Contra-Tendencia Estricto (Solo bloquea si el precio y las dos EMAs van en contra)
        counter_trend_short_veto = ema20 > ema50 and close_price > ema20
        counter_trend_long_veto = ema20 < ema50 and close_price < ema20

        # Detección de Pullback a la EMA20 (Entrada tras retroceso sano)
        last_low = float(last_closed.get("low", close_price))
        last_high = float(last_closed.get("high", close_price))
        candle_open = float(last_closed.get("open", close_price))
        candle_body = abs(close_price - candle_open)
        lower_wick = min(candle_open, close_price) - last_low
        upper_wick = last_high - max(candle_open, close_price)

        volume_key = "volume" if "volume" in history.columns else "tick_volume"
        avg_vol = float(history[volume_key].tail(20).mean()) if volume_key in history.columns else 0.0
        cur_vol = float(last_closed.get(volume_key, 0.0))
        has_volume = avg_vol > 0 and cur_vol >= avg_vol * 1.1

        rvol = float(last_closed.get("volume_ratio", cur_vol / avg_vol if avg_vol > 0 else 0.0))
        body_to_range, body_atr, range_atr = candle_size_ratios(last_closed, atr)
        dist_from_ema_atr = abs(close_price - ema20) / max(atr, 1e-9)
        displacement = (
            body_atr >= 1.2 and body_to_range >= 0.60 and rvol >= 1.25 and dist_from_ema_atr <= 2.8
        )
        big_bullish_candle_long = displacement and close_price > max(candle_open, ema20) and rsi <= 86.0
        big_bearish_candle_short = displacement and close_price < min(candle_open, ema20) and rsi >= 14.0

        dist_from_ema20 = (close_price - ema20) / max(ema20, 1e-9)
        overextended_long = not big_bullish_candle_long and (dist_from_ema20 > 0.0040 or rsi > 80.0)
        overextended_short = not big_bearish_candle_short and (dist_from_ema20 < -0.0040 or rsi < 20.0)

        pullback_bounce_long = (
            ema20 > ema50
            and last_low <= ema20 * 1.0006
            and close_price >= ema20 * 0.9998
            and not overextended_long
            and rsi >= 32.0
            and (close_price > candle_open or lower_wick >= candle_body * 0.4)
        )

        pullback_bounce_short = (
            ema20 < ema50
            and last_high >= ema20 * 0.9994
            and close_price <= ema20 * 1.0002
            and not overextended_short
            and rsi <= 68.0
            and (close_price < candle_open or upper_wick >= candle_body * 0.4)
        )

        # Detección de Ruptura de Rango con Volumen Real
        # La vela señal se excluye del rango de referencia. Antes se incluía a
        # sí misma, haciendo matemáticamente imposible close > recent_high y
        # close < recent_low en una vela válida.
        reference_10 = history.tail(10)
        recent_high_10 = float(reference_10["high"].max())
        recent_low_10 = float(reference_10["low"].min())
        is_bullish_impulse = (
            close_price > recent_high_10
            and close_price > candle_open
            and candle_body > atr * 0.5
            and has_volume
            and not overextended_long
        )
        is_bearish_impulse = (
            close_price < recent_low_10
            and close_price < candle_open
            and candle_body > atr * 0.5
            and has_volume
            and not overextended_short
        )

        # Detección de Suelo y Doble/Triple Rebote 1M (Support Bounce)
        recent_lows_5 = history["low"].tail(6)
        min_recent_low = float(recent_lows_5.min())
        support_touches = sum(abs(low_val - min_recent_low) <= max(atr * 0.5, 0.6) for low_val in recent_lows_5)
        previous_candle = history.iloc[-1]
        prev_candle_close = float(previous_candle.get("close", close_price))
        prev_candle_high = float(previous_candle.get("high", close_price))
        prev_candle_low = float(previous_candle.get("low", close_price))
        m1_bos_long = close_price > prev_candle_high
        m1_bos_short = close_price < prev_candle_low

        support_rebound_long = (
            support_touches >= 2
            and last_low <= min_recent_low + max(atr * 0.5, 0.6)
            and close_price > candle_open
            and (close_price >= prev_candle_close or lower_wick >= candle_body * 0.6)
            and not overextended_long
            and rsi <= 64.0
        )

        # Detección de Techo y Doble/Triple Rechazo 1M (Resistance Rejection)
        recent_highs_5 = history["high"].tail(6)
        max_recent_high = float(recent_highs_5.max())
        resistance_touches = sum(abs(high_val - max_recent_high) <= max(atr * 0.5, 0.6) for high_val in recent_highs_5)

        resistance_rejection_short = (
            resistance_touches >= 2
            and last_high >= max_recent_high - max(atr * 0.5, 0.6)
            and close_price < candle_open
            and (close_price <= prev_candle_close or upper_wick >= candle_body * 0.6)
            and not overextended_short
            and rsi >= 36.0
        )

        # Detección de Pinbar / Martillo de Rechazo Institucional 1M
        hammer_pinbar_long = (
            lower_wick >= max(candle_body * 1.8, atr * 0.4)
            and upper_wick <= candle_body * 0.8
            and close_price >= candle_open
            and not overextended_long
            and rsi >= 22.0
        )

        shooting_star_short = (
            upper_wick >= max(candle_body * 1.8, atr * 0.4)
            and lower_wick <= candle_body * 0.8
            and close_price <= candle_open
            and not overextended_short
            and rsi <= 78.0
        )

        # Detección de Ciclo de Onda Completo (Medición de subida/bajada previa y giro esperado)
        swing_low_20 = float(history["low"].tail(20).min())
        swing_high_20 = float(history["high"].tail(20).max())
        wave_climb_usd = close_price - swing_low_20
        wave_drop_usd = swing_high_20 - close_price

        # Detección de Caída/Subida Libre Institucional (Evitar atrapar cuchillos cayendo o misiles subiendo)
        prev_3_candles = history.tail(3)
        three_consecutive_bearish = (
            len(prev_3_candles) >= 3
            and all(float(c.get("close", 0)) < float(c.get("open", 0)) for _, c in prev_3_candles.iterrows())
            and all(abs(float(c.get("close", 0)) - float(c.get("open", 0))) > atr * 0.4 for _, c in prev_3_candles.iterrows())
        )
        three_consecutive_bullish = (
            len(prev_3_candles) >= 3
            and all(float(c.get("close", 0)) > float(c.get("open", 0)) for _, c in prev_3_candles.iterrows())
            and all(abs(float(c.get("close", 0)) - float(c.get("open", 0))) > atr * 0.4 for _, c in prev_3_candles.iterrows())
        )

        # Giro en Cima de Onda (Agotamiento alcista)
        wave_exhaustion_short = (
            wave_climb_usd >= max(atr * 1.8, 3.50)
            and (upper_wick >= max(candle_body * 0.8, atr * 0.3) or m1_bos_short)
            and (close_price < candle_open or upper_wick >= candle_body * 1.2)
            and not three_consecutive_bullish
            and rsi >= 60.0
        )

        # Giro en Suelo de Onda (Agotamiento bajista y rebote)
        wave_exhaustion_long = (
            wave_drop_usd >= max(atr * 1.8, 3.50)
            and (lower_wick >= max(candle_body * 0.8, atr * 0.3) or m1_bos_long)
            and (close_price > candle_open or lower_wick >= candle_body * 1.2)
            and not three_consecutive_bearish
            and rsi <= 40.0
        )

        # 4. Ranking direccional independiente y simétrico.
        # Tanto la subida (LONG) como la bajada (SHORT) compiten con igualdad de condiciones.
        candidates: list[tuple[float, str, str, list[str]]] = []

        def add_candidate(
            direction: str,
            setup_name: str,
            base_score: float,
            detail: str,
            *,
            reversal: bool = False,
            pinbar: bool = False,
        ) -> None:
            if pinbar:
                if range_atr < 0.80:
                    return
            elif body_atr < 0.25 or body_to_range < 0.25:
                return

            # NUEVO FILTRO: Confirmación de momentum M1
            m1_confirmed, m1_reason = self._check_m1_momentum_confirmation(
                live_candle, closed_df, atr, direction
            )
            if not m1_confirmed:
                return  # No agregar candidato si el momentum M1 no está alineado
            
            # NUEVO FILTRO: Detección de reversión HTF
            has_reversal_risk, reversal_reason = self._check_htf_reversal_risk(
                closed_df, market_context, direction
            )
            if has_reversal_risk:
                return  # No agregar candidato si hay riesgo de reversión HTF
            
            same_votes = long_context_votes if direction == "LONG" else short_context_votes
            # Bonificación moderada (+3 puntos máx) por alineación macro, sin sesgar el análisis local
            ranked_score = min(100.0, base_score + min(3.0, same_votes * 1.0))
            candidate_reasons = [detail]
            if same_votes:
                candidate_reasons.append(
                    f"Contexto M5/M15/H1 alineado: {same_votes} voto(s) {direction}."
                )
            candidates.append((ranked_score, direction, setup_name, candidate_reasons))

        # Detección de impulso ya agotado (evitar entrar en la mecha final de un rally o caída)
        recent_2_candles = history.tail(2)
        exhausted_run_long = (
            len(recent_2_candles) >= 2
            and all(float(c.get("close", 0)) > float(c.get("open", 0)) for _, c in recent_2_candles.iterrows())
            and close_price > candle_open
            and wave_climb_usd >= max(atr * 3.0, 8.0)
        )
        exhausted_run_short = (
            len(recent_2_candles) >= 2
            and all(float(c.get("close", 0)) < float(c.get("open", 0)) for _, c in recent_2_candles.iterrows())
            and close_price < candle_open
            and wave_drop_usd >= max(atr * 3.0, 8.0)
        )

        # Filtro de consolidación plana (Chop severo)
        regime = str(market_context.get("market_regime", "")).upper()
        is_chop_regime = "CHOP" in regime and adx < 18.0

        # Setups de Giro / Reversión (Suelo y Techo)
        if wave_exhaustion_short and not overextended_short and not strong_macro_long:
            add_candidate("SHORT", "gold_wave_exhaustion_short", 78.0, f"Giro en cima tras subida de ${wave_climb_usd:.2f}.", reversal=True)
        if shooting_star_short and not overextended_short and not strong_macro_long:
            add_candidate("SHORT", "gold_shooting_star_short", 76.0, "Pinbar bajista de rechazo en techo M1.", reversal=True, pinbar=True)
        if resistance_rejection_short and not overextended_short and not strong_macro_long:
            add_candidate("SHORT", "gold_resistance_rebound_short", 74.0, "Rechazo de resistencia con múltiples toques.", reversal=True)

        if wave_exhaustion_long and not overextended_long and not strong_macro_short:
            add_candidate("LONG", "gold_wave_exhaustion_long", 78.0, f"Giro en suelo tras caída de ${wave_drop_usd:.2f}.", reversal=True)
        if hammer_pinbar_long and not overextended_long and not strong_macro_short:
            add_candidate("LONG", "gold_hammer_pinbar_long", 76.0, "Pinbar alcista de rechazo en suelo M1.", reversal=True, pinbar=True)
        if support_rebound_long and not overextended_long and not strong_macro_short:
            add_candidate("LONG", "gold_support_rebound_long", 74.0, "Rebote de soporte con múltiples toques.", reversal=True)

        # Setups de Ruptura e Impulso Institucional (Solo inicio de impulso, nunca agotamiento)
        if (big_bearish_candle_short or (is_bearish_impulse and not exhausted_run_short)) and not is_chop_regime and not strong_macro_long:
            add_candidate("SHORT", "gold_early_impulse_short", 86.0, "Ruptura bajista inicial del rango con cuerpo y volumen.")
        if (big_bullish_candle_long or (is_bullish_impulse and not exhausted_run_long)) and not is_chop_regime and not strong_macro_short:
            add_candidate("LONG", "gold_early_impulse_long", 86.0, "Ruptura alcista inicial del rango con cuerpo y volumen.")

        # Setups de Pullback a la EMA20 (Entradas francotirador tras retroceso sano)
        if pullback_bounce_short and not counter_trend_short_veto and not strong_macro_long:
            add_candidate("SHORT", "gold_ema_pullback_short", 82.0, "Pullback bajista confirmado sobre EMA20.")
        if pullback_bounce_long and not counter_trend_long_veto and not strong_macro_short:
            add_candidate("LONG", "gold_ema_pullback_long", 82.0, "Pullback alcista confirmado sobre EMA20.")

        # Setups de Liquidez SMC
        if (pdh_sweep or sfp_bearish) and m5_structure_short:
            add_candidate("SHORT", "gold_smc_liquidity_hunt_short", 84.0, "Barrido de liquidez bajista confirmado en M5.", reversal=True)
        if (pdl_sweep or sfp_bullish) and m5_structure_long:
            add_candidate("LONG", "gold_smc_liquidity_hunt_long", 84.0, "Barrido de liquidez alcista confirmado en M5.", reversal=True)

        # Setups de Continuación Tendencial Local (M1) - Exige cercanía a EMA20 (no sobreextendido)
        momentum_3 = float(last_closed.get("momentum_3", 0.0))
        if (
            close_price > ema20
            and ema20 >= ema50
            and close_price > candle_open
            and momentum_3 > 0
            and dist_from_ema_atr <= 1.5  # No comprar alejado de la media
            and not overextended_long
            and (not exhausted_run_long or strong_macro_long)
            and not strong_macro_short
            and not is_chop_regime
        ):
            add_candidate("LONG", "gold_trend_continuation_long", 82.0, "Continuación alcista M1 con estructura local.")
        if (
            close_price < ema20
            and ema20 <= ema50
            and close_price < candle_open
            and momentum_3 < 0
            and dist_from_ema_atr <= 1.5  # No vender alejado de la media
            and not overextended_short
            and (not exhausted_run_short or strong_macro_short)
            and not strong_macro_long
            and not is_chop_regime
        ):
            add_candidate("SHORT", "gold_trend_continuation_short", 82.0, "Continuación bajista M1 con estructura local.")

        score = 0.0
        action = "HOLD"
        setup = "none"
        if candidates:
            score, action, setup, reasons = max(candidates, key=lambda item: item[0])

        sl_price = tp_price = None
        if action in {"LONG", "SHORT"}:
            risk_params = self.get_risk_parameters()
            sl_pct = max(risk_params.fixed_stop_loss_pct, self.configured_fixed_stop_loss_pct(0.0))
            min_gold_dist = risk_params.min_stop_distance_points
            sl_dist = max(atr * 1.5, close_price * sl_pct, min_gold_dist)
            sign = 1 if action == "LONG" else -1
            sl_price = close_price - sign * sl_dist
            tp_price = close_price + sign * sl_dist * 2.5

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
                "adx": adx,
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
        """Evalúa salidas de Oro respetando el espacio completo de 7 dólares."""
        session_info = self.get_session_info(self.candle_time(current_candle))
        # Salida obligatoria si entramos a Rollover diario para evitar spreads demoledores
        if session_info.state == MarketSessionState.ROLLOVER_PAUSE:
            return True, "gold_daily_rollover_exit", current_price

        # No cortar la posición anticipadamente: permitir que el Stop Loss de 7 USD, el breakeven y el trailing actúen
        return False, "", 0.0
