"""Modelos, catálogo de conocimiento y helpers del RAG Knowledge v3."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _tokenize(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9_]+", (text or "").lower()) if len(tok) >= 2}


def _sha256_payload(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------------------
# Dataclasses: RAG Knowledge Intelligence
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class KnowledgeEntry:
    """Unidad de conocimiento técnico verificable (separada de experiencia operativa)."""

    entry_id: str
    source_id: str
    author: str
    title: str
    year: int
    identifier: str
    access_scope: str  # "public_methodology_summary" | "internal_verified_audit" | "oos_validated_report"
    evidence_tier: str  # "peer_reviewed_methodology" | "internal_verified_audit" | "oos_validated"
    concepts: tuple[str, ...]
    tags: tuple[str, ...]
    markets: tuple[str, ...]
    regimes: tuple[str, ...]
    engines: tuple[str, ...]
    summary: str
    falsifiable_rule: str
    version: str = "1.0.0"
    source_note: str = (
        "Resumen metodológico público y fórmulas estándar; "
        "no implica lectura completa de libro ni PDF local."
    )
    created_at: str = field(default_factory=_utc_now_iso)

    def citation(self) -> "KnowledgeCitation":
        return KnowledgeCitation(
            source_id=self.source_id,
            entry_id=self.entry_id,
            author=self.author,
            title=self.title,
            access_scope=self.access_scope,
            evidence_tier=self.evidence_tier,
            version=self.version,
            formatted=f"[{self.source_id} | {self.entry_id} | {self.access_scope} | v{self.version}]",
        )


@dataclass(frozen=True)
class KnowledgeCitation:
    source_id: str
    entry_id: str
    author: str
    title: str
    access_scope: str
    evidence_tier: str
    version: str
    formatted: str


@dataclass(frozen=True)
class OperationalExperienceRecord:
    """Registro operativo aislado (nunca mezclado en el índice de conocimiento teórico)."""

    record_id: str
    symbol: str
    engine: str
    regime: str
    trading_mode: str
    pnl_r: float
    won: bool
    note: str
    timestamp: str = field(default_factory=_utc_now_iso)


@dataclass(frozen=True)
class KnowledgeSearchResult:
    entry: KnowledgeEntry
    score: float
    matched_tags: tuple[str, ...]
    matched_concepts: tuple[str, ...]
    citation: KnowledgeCitation
    access_disclaimer: str
    has_order_authority: bool = False


@dataclass(frozen=True)
class HypothesisProposal:
    """Hipótesis cuantificable y falsable generada offline (sin autoridad de órdenes)."""

    hypothesis_id: str
    market: str
    regime: str
    engine: str
    condition: str
    target_metric_oos: str
    refutation_criteria: str
    citations: tuple[KnowledgeCitation, ...]
    requires_oos_validation: bool = True
    has_order_authority: bool = False
    execution_allowed: bool = False
    created_at: str = field(default_factory=_utc_now_iso)


def _default_literature_catalog() -> list[KnowledgeEntry]:
    """Catálogo inicial curado con fuentes verificables y alcance explícito."""
    return [
        KnowledgeEntry(
            entry_id="LDP18_META_TRIPLE_BARRIER",
            source_id="LDP18",
            author="Marcos López de Prado",
            title="Advances in Financial Machine Learning",
            year=2018,
            identifier="ISBN 978-1-119-48208-6",
            access_scope="public_methodology_summary",
            evidence_tier="peer_reviewed_methodology",
            concepts=(
                "triple_barrier",
                "meta_labeling",
                "purged_cv",
                "embargo",
                "deflated_sharpe_ratio",
                "fracdiff",
            ),
            tags=("ml", "validation", "overfitting", "labeling", "sizing", "dsr"),
            markets=("ALL", "USTECm", "XAUUSDm", "EURUSDm", "EURJPYm", "US500m", "US30m"),
            regimes=("TREND", "COMPRESSION", "CHOP", "ALL"),
            engines=("trend_following", "momentum_breakout", "trend_reversal", "meta_filter"),
            summary=(
                "Separa la dirección de la señal primaria del modelo secundario de meta-labeling "
                "(decidir si tomar la operación y su tamaño). Exige Purged & Embargoed K-Fold CV "
                "para evitar fuga temporal, Triple Barrier Method para salidas simétricas/asimétricas "
                "y Deflated Sharpe Ratio (DSR) para penalizar múltiples pruebas."
            ),
            falsifiable_rule=(
                "Meta-labeling + Purged CV con embargo >= 90 barras debe mejorar Profit Factor OOS "
                "en >= +0.15 y mantener DSR > 0.50 frente a tomar todas las señales."
            ),
        ),
        KnowledgeEntry(
            entry_id="CHA13_REGIME_TESTS",
            source_id="CHA13",
            author="Ernest P. Chan",
            title="Algorithmic Trading: Winning Strategies and Their Rationale",
            year=2013,
            identifier="ISBN 978-1-118-46014-6",
            access_scope="public_methodology_summary",
            evidence_tier="peer_reviewed_methodology",
            concepts=(
                "hurst_exponent",
                "variance_ratio",
                "adf_stationarity",
                "mean_reversion",
                "momentum_regime",
                "lookahead_bias_prevention",
            ),
            tags=("regime", "mean_reversion", "momentum", "stationarity", "backtesting"),
            markets=("ALL", "EURUSDm", "USTECm", "US30m", "XAUUSDm"),
            regimes=("CHOP", "RANGE", "TREND"),
            engines=("trend_reversal", "trend_following"),
            summary=(
                "Distingue regímenes de tendencia vs reversión a la media mediante pruebas "
                "estadísticas (Hurst exponent, Variance Ratio, Augmented Dickey-Fuller) y exige "
                "backtesting estricto libre de look-ahead y sesgo de supervivencia."
            ),
            falsifiable_rule=(
                "Las estrategias de reversión solo operan cuando el régimen no es tendencial "
                "(ADX_H1 < 25 o estacionariedad local); en régimen tendencial deben vetarse."
            ),
        ),
        KnowledgeEntry(
            entry_id="KAU13_EFFICIENCY_STOPS",
            source_id="KAU13",
            author="Perry J. Kaufman",
            title="Trading Systems and Methods",
            year=2013,
            identifier="ISBN 978-1-118-04356-1",
            access_scope="public_methodology_summary",
            evidence_tier="peer_reviewed_methodology",
            concepts=(
                "kaufman_efficiency_ratio",
                "kama",
                "noise_filter",
                "atr_stops",
                "chandelier_exit",
                "compression_expansion",
            ),
            tags=("efficiency_ratio", "noise", "volatility", "stops", "atr", "breakout"),
            markets=("ALL", "USTECm", "XAUUSDm", "EURJPYm"),
            regimes=("TREND", "COMPRESSION"),
            engines=("trend_following", "momentum_breakout"),
            summary=(
                "Define el Efficiency Ratio (ER) para medir relación señal/ruido de la tendencia, "
                "medias adaptativas (KAMA) y diseño objetivo de stops basados en ATR / Chandelier "
                "para evitar salidas prematuras por ruido intradía."
            ),
            falsifiable_rule=(
                "Filtrar continuaciones con Kaufman ER(10)_H1 >= 0.30 y reemplazar BE ultra-ajustado "
                "por Chandelier/ATR amplia la razón AvgW/|AvgL| OOS."
            ),
        ),
        KnowledgeEntry(
            entry_id="CLE13_TREND_RUNNERS",
            source_id="CLE13",
            author="Andreas F. Clenow",
            title="Following the Trend: Diversified Managed Futures Trading",
            year=2013,
            identifier="ISBN 978-1-118-41085-1",
            access_scope="public_methodology_summary",
            evidence_tier="peer_reviewed_methodology",
            concepts=(
                "trend_following",
                "atr_parity_sizing",
                "right_tail_payoff",
                "low_winrate_high_payoff",
                "no_premature_breakeven",
            ),
            tags=("trend_following", "runners", "payoff", "sizing", "atr_parity"),
            markets=("ALL", "USTECm", "EURJPYm", "XAUUSDm"),
            regimes=("TREND",),
            engines=("trend_following",),
            summary=(
                "Propone reglas parsimoniosas de seguimiento de tendencia con dimensionamiento "
                "inverso a la volatilidad (ATR parity), aceptando Win Rates de 35-45% compensados "
                "por colas derechas largas (AvgW >> |AvgL|)."
            ),
            falsifiable_rule=(
                "Evitar breakeven prematuro antes de +1.2R y permitir runners eleva el porcentaje "
                "de ganadores >= 2.5R manteniendo Expectancy OOS >= +0.15R."
            ),
        ),
        KnowledgeEntry(
            entry_id="CAR15_VOL_TARGET_IDM",
            source_id="CAR15",
            author="Robert Carver",
            title="Systematic Trading",
            year=2015,
            identifier="ISBN 978-0-857-19445-9",
            access_scope="public_methodology_summary",
            evidence_tier="peer_reviewed_methodology",
            concepts=(
                "volatility_targeting",
                "forecast_scaling",
                "idm_diversification",
                "correlation_cluster_cap",
                "handcrafting_anti_overfit",
            ),
            tags=("risk", "portfolio", "correlation", "volatility_targeting", "sizing", "idm"),
            markets=("ALL", "USTECm", "US500m", "US30m", "XAUUSDm", "EURUSDm", "EURJPYm"),
            regimes=("ALL", "TREND", "COMPRESSION", "CHOP"),
            engines=("portfolio_risk", "adaptive_capital", "trend_following"),
            summary=(
                "Estandariza Volatility Targeting, Forecast Scaling, Instrument Diversification "
                "Multiplier (IDM) y control estricto de clústeres correlacionados con aversión al "
                "sobreajuste (handcrafting de pesos)."
            ),
            falsifiable_rule=(
                "Agrupar USTECm+US500m+US30m bajo un tope de clúster correlacionado y normalizar "
                "riesgo por volatilidad reduce MaxDD OOS >= 20% sin degradar Sharpe."
            ),
        ),
        KnowledgeEntry(
            entry_id="MUR99_MTF_STRUCTURE",
            source_id="MUR99",
            author="John J. Murphy",
            title="Technical Analysis of the Financial Markets",
            year=1999,
            identifier="ISBN 978-0-735-20066-1",
            access_scope="public_methodology_summary",
            evidence_tier="peer_reviewed_methodology",
            concepts=(
                "multi_timeframe_hierarchy",
                "htf_bias",
                "breakout_volume_confirmation",
                "momentum_divergence",
                "support_resistance_liquidity",
            ),
            tags=("mtf", "htf_bias", "breakout", "structure", "support_resistance"),
            markets=("ALL", "USTECm", "EURUSDm", "EURJPYm", "XAUUSDm"),
            regimes=("TREND", "COMPRESSION", "RANGE"),
            engines=("trend_following", "momentum_breakout", "trend_reversal"),
            summary=(
                "Establece la jerarquía multitemporal (el timeframe mayor HTF domina al menor LTF), "
                "la confirmación de rupturas mediante expansión y la validez de soportes, resistencias "
                "y divergencias de momentum."
            ),
            falsifiable_rule=(
                "Exigir alineación HTF (H1/H4) antes de disparar entradas M5/M15 elimina pérdidas "
                "sistemáticas contratendencia observadas en índices y oro."
            ),
        ),
    ]


ALLOWED_CLOSE_REASONS = frozenset(
    {
        "mt5_stop_loss",
        "mt5_take_profit",
        "trailing_stop",
        "breakeven_stop",
        "structure_exit",
        "profit_lock",
        "manual_close",
    }
)
