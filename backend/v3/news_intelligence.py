"""Real-Time News & Event Intelligence Engine for all 7 BOTXRP markets (never trades on sentiment alone)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
from typing import Any, Sequence

OFFICIAL_SECURITY_AND_MACRO_SOURCES: frozenset[str] = frozenset(
    {"NSA", "CISA", "ONCD", "FEDERAL_RESERVE", "BEA", "ECB", "BOJ", "SEC", "BITCOIN_CORE"}
)
INSTITUTIONAL_SOURCES: frozenset[str] = frozenset(
    {"REUTERS", "BLOOMBERG", "COINDESK", "FORBES", "WSJ", "CNBC", "THE_BLOCK"}
)

CRITICAL_KEYWORDS: dict[str, tuple[str, ...]] = {
    "quantum_security": ("quantum", "post-quantum", "pqc", "cryptography", "elliptic curve", "ecdsa", "codebreaking"),
    "macro_rate": ("fomc", "federal reserve", "interest rate", "cpi", "nfp", "boj", "ecb"),
    "crypto_shock": ("etf", "liquidation", "exchange halt", "hack", "exploit", "insolvency"),
}


@dataclass(frozen=True)
class RawNewsEvent:
    title: str
    source: str
    url: str
    published_at_utc: str
    summary: str = ""
    sentiment_hint: float | None = None
    received_at_utc: str = ""
    headline: str = ""
    source_url: str = ""
    verification_status: str = "unverified"
    affected_symbols: tuple[str, ...] = ()


@dataclass(frozen=True)
class ClassifiedNewsEvent:
    event_id: str
    title: str
    source: str
    source_tier: str  # "TIER_1_OFFICIAL" | "TIER_2_INSTITUTIONAL" | "UNVERIFIED_RUMOR"
    impact_level: str  # "CRITICAL" | "HIGH" | "MEDIUM" | "LOW"
    affected_symbols: tuple[str, ...]
    sentiment_score: float
    published_at_utc: str
    is_duplicate: bool
    requires_technical_confirmation: bool = True
    can_trigger_order_directly: bool = False
    telegram_alert_text: str = ""
    received_at_utc: str = ""
    summary: str = ""
    headline: str = ""
    source_url: str = ""
    verification_status: str = "unverified"


class RealTimeNewsEngine:
    """Classifies, deduplicates, budgets Groq tokens, and routes alerts across 7 markets."""

    def __init__(self, *, max_groq_tokens_per_hour: int = 12_000) -> None:
        self.max_groq_tokens_per_hour = max_groq_tokens_per_hour
        self.groq_tokens_used: int = 0
        self._hour_bucket: str = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
        self._seen_hashes: set[str] = set()

    def _reset_hour_if_needed(self, now_utc: datetime | None = None) -> None:
        bucket = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H")
        if bucket != self._hour_bucket:
            self._hour_bucket = bucket
            self.groq_tokens_used = 0

    @staticmethod
    def _event_hash(ev: RawNewsEvent) -> str:
        norm = f"{ev.title.strip().lower()}|{ev.published_at_utc[:13]}"
        return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]

    @staticmethod
    def _source_tier(source: str) -> str:
        s = source.strip().upper().replace(" ", "_")
        if s in OFFICIAL_SECURITY_AND_MACRO_SOURCES:
            return "TIER_1_OFFICIAL"
        if s in INSTITUTIONAL_SOURCES:
            return "TIER_2_INSTITUTIONAL"
        return "UNVERIFIED_RUMOR"

    @staticmethod
    def _affected_symbols(text: str) -> tuple[str, ...]:
        low = text.lower()
        syms: list[str] = []
        if any(k in low for k in ("bitcoin", "btc", "crypto", "quantum", "post-quantum", "ecdsa", "liquidation")):
            syms.append("BTCUSDTm")
        if any(k in low for k in ("nasdaq", "tech", "ai ", "anthropic", "openai", "google", "microsoft", "quantum", "fomc")):
            syms.extend(["USTECm", "US500m", "US30m"])
        if any(k in low for k in ("gold", "xau", "safe haven", "fomc", "cpi", "inflation")):
            syms.append("XAUUSDm")
        if any(k in low for k in ("ecb", "euro", "usd", "fed", "fomc", "nfp")):
            syms.append("EURUSDm")
        if any(k in low for k in ("boj", "yen", "jpy", "ecb", "euro")):
            syms.append("EURJPYm")
        if not syms:
            syms = ["USTECm", "US500m", "XAUUSDm", "EURUSDm"]
        return tuple(dict.fromkeys(syms))

    def process_event(
        self,
        ev: RawNewsEvent,
        *,
        technical_confirmed: bool = False,
        estimated_groq_tokens: int = 250,
    ) -> ClassifiedNewsEvent:
        eh = self._event_hash(ev)
        is_dup = eh in self._seen_hashes
        self._seen_hashes.add(eh)

        tier = self._source_tier(ev.source)
        text = f"{ev.title} {ev.summary}".lower()
        inferred_affected = self._affected_symbols(text)
        affected = (
            tuple(dict.fromkeys((*ev.affected_symbols, *inferred_affected)))
            if ev.affected_symbols
            else inferred_affected
        )

        impact = "LOW"
        if any(kw in text for kws in CRITICAL_KEYWORDS.values() for kw in kws):
            impact = "CRITICAL" if tier == "TIER_1_OFFICIAL" else ("HIGH" if tier == "TIER_2_INSTITUTIONAL" else "MEDIUM")
        elif tier == "TIER_1_OFFICIAL":
            impact = "HIGH"

        if ev.sentiment_hint is not None:
            sent = max(-1.0, min(1.0, float(ev.sentiment_hint)))
        elif any(w in text for w in ("crash", "drop", "warning", "threat", "hack", "liquidation", "sell-off", "urgent")):
            sent = -0.8
        elif any(w in text for w in ("approval", "rally", "adoption", "breakthrough", "surge")):
            sent = 0.6
        else:
            sent = 0.0

        # Budget Groq tokens: reset hourly, only spend LLM tokens on non-duplicate HIGH/CRITICAL events
        self._reset_hour_if_needed()
        if not is_dup and impact in {"CRITICAL", "HIGH"} and (self.groq_tokens_used + estimated_groq_tokens <= self.max_groq_tokens_per_hour):
            self.groq_tokens_used += estimated_groq_tokens

        alert = ""
        if not is_dup and impact in {"CRITICAL", "HIGH"}:
            alert = (
                f"[{impact}][{tier}] {ev.title} | Src={ev.source} | "
                f"Syms={','.join(affected)} | Sent={sent:+.2f} | TechConf={technical_confirmed} | TS={ev.published_at_utc}"
            )

        return ClassifiedNewsEvent(
            event_id=eh,
            title=ev.title,
            source=ev.source,
            source_tier=tier,
            impact_level=impact,
            affected_symbols=affected,
            sentiment_score=round(sent, 3),
            published_at_utc=ev.published_at_utc,
            is_duplicate=is_dup,
            requires_technical_confirmation=True,
            can_trigger_order_directly=False,  # Strict invariant: never trade on sentiment alone
            telegram_alert_text=alert,
            received_at_utc=ev.received_at_utc,
            summary=ev.summary,
            headline=ev.headline or ev.title,
            source_url=ev.source_url or ev.url,
            verification_status=ev.verification_status,
        )

    def ingest_news_items(self, items: Sequence[Any], *, technical_confirmed: bool = False) -> list[ClassifiedNewsEvent]:
        """Adapter connecting NewsService/RSS items directly into RealTimeNewsEngine."""
        out: list[ClassifiedNewsEvent] = []
        for it in items:
            if isinstance(it, dict):
                title = str(it.get("title") or it.get("headline") or "")
                headline = str(it.get("headline") or it.get("title") or "")
                source = str(it.get("source") or "RSS")
                url = str(it.get("url") or it.get("source_url") or "")
                source_url = str(it.get("source_url") or it.get("url") or "")
                published_at_utc = str(it.get("published_at_utc") or it.get("published_at") or "")
                received_at_utc = str(it.get("received_at_utc") or "")
                summary = str(it.get("summary") or "")
                verification_status = str(it.get("verification_status") or "unverified")
                raw_affected = it.get("affected_symbols") or ()
                affected_symbols = (
                    tuple(str(s) for s in raw_affected)
                    if isinstance(raw_affected, (list, tuple))
                    else ()
                )
                sentiment_hint = it.get("sentiment_score")
            else:
                title = str(getattr(it, "title", "") or getattr(it, "headline", "") or "")
                headline = str(getattr(it, "headline", "") or getattr(it, "title", "") or "")
                source = str(getattr(it, "source", "") or "RSS")
                url = str(getattr(it, "url", "") or getattr(it, "source_url", "") or "")
                source_url = str(getattr(it, "source_url", "") or getattr(it, "url", "") or "")
                published_at_utc = str(getattr(it, "published_at_utc", "") or getattr(it, "published_at", "") or "")
                received_at_utc = str(getattr(it, "received_at_utc", "") or "")
                summary = str(getattr(it, "summary", "") or "")
                verification_status = str(getattr(it, "verification_status", "") or "unverified")
                raw_affected = getattr(it, "affected_symbols", ()) or ()
                affected_symbols = (
                    tuple(str(s) for s in raw_affected)
                    if isinstance(raw_affected, (list, tuple))
                    else ()
                )
                sentiment_hint = getattr(it, "sentiment_score", None)
            raw = RawNewsEvent(
                title=title,
                source=source,
                url=url,
                published_at_utc=published_at_utc,
                summary=summary,
                sentiment_hint=sentiment_hint,
                received_at_utc=received_at_utc,
                headline=headline,
                source_url=source_url,
                verification_status=verification_status,
                affected_symbols=affected_symbols,
            )
            if raw.title or raw.headline:
                out.append(self.process_event(raw, technical_confirmed=technical_confirmed))
        return out
