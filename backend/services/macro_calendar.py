from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import logging
import threading
import urllib.request
from typing import Any


@dataclass
class MacroEvent:
    title: str
    country: str
    date_utc: datetime
    impact: str
    forecast: str = ""
    previous: str = ""

    @property
    def is_fomc(self) -> bool:
        title_lower = self.title.lower()
        return any(
            k in title_lower
            for k in ("fomc", "federal funds rate", "powell", "warsh", "fed chair", "federal reserve chair")
        )


class MacroCalendarService:
    """Servicio de calendario macroeconómico institucional.
    
    Descarga semanalmente los eventos de Forex Factory / FairEconomy
    y protege al bot vetando entradas durante noticias de alto impacto
    (especialmente FOMC, tasas de interés, CPI y discursos de la FED).
    """

    DEFAULT_CALENDAR_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"

    # Mapeo de monedas a los símbolos que operamos
    CURRENCY_TO_SYMBOLS: dict[str, list[str]] = {
        "USD": ["XAUUSDm", "BTCUSDTm", "ETHUSDm", "USOILm", "USTECm", "US30m", "US500m", "EURUSDm", "USDJPYm"],
        "EUR": ["EURUSDm", "EURJPYm"],
        "GBP": ["GBPUSDm"],
        "JPY": ["USDJPYm", "EURJPYm"],
    }

    def __init__(
        self,
        enabled: bool = True,
        pre_news_minutes: int = 15,
        post_news_minutes: int = 15,
        calendar_url: str = DEFAULT_CALENDAR_URL,
    ) -> None:
        self.enabled = enabled
        self.pre_news_minutes = pre_news_minutes
        self.post_news_minutes = post_news_minutes
        self.calendar_url = calendar_url
        self.logger = logging.getLogger("macro_calendar")
        self._lock = threading.Lock()
        self._fetch_lock = threading.Lock()
        self._cached_events: list[MacroEvent] = []
        self._last_fetch_time: datetime | None = None
        self._retry_after: datetime | None = None
        self._cache_ttl = timedelta(minutes=30)

    def get_events(self, force_refresh: bool = False) -> list[MacroEvent]:
        """Obtiene la lista de eventos de alto impacto con caché de 30 minutos y backoff anti-429."""
        if not self.enabled:
            return []

        now = datetime.now(timezone.utc)
        with self._lock:
            if (
                not force_refresh
                and self._cached_events
                and self._last_fetch_time
                and (now - self._last_fetch_time) < self._cache_ttl
            ):
                return list(self._cached_events)
            if not force_refresh and self._retry_after and now < self._retry_after:
                return list(self._cached_events)

        with self._fetch_lock:
            now = datetime.now(timezone.utc)
            with self._lock:
                if (
                    not force_refresh
                    and self._cached_events
                    and self._last_fetch_time
                    and (now - self._last_fetch_time) < self._cache_ttl
                ):
                    return list(self._cached_events)
                if not force_refresh and self._retry_after and now < self._retry_after:
                    return list(self._cached_events)

            events = self._fetch_remote_events()
            with self._lock:
                if events:
                    self._cached_events = events
                    self._last_fetch_time = now
                    self._retry_after = None
                else:
                    self._retry_after = now + timedelta(minutes=10)
                return list(self._cached_events)

    def _fetch_remote_events(self) -> list[MacroEvent]:
        try:
            req = urllib.request.Request(
                self.calendar_url,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NexusBot/2.0"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw_data = json.loads(resp.read().decode("utf-8"))

            parsed_events: list[MacroEvent] = []
            for item in raw_data:
                impact = str(item.get("impact", "")).capitalize()
                # Solo nos interesan eventos de alto impacto (High)
                if impact != "High":
                    continue

                date_str = item.get("date", "")
                if not date_str:
                    continue

                try:
                    parsed_dt = datetime.fromisoformat(date_str)
                    event_dt = (
                        parsed_dt.replace(tzinfo=timezone.utc)
                        if parsed_dt.tzinfo is None
                        else parsed_dt.astimezone(timezone.utc)
                    )
                except Exception:
                    continue

                parsed_events.append(
                    MacroEvent(
                        title=str(item.get("title", "")).strip(),
                        country=str(item.get("country", "")).strip().upper(),
                        date_utc=event_dt,
                        impact=impact,
                        forecast=str(item.get("forecast", "")),
                        previous=str(item.get("previous", "")),
                    )
                )

            self.logger.info(
                "📅 Calendario Macroeconómico actualizado: %d eventos de alto impacto para esta semana.",
                len(parsed_events),
            )
            return parsed_events
        except Exception as exc:
            self.logger.warning("No se pudo descargar calendario económico: %s", exc)
            return []

    def is_news_blocked(
        self,
        symbol: str,
        current_time: datetime | None = None,
    ) -> tuple[bool, str]:
        """Comprueba si el símbolo está bajo bloqueo por noticia de alto impacto inminente o activa."""
        if not self.enabled:
            return False, ""

        now = current_time or datetime.now(timezone.utc)
        events = self.get_events()
        if not events:
            return False, ""

        sym_upper = symbol.upper()

        for ev in events:
            # Comprobar si la moneda del evento afecta al símbolo
            affected_symbols = self.CURRENCY_TO_SYMBOLS.get(ev.country, [])
            affects = any(s.upper() == sym_upper for s in affected_symbols) or (ev.country in sym_upper)
            if not affects:
                continue

            # Para conferencias de prensa o discursos (ej. Powell / FOMC Press Conference),
            # el impacto dura más tiempo (45 minutos post-inicio)
            is_speech = any(k in ev.title.lower() for k in ("press conference", "speaks", "speech"))
            post_window = 45 if is_speech else self.post_news_minutes
            pre_window = self.pre_news_minutes

            start_block = ev.date_utc - timedelta(minutes=pre_window)
            end_block = ev.date_utc + timedelta(minutes=post_window)

            if start_block <= now <= end_block:
                diff_to_event = (ev.date_utc - now).total_seconds() / 60.0
                if diff_to_event > 0:
                    timing_desc = f"inicia en {diff_to_event:.0f} min"
                else:
                    timing_desc = f"en curso (hace {-diff_to_event:.0f} min)"

                block_msg = (
                    f"🛡️ Escudo Macro: [{ev.country}] {ev.title} ({timing_desc}). "
                    f"Entradas pausadas para proteger capital de alta volatilidad y spread."
                )
                return True, block_msg

        return False, ""

    def get_upcoming_high_impact(
        self,
        hours_ahead: float = 24.0,
        current_time: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Devuelve los próximos eventos de alto impacto para reporte y telemetría."""
        now = current_time or datetime.now(timezone.utc)
        cutoff = now + timedelta(hours=hours_ahead)
        events = self.get_events()

        upcoming: list[dict[str, Any]] = []
        for ev in events:
            if now <= ev.date_utc <= cutoff:
                diff_hours = (ev.date_utc - now).total_seconds() / 3600.0
                upcoming.append({
                    "title": ev.title,
                    "country": ev.country,
                    "time_utc": ev.date_utc.strftime("%Y-%m-%d %H:%M UTC"),
                    "hours_left": round(diff_hours, 1),
                    "is_fomc": ev.is_fomc,
                })
        return upcoming
