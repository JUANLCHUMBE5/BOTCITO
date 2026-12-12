from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import pandas as pd

from backend.markets.base.base_strategy import BaseMarketStrategy
from backend.markets.base.market_types import (
    MarketCategory,
    MarketAnalysisResult,
    MarketRiskParameters,
)
from backend.markets.crypto.risk_profile import CryptoRiskProfile
from backend.signals.indicators import candle_size_ratios


class CryptoMarketStrategy(BaseMarketStrategy):
    """Estrategia de Momentum Breakout 24/7 y Volatilidad Dinámica para Criptomonedas."""

    def __init__(self, symbol: str = "BTCUSDTm", config: Any | None = None) -> None:
        super().__init__(symbol=symbol, category=MarketCategory.CRYPTO, config=config)

    def get_risk_parameters(self) -> MarketRiskParameters:
        trade_volume = self.configured_trade_volume()
        return CryptoRiskProfile.get_parameters(self.symbol, trade_volume)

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
                reasons=[f"Operativa bloqueada por sesión: {session_info.reason}"],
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
                reasons=["Datos históricos insuficientes para análisis Cripto."],
            )

        last_closed = closed_df.iloc[-1]
        close_price = float(live_candle.get("close", last_closed.get("close", 0.0)))
        atr = float(last_closed.get("atr_14", close_price * 0.003))
        ema20 = float(last_closed.get("ema_20", close_price))
        ema50 = float(last_closed.get("ema_50", close_price))
        rsi = float(last_closed.get("rsi_14", 50.0))
        volume = float(live_candle.get("volume", last_closed.get("volume", 0.0)))
        vol_ma = float(last_closed.get("volume_ma_20", volume or 1.0))
        rvol = volume / vol_ma if vol_ma > 0 else 1.0

        sym_upper = self.symbol.upper()
        if "XRP" in sym_upper:
            crypto_label = "XRP"
            setup_prefix = "xrp"
        elif "BTC" in sym_upper:
            crypto_label = "BTC"
            setup_prefix = "btc"
        elif "ETH" in sym_upper:
            crypto_label = "ETH"
            setup_prefix = "eth"
        elif "SOL" in sym_upper:
            crypto_label = "SOL"
            setup_prefix = "sol"
        else:
            crypto_label = "Cripto"
            setup_prefix = "crypto"

        # La última fila cerrada es la vela que genera la señal (`live_candle`).
        # El rango de referencia debe usar únicamente las 10 velas anteriores;
        # incluir la vela señal vuelve imposible romper su propio high/low.
        breakout_history = closed_df.iloc[:-1]
        if breakout_history.empty:
            breakout_history = closed_df
        reference_bars = breakout_history.tail(10)
        high_10 = float(reference_bars["high"].max())
        low_10 = float(reference_bars["low"].min())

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

        # Evaluación Independiente de LONG
        long_candidate: tuple[float, str, str, list[str]] | None = None
        breakout_long = close_price > high_10 and rvol >= 1.10 and not is_chop

        strategy_config = getattr(self.config, "strategy", None)
        symbol_overrides = getattr(strategy_config, "symbol_overrides", {})
        symbol_settings = symbol_overrides.get(self.symbol, {}) if isinstance(symbol_overrides, dict) else {}
        impulse_volume_min = float(symbol_settings.get("exceptional_m1_volume_ratio", 1.10))
        impulse_body_atr_min = float(symbol_settings.get("exceptional_m1_body_atr_ratio", 0.20))
        requires_both_htfs = bool(symbol_settings.get("exceptional_m1_requires_both_higher_timeframes", True))
        live_open = float(live_candle.get("open", close_price))
        body_to_range, body_atr_ratio, _ = candle_size_ratios(live_candle, atr)
        trend_long = (
            ema20 > ema50 and close_price > ema20 and 45 <= rsi <= 72
            and close_price > live_open and body_atr_ratio >= 0.45
        )
        breakout_extension_atr = (close_price - high_10) / max(atr, 1e-9)
        htf_impulse_confirmed = (
            htf_bullish and m15_aligned
            if requires_both_htfs
            else htf_bullish or m15_aligned
        )
        # Captura rupturas fuertes aunque el RSI ya esté alto, pero solo si la
        # vela y el volumen confirman y M15+H1 acompañan. Evita perseguir un pico.
        impulse_breakout_long = bool(
            not is_chop
            and htf_impulse_confirmed
            and close_price > ema20
            and close_price > live_open
            and breakout_extension_atr >= 0.12
            and body_atr_ratio >= impulse_body_atr_min
            and rvol >= impulse_volume_min
            and rsi <= 90.0
        )

        if rsi <= 75.0 or impulse_breakout_long:
            valid_long_setup = (
                (trend_long and (htf_bullish or m15_aligned))
                or (breakout_long and (rvol >= 1.15 or htf_bullish or m15_aligned))
                or impulse_breakout_long
            )
            if valid_long_setup:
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
                        l_score = 55.0
                        l_setup = (
                            f"{setup_prefix}_impulse_breakout_long"
                            if impulse_breakout_long
                            else (f"{setup_prefix}_momentum_breakout_long" if breakout_long else f"{setup_prefix}_trend_long")
                        )
                        l_reasons = [f"Fuerza compradora en {crypto_label} con momentum expansivo."]

                        if impulse_breakout_long:
                            l_score += 15.0
                            l_reasons.append(
                                f"Ruptura impulsiva: extensión {breakout_extension_atr:.2f} ATR, "
                                f"cuerpo {body_atr_ratio:.2f} ATR y RVOL {rvol:.2f}x con M15+H1 alineados."
                            )
                        elif breakout_long:
                            l_score += 15.0
                            l_reasons.append(f"Ruptura de rango de 10 velas con RVOL de {rvol:.2f}x.")
                        if trend_long:
                            l_score += 10.0
                            l_reasons.append("Tendencia alcista confirmada EMA20 > EMA50.")
                        if htf_bullish or m15_aligned:
                            l_score += 10.0
                            l_reasons.append("Alineación alcista confirmada en temporalidad mayor.")

                        if l_score >= 50.0:
                            long_candidate = (l_score, "LONG", l_setup, l_reasons)

        # Evaluación Independiente de SHORT
        short_candidate: tuple[float, str, str, list[str]] | None = None
        breakout_short = close_price < low_10 and rvol >= 1.10 and not is_chop
        trend_short = (
            ema20 < ema50 and close_price < ema20 and 28 <= rsi <= 55
            and close_price < live_open and body_atr_ratio >= 0.45
        )
        htf_short_confirmed = (
            htf_bearish and m15_bearish if requires_both_htfs else htf_bearish or m15_bearish
        )
        short_extension_atr = (low_10 - close_price) / max(atr, 1e-9)
        impulse_breakout_short = (
            not is_chop and htf_short_confirmed and not h1_aligned and not m15_aligned
            and close_price < min(ema20, live_open)
            and short_extension_atr >= 0.12
            and (ema20 - close_price) / max(atr, 1e-9) <= 2.8
            and body_atr_ratio >= max(1.2, impulse_body_atr_min) and body_to_range >= 0.60
            and rvol >= max(1.15, impulse_volume_min) and rsi >= 10.0
        )

        if rsi >= 25.0 or impulse_breakout_short:
            valid_short_setup = (
                (trend_short and (htf_bearish or m15_bearish))
                or (breakout_short and (rvol >= 1.15 or htf_bearish or m15_bearish))
                or impulse_breakout_short
            )
            if valid_short_setup:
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
                        s_score = 55.0
                        if impulse_breakout_short:
                            s_setup = f"{setup_prefix}_impulse_breakout_short"
                        elif breakout_short:
                            s_setup = f"{setup_prefix}_momentum_breakout_short"
                        else:
                            s_setup = f"{setup_prefix}_trend_short"
                        s_reasons = [f"Presión vendedora institucional en {crypto_label} con aceleración bajista."]

                        if breakout_short:
                            s_score += 15.0
                            s_reasons.append(f"Ruptura a la baja de soporte de 10 velas con RVOL de {rvol:.2f}x.")
                        if trend_short:
                            s_score += 10.0
                            s_reasons.append("Estructura bajista EMA20 < EMA50.")
                        if htf_bearish or m15_bearish:
                            s_score += 10.0
                            s_reasons.append("Alineación bajista confirmada en temporalidad mayor.")

                        if s_score >= 50.0:
                            short_candidate = (s_score, "SHORT", s_setup, s_reasons)

        # Selección imparcial e independiente del mejor candidato direccional
        candidates = [c for c in (long_candidate, short_candidate) if c is not None]
        if candidates:
            score, action, setup, reasons = max(candidates, key=lambda item: item[0])
        else:
            reasons = [
                "Sin señal confirmada: ninguna combinación de tendencia o ruptura cumple los filtros.",
                f"Tendencia LONG={trend_long}; SHORT={trend_short}; ruptura LONG={breakout_long}; SHORT={breakout_short}.",
                f"H1 alcista={htf_bullish}; bajista={htf_bearish}; M15 alcista={m15_aligned}; bajista={m15_bearish}.",
                f"RSI={rsi:.2f}; volumen relativo={rvol:.2f}x; mínimo ruptura=1.20x; rango lateral={is_chop}.",
            ]

        # Cálculo de Stop Loss dinámico con holgura contra spread y Take Profit amplio (1:2.5 RR)
        sl_price = None
        tp_price = None
        risk_params = self.get_risk_parameters()
        sl_pct = max(risk_params.fixed_stop_loss_pct, self.configured_fixed_stop_loss_pct(0.0))
        min_crypto_dist = risk_params.min_stop_distance_points

        if action == "LONG":
            sl_dist = max(atr * 1.5, close_price * sl_pct, min_crypto_dist)
            sl_price = close_price - sl_dist
            tp_price = close_price + sl_dist * 2.5
        elif action == "SHORT":
            sl_dist = max(atr * 1.5, close_price * sl_pct, min_crypto_dist)
            sl_price = close_price + sl_dist
            tp_price = close_price - sl_dist * 2.5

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
                "rvol": rvol,
                "ema20": ema20,
                "ema50": ema50,
            },
        )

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
        if len(closed_df) >= 3 and "close" in closed_df.columns:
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
            if m1_trend_down and m1_momentum < -0.001:
                return False, f"Momentum M1 bajista activo ({m1_momentum:.4f}) contradice señal LONG"
            
            if close_price < live_open and (live_open - close_price) / live_open > 0.0005:
                return False, f"Vela M1 en caída activa ({(live_open - close_price)/live_open:.4f}) - riesgo de entrada LONG"
            
            return True, "Momentum M1 alineado con LONG"
        
        elif direction.upper() == "SHORT":
            if m1_trend_up and m1_momentum > 0.001:
                return False, f"Momentum M1 alcista activo ({m1_momentum:.4f}) contradice señal SHORT"
            
            if close_price > live_open and (close_price - live_open) / live_open > 0.0005:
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
        
        price_change_pct = (close_price - prev_close) / max(prev_close, 1e-9)
        
        h1_aligned = bool(market_context.get("trend_1h_aligned", False))
        h1_bearish = bool(market_context.get("trend_1h_bearish", False))
        m15_aligned = bool(market_context.get("trend_15m_aligned", False))
        m15_bearish = bool(market_context.get("trend_15m_bearish", False))
        
        htf_bullish = h1_aligned or m15_aligned
        htf_bearish = h1_bearish or m15_bearish
        
        if direction.upper() == "LONG":
            if htf_bullish and price_change_pct < -0.002:
                return True, f"Reversión detectada: HTF alcista pero precio cayó {price_change_pct:.4f} en últimas 5 velas"
        
        elif direction.upper() == "SHORT":
            if htf_bearish and price_change_pct > 0.002:
                return True, f"Reversión detectada: HTF bajista pero precio subió {price_change_pct:.4f} en últimas 5 velas"
        
        return False, ""

    def evaluate_exit(
        self,
        position: Any,
        current_price: float,
        current_candle: pd.Series | None,
        market_context: dict[str, Any],
    ) -> tuple[bool, str, float]:
        """Delega la salida de Cripto a SL, Break-Even (+0.25R), Trailing Stop y Profit Lock reales
        para evitar cierres prematuros en centavos por ruido M1/HTF.
        """
        return False, "", 0.0
