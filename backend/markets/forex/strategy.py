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
from backend.markets.forex.risk_profile import ForexRiskProfile


class ForexMarketStrategy(BaseMarketStrategy):
    """Estrategia Institucional de Tendencia Multitemporal (HTF H1/M15) y Filtros de Momentum para Forex.

    Reglas Clave:
    1. Alineación de Tendencia HTF: Solo operar en la dirección de la tendencia mayor (H1 / M15).
       Prohibido terminantemente comprar si HTF es bajista, y vender si HTF es alcista.
    2. Filtro contra Caídas Libres y Spikes Verticales: Veta compras durante desplomes violentos
       (momentum adverso extremo o velas de impulso bajista >= 1.2-1.5x ATR) y veta ventas
       durante despegues parabólicos.
    3. Stop Loss Mínimo de 15 Pips: 0.150 en pares JPY y 0.00150 en EURUSD/pares estándar para
       nunca quedar dentro del spread del broker MT5 ni sufrir cacerías de liquidez por ruido.
    """

    def __init__(self, symbol: str = "EURUSDm", config: Any | None = None) -> None:
        super().__init__(symbol=symbol, category=MarketCategory.FOREX, config=config)

    def get_risk_parameters(self) -> MarketRiskParameters:
        trade_volume = self.configured_trade_volume()
        return ForexRiskProfile.get_parameters(self.symbol, trade_volume)

    def _evaluate_htf_alignment(
        self,
        market_context: dict[str, Any],
        closed_df: pd.DataFrame,
        close_price: float,
        direction: str,
    ) -> tuple[bool, list[str]]:
        """Evalúa si la dirección propuesta está estrictamente alineada con la tendencia mayor HTF.

        Inspecciona tanto claves booleanas (trend_1h_aligned, trend_15m_aligned, etc.)
        como textuales (trend_1h == 'BULLISH', market_regime).
        """
        reasons: list[str] = []

        # Señales HTF H1 (mutuamente excluyentes: prioriza tendencia H1, fallback a estructura solo si es neutral)
        h1_trend_bull = bool(
            market_context.get("trend_1h_aligned", False)
            or market_context.get("trend_1h", "") == "BULLISH"
        )
        h1_trend_bear = bool(
            market_context.get("trend_1h_bearish", False)
            or market_context.get("trend_1h", "") == "BEARISH"
        )
        if h1_trend_bull and not h1_trend_bear:
            h1_aligned, h1_bearish = True, False
        elif h1_trend_bear and not h1_trend_bull:
            h1_aligned, h1_bearish = False, True
        else:
            h1_struct_bull = bool(market_context.get("structure_1h_bullish", False))
            h1_struct_bear = bool(market_context.get("structure_1h_bearish", False))
            h1_aligned = h1_struct_bull and not h1_struct_bear
            h1_bearish = h1_struct_bear and not h1_struct_bull

        # Señales HTF M15 (mutuamente excluyentes)
        m15_trend_bull = bool(
            market_context.get("trend_15m_aligned", False)
            or market_context.get("trend_15m", "") == "BULLISH"
        )
        m15_trend_bear = bool(
            market_context.get("trend_15m_bearish", False)
            or market_context.get("trend_15m", "") == "BEARISH"
        )
        if m15_trend_bull and not m15_trend_bear:
            m15_aligned, m15_bearish = True, False
        elif m15_trend_bear and not m15_trend_bull:
            m15_aligned, m15_bearish = False, True
        else:
            m15_struct_bull = bool(market_context.get("structure_15m_bullish", False))
            m15_struct_bear = bool(market_context.get("structure_15m_bearish", False))
            m15_aligned = m15_struct_bull and not m15_struct_bear
            m15_bearish = m15_struct_bear and not m15_struct_bull

        # Régimen general reportado
        regime = str(market_context.get("market_regime", "")).lower()
        regime_bullish = "alcista" in regime or "bullish" in regime
        regime_bearish = "bajista" in regime or "bearish" in regime

        # Verificamos si existe contexto HTF en la llamada
        htf_keys = (
            "trend_1h_aligned", "trend_1h_bearish", "trend_15m_aligned", "trend_15m_bearish",
            "trend_1h", "trend_15m", "structure_1h_bullish", "structure_1h_bearish",
            "structure_15m_bullish", "structure_15m_bearish",
        )
        has_htf_context = any(key in market_context for key in htf_keys)

        last_closed = closed_df.iloc[-1]
        ema20 = float(last_closed.get("ema_20", close_price))
        ema50 = float(last_closed.get("ema_50", close_price))
        ema200 = float(last_closed.get("ema_200", close_price))

        if direction.upper() == "LONG":
            # 1. Veto Estricto: Si H1 o M15 son abiertamente bajistas, o el régimen es bajista -> VETO
            if h1_bearish or m15_bearish or regime_bearish:
                veto_reasons = []
                if h1_bearish:
                    veto_reasons.append("H1 es bajista")
                if m15_bearish:
                    veto_reasons.append("M15 es bajista")
                if regime_bearish:
                    veto_reasons.append("régimen macro bajista")
                reasons.append(f"Veto HTF LONG: {', '.join(veto_reasons)}.")
                return False, reasons

            # 2. Requisito Positivo de Alineación
            if has_htf_context:
                htf_ok = (h1_aligned or m15_aligned or regime_bullish)
                if not htf_ok:
                    reasons.append("Falta confirmación de tendencia alcista en HTF (H1/M15 neutro o lateral).")
                    return False, reasons
                if h1_aligned:
                    reasons.append("Alineación confirmada en H1 alcista.")
                if m15_aligned:
                    reasons.append("Alineación confirmada en M15 alcista.")
                return True, reasons
            else:
                # Sin contexto HTF explícito: exigir alineación local estricta de EMAs
                local_bullish = ema20 > ema50 > ema200 and close_price >= ema20
                if not local_bullish:
                    reasons.append("Falta alineación de tendencia local alcista (EMA20 > EMA50 > EMA200).")
                    return False, reasons
                reasons.append("Alineación de tendencia local alcista verificada.")
                return True, reasons

        elif direction.upper() == "SHORT":
            # 1. Veto Estricto: Si H1 o M15 son abiertamente alcistas, o el régimen es alcista -> VETO
            if h1_aligned or m15_aligned or regime_bullish:
                veto_reasons = []
                if h1_aligned:
                    veto_reasons.append("H1 es alcista")
                if m15_aligned:
                    veto_reasons.append("M15 es alcista")
                if regime_bullish:
                    veto_reasons.append("régimen macro alcista")
                reasons.append(f"Veto HTF SHORT: {', '.join(veto_reasons)}.")
                return False, reasons

            # 2. Requisito Positivo de Alineación
            if has_htf_context:
                htf_ok = (h1_bearish or m15_bearish or regime_bearish)
                if not htf_ok:
                    reasons.append("Falta confirmación de tendencia bajista en HTF (H1/M15 neutro o lateral).")
                    return False, reasons
                if h1_bearish:
                    reasons.append("Alineación confirmada en H1 bajista.")
                if m15_bearish:
                    reasons.append("Alineación confirmada en M15 bajista.")
                return True, reasons
            else:
                # Sin contexto HTF explícito: exigir alineación local estricta de EMAs
                local_bearish = ema20 < ema50 < ema200 and close_price <= ema20
                if not local_bearish:
                    reasons.append("Falta alineación de tendencia local bajista (EMA20 < EMA50 < EMA200).")
                    return False, reasons
                reasons.append("Alineación de tendencia local bajista verificada.")
                return True, reasons

        return False, ["Dirección no reconocida."]

    def _check_m1_momentum_confirmation(
        self,
        live_candle: pd.Series,
        closed_df: pd.DataFrame,
        atr: float,
        direction: str,
    ) -> tuple[bool, str]:
        """Verifica que el momentum M1 actual esté alineado con la dirección propuesta.

        Retorna (is_confirmed, motivo).
        - Para LONG: requiere que el precio esté subiendo o mostrando rechazo inferior
        - Para SHORT: requiere que el precio esté bajando o mostrando rechazo superior
        """
        last_closed = closed_df.iloc[-1]
        close_price = float(live_candle.get("close", last_closed.get("close", 0.0)))
        last_open = float(last_closed.get("open", close_price))
        live_open = float(live_candle.get("open", close_price))
        
        # Momentum M1 reciente (últimas 3 velas)
        if len(closed_df) >= 3:
            recent_3 = closed_df.iloc[-3:]
            prev_close = float(recent_3.iloc[0]["close"])
            mid_close = float(recent_3.iloc[1]["close"])
            curr_close = float(recent_3.iloc[2]["close"])
            
            # Calcular tendencia de las últimas 3 velas
            m1_trend_up = curr_close > mid_close > prev_close
            m1_trend_down = curr_close < mid_close < prev_close
            m1_momentum = (curr_close - prev_close) / max(prev_close, 1e-9)
        else:
            m1_trend_up = close_price > last_open
            m1_trend_down = close_price < last_open
            m1_momentum = (close_price - last_open) / max(last_open, 1e-9)

        if direction.upper() == "LONG":
            # Para LONG: el precio debe estar subiendo o al menos no cayendo con fuerza
            if m1_trend_down and m1_momentum < -0.0005:
                return False, f"Momentum M1 bajista activo ({m1_momentum:.4f}) contradice señal LONG"
            
            # Si la vela actual está cayendo significativamente, no entrar
            if close_price < live_open and (live_open - close_price) / live_open > 0.0003:
                return False, f"Vela M1 en caída activa ({(live_open - close_price)/live_open:.4f}) - riesgo de entrada LONG"
            
            return True, "Momentum M1 alineado con LONG"
        
        elif direction.upper() == "SHORT":
            # Para SHORT: el precio debe estar bajando o al menos no subiendo con fuerza
            if m1_trend_up and m1_momentum > 0.0005:
                return False, f"Momentum M1 alcista activo ({m1_momentum:.4f}) contradice señal SHORT"
            
            # Si la vela actual está subiendo significativamente, no entrar
            if close_price > live_open and (close_price - live_open) / live_open > 0.0003:
                return False, f"Vela M1 en subida activa ({(close_price - live_open)/live_open:.4f}) - riesgo de entrada SHORT"
            
            return True, "Momentum M1 alineado con SHORT"
        
        return False, "Dirección no reconocida"

    def _check_htf_reversal_risk(
        self,
        closed_df: pd.DataFrame,
        market_context: dict[str, Any],
        direction: str,
    ) -> tuple[bool, str]:
        """Detecta si el precio está girando en contra de la tendencia HTF.

        Retorna (has_reversal_risk, motivo).
        - Si HTF dice LONG pero el precio cae con fuerza → riesgo de reversión
        - Si HTF dice SHORT pero el precio sube con fuerza → riesgo de reversión
        """
        if len(closed_df) < 5:
            return False, ""
        
        last_closed = closed_df.iloc[-1]
        close_price = float(last_closed.get("close", 0.0))
        prev_closed = closed_df.iloc[-5]
        prev_close = float(prev_closed.get("close", close_price))
        
        # Cambio de precio en las últimas 5 velas
        price_change_pct = (close_price - prev_close) / max(prev_close, 1e-9)
        
        h1_aligned = bool(market_context.get("trend_1h_aligned", False))
        h1_bearish = bool(market_context.get("trend_1h_bearish", False))
        m15_aligned = bool(market_context.get("trend_15m_aligned", False))
        m15_bearish = bool(market_context.get("trend_15m_bearish", False))
        
        htf_bullish = h1_aligned or m15_aligned
        htf_bearish = h1_bearish or m15_bearish
        
        if direction.upper() == "LONG":
            # Si HTF es alcista pero el precio ha caído significativamente
            if htf_bullish and price_change_pct < -0.0015:
                return True, f"Reversión detectada: HTF alcista pero precio cayó {price_change_pct:.4f} en últimas 5 velas"
        
        elif direction.upper() == "SHORT":
            # Si HTF es bajista pero el precio ha subido significativamente
            if htf_bearish and price_change_pct > 0.0015:
                return True, f"Reversión detectada: HTF bajista pero precio subió {price_change_pct:.4f} en últimas 5 velas"
        
        return False, ""

    def _check_adverse_impulse_or_freefall(
        self,
        live_candle: pd.Series,
        closed_df: pd.DataFrame,
        atr: float,
        direction: str,
    ) -> tuple[bool, str]:
        """Filtro contra caídas libres y spikes verticales parabólicos.

        Retorna (is_blocked, motivo).
        - Para LONG: detecta desplomes activos, velas rojas gigantes (>= 1.2-1.5x ATR) y momentum de caída libre.
        - Para SHORT: detecta disparos parabólicos alcistas, velas verdes gigantes y momentum adverso violento.
        """
        last_closed = closed_df.iloc[-1]
        close_price = float(last_closed.get("close", 0.0))
        last_open = float(last_closed.get("open", close_price))
        last_high = float(last_closed.get("high", close_price))
        last_low = float(last_closed.get("low", close_price))
        body = abs(close_price - last_open)

        live_open = float(live_candle.get("open", close_price))
        live_close = float(live_candle.get("close", close_price))

        mom1 = float(last_closed.get("momentum_1", 0.0))
        mom3 = float(last_closed.get("momentum_3", 0.0))
        mom5 = float(last_closed.get("momentum_5", 0.0))
        rsi = float(last_closed.get("rsi_14", 50.0))

        if direction.upper() == "LONG":
            # 1. Desplome en la vela activa en vivo (caída libre inmediata)
            if live_close < live_open and (live_open - live_close) >= 1.2 * atr:
                return True, f"Vela en vivo en caída libre acelerada (drop={(live_open - live_close):.5f} >= 1.2*ATR)"

            # 2. Vela cerrada previa con cuerpo bajista de gran tamaño (impulso adverso contra compras)
            if close_price < last_open:
                if body >= 1.5 * atr:
                    return True, f"Vela cerrada previa con impulso bajista severo (cuerpo={body:.5f} >= 1.5*ATR)"
                lower_wick = max(close_price - last_low, 0.0)
                if body >= 1.0 * atr and lower_wick <= body * 0.20:
                    return True, f"Vela cerrada bajista de convicción plena sin mecha de absorción (cuerpo={body:.5f})"

            # 3. Cascada de velas rojas consecutivas (desplome acumulado)
            if len(closed_df) >= 3:
                recent_3 = closed_df.iloc[-3:]
                c1, c2, c3 = recent_3.iloc[0], recent_3.iloc[1], recent_3.iloc[2]
                all_red = (c1["close"] < c1["open"]) and (c2["close"] < c2["open"]) and (c3["close"] < c3["open"])
                cum_drop = float(c1["open"]) - float(c3["close"])
                if all_red and cum_drop >= 2.0 * atr:
                    return True, f"Cascada bajista de 3 velas consecutivas acumulando caída de {cum_drop:.5f} (>= 2.0*ATR)"

            # 4. Momentum adverso extremo hacia abajo
            if mom1 < -0.0020 or mom3 < -0.0035 or mom5 < -0.0050:
                return True, f"Momentum bajista extremo adverso (m1={mom1:.4f}, m3={mom3:.4f}, m5={mom5:.4f})"

            # 5. Colapso del RSI (caída libre)
            if rsi < 30.0:
                return True, f"RSI en caída libre/colapso ({rsi:.1f} < 30.0)"

            return False, ""

        elif direction.upper() == "SHORT":
            # 1. Despegue vertical en la vela activa en vivo
            if live_close > live_open and (live_close - live_open) >= 1.2 * atr:
                return True, f"Vela en vivo en spike parabólico alcista (surge={(live_close - live_open):.5f} >= 1.2*ATR)"

            # 2. Vela cerrada previa con cuerpo alcista de gran tamaño (impulso adverso contra ventas)
            if close_price > last_open:
                if body >= 1.5 * atr:
                    return True, f"Vela cerrada previa con impulso alcista severo (cuerpo={body:.5f} >= 1.5*ATR)"
                upper_wick = max(last_high - close_price, 0.0)
                if body >= 1.0 * atr and upper_wick <= body * 0.20:
                    return True, f"Vela cerrada alcista de convicción plena sin mecha de rechazo superior (cuerpo={body:.5f})"

            # 3. Cascada de velas verdes consecutivas (cohete acumulado)
            if len(closed_df) >= 3:
                recent_3 = closed_df.iloc[-3:]
                c1, c2, c3 = recent_3.iloc[0], recent_3.iloc[1], recent_3.iloc[2]
                all_green = (c1["close"] > c1["open"]) and (c2["close"] > c2["open"]) and (c3["close"] > c3["open"])
                cum_surge = float(c3["close"]) - float(c1["open"])
                if all_green and cum_surge >= 2.0 * atr:
                    return True, f"Cascada alcista parabólica de 3 velas consecutivas subiendo {cum_surge:.5f} (>= 2.0*ATR)"

            # 4. Momentum adverso extremo hacia arriba
            if mom1 > 0.0020 or mom3 > 0.0035 or mom5 > 0.0050:
                return True, f"Momentum alcista extremo adverso (m1={mom1:.4f}, m3={mom3:.4f}, m5={mom5:.4f})"

            # 5. Sobrecompra vertical del RSI
            if rsi > 70.0:
                return True, f"RSI en sobrecompra vertical parabólica ({rsi:.1f} > 70.0)"

            return False, ""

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
                reasons=[f"Forex no operable en este horario: {session_info.reason}"],
            )

        if len(closed_df) < 25:
            return MarketAnalysisResult(
                symbol=self.symbol,
                category=self.category,
                timestamp=now,
                session_info=session_info,
                action="HOLD",
                score=0.0,
                confidence=0.0,
                setup_name="insufficient_data",
                reasons=["Datos históricos insuficientes para análisis Forex."],
            )

        last_closed = closed_df.iloc[-1]
        prev_closed = closed_df.iloc[-2] if len(closed_df) >= 2 else last_closed
        close_price = float(live_candle.get("close", last_closed.get("close", 0.0)))
        raw_atr = last_closed.get("atr_14")
        atr = float(raw_atr) if raw_atr is not None and not pd.isna(raw_atr) and float(raw_atr) > 0 else close_price * 0.001
        ema20 = float(last_closed.get("ema_20", close_price))
        ema50 = float(last_closed.get("ema_50", close_price))
        ema200 = float(last_closed.get("ema_200", close_price))
        rsi = float(last_closed.get("rsi_14", 50.0))
        adx = float(last_closed.get("adx", 20.0))

        last_open = float(last_closed.get("open", close_price))
        last_high = float(last_closed.get("high", close_price))
        last_low = float(last_closed.get("low", close_price))
        prev_low = float(prev_closed.get("low", last_low))
        prev_high = float(prev_closed.get("high", last_high))
        prev_ema20 = float(prev_closed.get("ema_20", ema20))
        candle_body = abs(close_price - last_open)
        lower_wick = max(min(close_price, last_open) - last_low, 0.0)
        upper_wick = max(last_high - max(close_price, last_open), 0.0)
        is_bull_pin = bool(last_closed.get("is_bullish_pinbar", False))
        is_bear_pin = bool(last_closed.get("is_bearish_pinbar", False))
        is_bull_eng = bool(last_closed.get("is_bullish_engulfing", False))
        is_bear_eng = bool(last_closed.get("is_bearish_engulfing", False))
        has_directional_adx = adx >= 15.0

        prior_window = closed_df.iloc[-21:-1] if len(closed_df) >= 21 else closed_df.iloc[:-1]
        prior_swing_low = float(prior_window["low"].min()) if not prior_window.empty else last_low
        prior_swing_high = float(prior_window["high"].max()) if not prior_window.empty else last_high

        bullish_alignment = ema20 > ema50 > ema200
        bearish_alignment = ema20 < ema50 < ema200

        # Evaluación de alineación HTF mayor (H1 / M15)
        htf_long_approved, htf_long_reasons = self._evaluate_htf_alignment(
            market_context, closed_df, close_price, "LONG"
        )
        htf_short_approved, htf_short_reasons = self._evaluate_htf_alignment(
            market_context, closed_df, close_price, "SHORT"
        )

        score = 0.0
        action = "HOLD"
        setup = "none"

        # EVALUACIÓN LONG
        if htf_long_approved:
            # NUEVO FILTRO: Confirmación de momentum M1
            m1_confirmed, m1_reason = self._check_m1_momentum_confirmation(
                live_candle, closed_df, atr, "LONG"
            )
            if not m1_confirmed:
                reasons.append(f"LONG descartado por momentum M1: {m1_reason}")
            
            # NUEVO FILTRO: Detección de reversión HTF
            has_reversal_risk, reversal_reason = self._check_htf_reversal_risk(
                closed_df, market_context, "LONG"
            )
            if has_reversal_risk:
                reasons.append(f"LONG descartado por riesgo de reversión: {reversal_reason}")
            
            # Filtro existente: caída libre
            is_freefall, freefall_reason = self._check_adverse_impulse_or_freefall(
                live_candle, closed_df, atr, "LONG"
            )
            if is_freefall:
                reasons.append(f"LONG descartado por filtro contra caída libre: {freefall_reason}")
            
            # Solo proceder si todos los filtros pasan
            if m1_confirmed and not has_reversal_risk and not is_freefall:
                dist_ema20 = (close_price - ema20) / max(ema20, 1e-9)
                touched_value = (
                    last_low <= ema20 * 1.0003
                    or prev_low <= prev_ema20 * 1.0003
                    or last_low <= ema50 * 1.0005
                )
                is_pullback_zone = close_price >= ema50 * 0.9990 and abs(dist_ema20) <= 0.0018 and touched_value
                has_rejection_or_bounce = (
                    (close_price > last_open and candle_body >= atr * 0.25 and close_price >= ema20 * 0.9998)
                    or is_bull_pin
                    or is_bull_eng
                    or lower_wick >= candle_body * 0.50
                )
                is_liquidity_sweep = (
                    len(prior_window) >= 10
                    and last_low < prior_swing_low
                    and close_price > prior_swing_low
                    and close_price > last_open
                    and (is_bull_pin or is_bull_eng or lower_wick >= candle_body * 0.50)
                )

                if is_liquidity_sweep and has_directional_adx:
                    score = 78.0 + (8.0 if bullish_alignment else 0.0)
                    setup = "forex_liquidity_sweep_long"
                    reasons.extend(htf_long_reasons)
                    reasons.append("Barrido de liquidez inferior con recuperación y rechazo alcista.")
                    action = "LONG"
                elif is_pullback_zone and has_rejection_or_bounce and has_directional_adx and 38.0 <= rsi <= 66.0:
                    score = 68.0
                    setup = "forex_htf_trend_pullback_long"
                    reasons.extend(htf_long_reasons)
                    reasons.append("Retroceso sano a zona EMA20/EMA50 con confirmación alcista.")

                    if bullish_alignment:
                        score += 12.0
                        reasons.append("Estructura triple EMA local alineada al alza.")
                    if lower_wick >= candle_body * 0.50 or is_bull_pin or is_bull_eng:
                        score += 10.0
                        reasons.append("Rechazo inferior con vela de convicción compradora.")

                    if score >= 68.0:
                        action = "LONG"
                else:
                    reasons.append("LONG descartado: no se cumplen condiciones de pullback/liquidity sweep")
            else:
                if not m1_confirmed:
                    pass  # Ya agregado arriba
                elif has_reversal_risk:
                    pass  # Ya agregado arriba
                elif is_freefall:
                    pass  # Ya agregado arriba
        else:
            reasons.extend(htf_long_reasons)

        # EVALUACIÓN SHORT (solo si no se activó LONG)
        if action == "HOLD" and htf_short_approved:
            # NUEVO FILTRO: Confirmación de momentum M1
            m1_confirmed, m1_reason = self._check_m1_momentum_confirmation(
                live_candle, closed_df, atr, "SHORT"
            )
            if not m1_confirmed:
                reasons.append(f"SHORT descartado por momentum M1: {m1_reason}")
            
            # NUEVO FILTRO: Detección de reversión HTF
            has_reversal_risk, reversal_reason = self._check_htf_reversal_risk(
                closed_df, market_context, "SHORT"
            )
            if has_reversal_risk:
                reasons.append(f"SHORT descartado por riesgo de reversión: {reversal_reason}")
            
            # Filtro existente: spike vertical
            is_spike, spike_reason = self._check_adverse_impulse_or_freefall(
                live_candle, closed_df, atr, "SHORT"
            )
            if is_spike:
                reasons.append(f"SHORT descartado por filtro contra spike vertical: {spike_reason}")
            
            # Solo proceder si todos los filtros pasan
            if m1_confirmed and not has_reversal_risk and not is_spike:
                dist_ema20 = (close_price - ema20) / max(ema20, 1e-9)
                touched_value = (
                    last_high >= ema20 * 0.9997
                    or prev_high >= prev_ema20 * 0.9997
                    or last_high >= ema50 * 0.9995
                )
                is_pullback_zone = close_price <= ema50 * 1.0010 and abs(dist_ema20) <= 0.0018 and touched_value
                has_rejection_or_bounce = (
                    (close_price < last_open and candle_body >= atr * 0.25 and close_price <= ema20 * 1.0002)
                    or is_bear_pin
                    or is_bear_eng
                    or upper_wick >= candle_body * 0.50
                )
                is_liquidity_sweep = (
                    len(prior_window) >= 10
                    and last_high > prior_swing_high
                    and close_price < prior_swing_high
                    and close_price < last_open
                    and (is_bear_pin or is_bear_eng or upper_wick >= candle_body * 0.50)
                )

                if is_liquidity_sweep and has_directional_adx:
                    score = 78.0 + (8.0 if bearish_alignment else 0.0)
                    setup = "forex_liquidity_sweep_short"
                    reasons.extend(htf_short_reasons)
                    reasons.append("Barrido de liquidez superior con recuperación y rechazo bajista.")
                    action = "SHORT"
                elif is_pullback_zone and has_rejection_or_bounce and has_directional_adx and 34.0 <= rsi <= 62.0:
                    score = 68.0
                    setup = "forex_htf_trend_pullback_short"
                    reasons.extend(htf_short_reasons)
                    reasons.append("Retroceso técnico a zona EMA20/EMA50 con confirmación bajista.")

                    if bearish_alignment:
                        score += 12.0
                        reasons.append("Estructura triple EMA local alineada a la baja.")
                    if upper_wick >= candle_body * 0.50 or is_bear_pin or is_bear_eng:
                        score += 10.0
                        reasons.append("Rechazo superior con vela de convicción vendedora.")

                    if score >= 68.0:
                        action = "SHORT"
                else:
                    reasons.append("SHORT descartado: no se cumplen condiciones de pullback/liquidity sweep")
            else:
                if not m1_confirmed:
                    pass  # Ya agregado arriba
                elif has_reversal_risk:
                    pass  # Ya agregado arriba
                elif is_spike:
                    pass  # Ya agregado arriba
        elif action == "HOLD" and not htf_long_approved:
            reasons.extend(htf_short_reasons)

        # Cálculo de Stop Loss y Take Profit exigiendo un mínimo estricto de 15 pips
        sl_price = None
        tp_price = None
        risk_params = self.get_risk_parameters()
        sl_pct = max(risk_params.fixed_stop_loss_pct, self.configured_fixed_stop_loss_pct(0.0))
        min_pip_distance = ForexRiskProfile.get_min_stop_distance(self.symbol, min_pips=15.0)

        if action in ("LONG", "SHORT"):
            sl_price = ForexRiskProfile.calculate_stop_loss(
                symbol=self.symbol,
                entry_price=close_price,
                direction=action,
                atr=atr,
                fixed_sl_pct=sl_pct,
            )
            tp_price = ForexRiskProfile.calculate_take_profit(
                symbol=self.symbol,
                entry_price=close_price,
                direction=action,
                sl_price=sl_price,
                risk_reward_ratio=2.0,
            )
            actual_sl_pips = round(abs(close_price - sl_price) / ForexRiskProfile.get_pip_unit(self.symbol), 1)
            reasons.append(f"Stop Loss calibrado a {actual_sl_pips} pips (mínimo exigido: 15.0 pips).")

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
                "ema200": ema200,
                "htf_long_approved": htf_long_approved,
                "htf_short_approved": htf_short_approved,
                "min_stop_distance_price": min_pip_distance,
            },
            metadata={
                "min_pip_distance": min_pip_distance,
                "sl_distance_pips": round(abs(close_price - sl_price) / ForexRiskProfile.get_pip_unit(self.symbol), 1) if sl_price else 0.0,
                "tp_distance_pips": round(abs(close_price - tp_price) / ForexRiskProfile.get_pip_unit(self.symbol), 1) if tp_price else 0.0,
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
        if session_info.state == MarketSessionState.ROLLOVER_PAUSE:
            return True, "forex_rollover_close", current_price

        # Las salidas intrasesión se dejan a SL, Break-Even (+0.25R), Trailing Stop y Profit Lock reales
        # para no liquidar operaciones en centavos por oscilaciones breves de M15/H1.
        return False, "", 0.0
