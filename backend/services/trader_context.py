from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd

from backend.signals.indicators import add_indicators, build_dataframe
from backend.signals.timeframes import (
    aggregate_closed_25m,
    build_closed_timeframe_context,
    summarize_timeframe,
    build_daily_liquidity_context,
)
from backend.v3.crypto_intelligence import ExnessCFDSnapshot
from backend.v3.weekend_intelligence import WeekendIntelligenceMode


class MarketContextMixin:
    """Construcción de contexto de mercado multi-timeframe e inteligencia."""

    def _get_market_context(self, row: pd.Series) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        # REDUCIDO de 20s a 5s para reducir lag en tendencias HTF
        if self.market_context_updated_at and now - self.market_context_updated_at < timedelta(seconds=5) and self.market_context_cache:
            return dict(self.market_context_cache)

        context: dict[str, Any] = {}
        timeframe_analysis = []
        # TTL por timeframe: HTF cambia lento, LTF necesita frescura.
        # Reduce ~60% del trabajo pandas/fetch por ciclo en CPUs débiles.
        _tf_ttl = {"5m": 8, "15m": 8, "20m": 8, "30m": 8, "1h": 120, "2h": 120, "3h": 120, "4h": 120}
        for timeframe in ("5m", "15m", "20m", "30m", "1h", "2h", "3h", "4h"):
            cached_tf = self._tf_context_cache.get(timeframe)
            if cached_tf is not None and (now - cached_tf[0]).total_seconds() < _tf_ttl[timeframe]:
                _, c_signals, c_summary, c_df, c_aux = cached_tf
                if c_df is not None:
                    self.timeframe_dataframes[timeframe] = c_df
                context.update(c_signals)
                timeframe_analysis.append(c_summary)
                if c_aux is not None:
                    context.update(c_aux[0])
                    timeframe_analysis.append(c_aux[1])
                continue
            try:
                raw = self.client.fetch_ohlcv(
                    self.symbol,
                    timeframe,
                    limit=605 if timeframe == "5m" else 120,
                    include_current=False,
                )
                if raw:
                    df = add_indicators(build_dataframe(raw))
                    if len(df) < 3:
                        continue
                    self.timeframe_dataframes[timeframe] = df
                    signals = build_closed_timeframe_context(df, timeframe)
                    context.update(signals)
                    summary = summarize_timeframe(signals, timeframe)
                    timeframe_analysis.append(summary)
                    aux = None
                    if timeframe == "5m":
                        bars_25m = aggregate_closed_25m(df)
                        if len(bars_25m) >= 50:
                            signals_25m = build_closed_timeframe_context(add_indicators(bars_25m), "25m")
                            context.update(signals_25m)
                            aux = (signals_25m, summarize_timeframe(signals_25m, "25m"))
                            timeframe_analysis.append(aux[1])
                    self._tf_context_cache[timeframe] = (now, signals, summary, df, aux)
            except Exception:
                self.logger.debug("No se pudo construir contexto %s para %s", timeframe, self.symbol)

        context["timeframe_analysis"] = timeframe_analysis
        try:
            raw_daily = self.client.fetch_ohlcv(
                self.symbol,
                "1d",
                limit=5,
                include_current=True,
            )
            if raw_daily:
                daily_df = build_dataframe(raw_daily)
                self.timeframe_dataframes["1d"] = daily_df
                context.update(build_daily_liquidity_context(daily_df))
        except Exception:
            self.logger.debug("No se pudo calcular PDH/PDL para %s", self.symbol)

        t1h = bool(context.get("trend_1h_aligned", False))
        t15m = bool(context.get("trend_15m_aligned", False))
        b1h = bool(context.get("trend_1h_bearish", False))
        b15m = bool(context.get("trend_15m_bearish", False))

        adx_val = float(row.get("adx", row.get("adx_14", 20.0)))
        s1h_bull = bool(context.get("structure_1h_bullish", False))
        s1h_bear = bool(context.get("structure_1h_bearish", False))

        # Clasificación estricta de régimen de mercado:
        if (t1h and t15m) or (t1h and s1h_bull and not b15m):
            market_regime = "STRONG_TREND_BULLISH" if adx_val >= 20.0 else "tendencia_alcista"
            htf_bias = "BULLISH"
        elif (b1h and b15m) or (b1h and s1h_bear and not t15m):
            market_regime = "STRONG_TREND_BEARISH" if adx_val >= 20.0 else "bajista"
            htf_bias = "BEARISH"
        elif adx_val < 18.0 or (t1h and b15m) or (b1h and t15m):
            market_regime = "RANGING_CHOP"
            htf_bias = "NEUTRAL"
        else:
            market_regime = (
                "rango_constructivo"
                if (t1h or t15m)
                else ("rango_bajista" if (b1h or b15m) else "mixto")
            )
            htf_bias = "SIDEWAYS"

        context["trend_15m"] = "BULLISH" if t15m else ("BEARISH" if b15m else "SIDEWAYS")
        context["trend_1h"] = "BULLISH" if t1h else ("BEARISH" if b1h else "SIDEWAYS")
        context["trend_15m_aligned"] = t15m
        context["trend_15m_bearish"] = b15m
        context["trend_1h_aligned"] = t1h
        context["trend_1h_bearish"] = b1h
        context["trend_htf_bias"] = htf_bias
        context["market_regime"] = market_regime

        # Amplitud de mercado: publicar el sesgo H1 propio y leer el agregado
        # de todos los símbolos (detector "todos suben menos 3").
        try:
            from backend.services.market_breadth import get_market_breadth_tracker
            tracker = get_market_breadth_tracker()
            own_bias = "BULL" if t1h else ("BEAR" if b1h else "NEUTRAL")
            tracker.publish(self.symbol, own_bias)
            context["market_breadth"] = tracker.snapshot()
        except Exception:
            context["market_breadth"] = {}
        distance = abs(float(row.get("distance_from_ema20_pct", 0.0)))
        bb_width = float(row.get("bb_width_pct", 0.0))
        if distance > self.app_config.strategy.max_distance_from_ema20_pct:
            context["risk_state"] = "sobreextendido"
        elif 0 < bb_width < self.app_config.strategy.min_atr_pct * 4:
            context["risk_state"] = "compresion"
        else:
            context["risk_state"] = str(context["market_regime"])

        spread_pct = 1.0
        try:
            ticker = self.client.fetch_ticker(self.symbol)
            bid = float(ticker.get("bid") or 0.0)
            ask = float(ticker.get("ask") or 0.0)
            spread_pct = (ask - bid) / ask if ask > 0 and bid > 0 else 1.0
        except Exception as exc:
            self.logger.debug("Ticker no disponible para %s: %s", self.symbol, exc)
        context["micro_spread_pct"] = spread_pct
        ref_spread = float(getattr(self.app_config.strategy, "spread_limit_pct", 0.0015) or 0.0015)
        context["spread_ratio"] = (spread_pct / ref_spread) if (spread_pct < 1.0 and ref_spread > 0) else 999.0

        try:
            book = self.client.fetch_order_book(self.symbol, limit=20)
            bids = book.get("bids") or []
            asks = book.get("asks") or []
            bid_volume = sum(float(level[1]) for level in bids)
            ask_volume = sum(float(level[1]) for level in asks)
            total_volume = bid_volume + ask_volume
            context["order_book_imbalance"] = (
                (bid_volume - ask_volume) / total_volume if total_volume > 0 else 0.0
            )
            context["micro_liquidity_ok"] = bool(
                bids
                and asks
                and spread_pct <= self.app_config.strategy.spread_limit_pct
            )
        except Exception as exc:
            self.logger.debug("Libro de órdenes no disponible para %s: %s", self.symbol, exc)
            context["order_book_imbalance"] = 0.0
            context["micro_liquidity_ok"] = False
        self.market_context_cache = dict(context)
        self.market_context_updated_at = now
        return context

    def _evaluate_intelligence_context(
        self,
        *,
        entry_price: float,
        market_context: dict,
        approved: bool,
    ) -> dict[str, str]:
        """Evaluates Crypto, Weekend, and RealTimeNews intelligence as informative context only."""
        now_utc = datetime.now(timezone.utc)
        is_crypto = WeekendIntelligenceMode.is_24_7_crypto(self.symbol)
        is_closed = WeekendIntelligenceMode.is_market_closed(now_utc=now_utc, symbol=self.symbol)
        weekend_intel = f"crypto_24_7={is_crypto},market_closed={is_closed},influenced=False"

        news_impact = "NONE"
        news_sentiment = 0.0
        news_events_count = 0
        try:
            raw_items = market_context.get("news_items") or []
            classified = self.real_time_news_engine.ingest_news_items(
                raw_items,
                technical_confirmed=bool(approved),
            )
            news_events_count = len(classified)
            if classified:
                news_impact = str(classified[0].impact_level)
                news_sentiment = float(classified[0].sentiment_score)
        except Exception as exc:
            self.logger.debug("RealTimeNewsEngine advisory skipped for %s: %s", self.symbol, exc)
        news_intel = f"impact={news_impact},events={news_events_count},influenced=False"

        crypto_intel = "N/A"
        if is_crypto:
            try:
                bid = float(market_context.get("bid") or entry_price or 0.0)
                ask = float(market_context.get("ask") or entry_price or 0.0)
                spread_usd = max(0.0, ask - bid) if (ask > 0 and bid > 0) else 0.0
                cfd_snap = ExnessCFDSnapshot(
                    symbol=self.symbol,
                    bid=bid,
                    ask=ask,
                    spread_usd=spread_usd,
                    volume_min=0.01,
                    contract_size=1.0,
                )
                report = self.crypto_intelligence.analyze(
                    cfd=cfd_snap,
                    frames=self.timeframe_dataframes,
                    external=None,
                    as_of_utc=now_utc.isoformat(),
                    news_impact_level=news_impact,
                    news_sentiment=news_sentiment,
                )
                crypto_intel = (
                    f"bias={report.structure_bias},move={report.move_pct:.2f}%,"
                    f"cand={report.candidate_strategy},influenced=False"
                )
            except Exception as exc:
                self.logger.debug("CryptoIntelligenceEngine advisory skipped for %s: %s", self.symbol, exc)
                crypto_intel = "ERROR,influenced=False"

        return {
            "crypto_intel": crypto_intel,
            "weekend_intel": weekend_intel,
            "news_intel": news_intel,
        }
