from __future__ import annotations

from datetime import datetime, timezone, timedelta
import pytest

from backend.services.macro_calendar import MacroCalendarService, MacroEvent


def test_macro_calendar_fomc_detection() -> None:
    ev = MacroEvent(
        title="FOMC Statement",
        country="USD",
        date_utc=datetime(2026, 9, 16, 18, 0, tzinfo=timezone.utc),
        impact="High",
    )
    assert ev.is_fomc is True


def test_macro_calendar_blocking_window() -> None:
    service = MacroCalendarService(enabled=True, pre_news_minutes=15, post_news_minutes=15)
    fomc_time = datetime(2026, 9, 16, 18, 0, tzinfo=timezone.utc)
    service._cached_events = [
        MacroEvent(
            title="Federal Funds Rate",
            country="USD",
            date_utc=fomc_time,
            impact="High",
        )
    ]
    service._last_fetch_time = datetime.now(timezone.utc)

    # 30 minutos antes: no bloqueado
    t_safe_before = fomc_time - timedelta(minutes=30)
    blocked, reason = service.is_news_blocked("XAUUSDm", current_time=t_safe_before)
    assert blocked is False
    assert reason == ""

    # 10 minutos antes: bloqueado
    t_danger_before = fomc_time - timedelta(minutes=10)
    blocked, reason = service.is_news_blocked("XAUUSDm", current_time=t_danger_before)
    assert blocked is True
    assert "Federal Funds Rate" in reason
    assert "XAUUSDm" in service.CURRENCY_TO_SYMBOLS["USD"]

    # Durante la noticia: bloqueado
    blocked, reason = service.is_news_blocked("BTCUSDTm", current_time=fomc_time)
    assert blocked is True
    assert "Federal Funds Rate" in reason

    # 10 minutos después: bloqueado
    t_danger_after = fomc_time + timedelta(minutes=10)
    blocked, reason = service.is_news_blocked("XAUUSDm", current_time=t_danger_after)
    assert blocked is True

    # 30 minutos después: libre
    t_safe_after = fomc_time + timedelta(minutes=30)
    blocked, reason = service.is_news_blocked("XAUUSDm", current_time=t_safe_after)
    assert blocked is False


def test_macro_calendar_speech_extended_window() -> None:
    service = MacroCalendarService(enabled=True, pre_news_minutes=15, post_news_minutes=15)
    speech_time = datetime(2026, 9, 16, 18, 30, tzinfo=timezone.utc)
    service._cached_events = [
        MacroEvent(
            title="FOMC Press Conference",
            country="USD",
            date_utc=speech_time,
            impact="High",
        )
    ]
    service._last_fetch_time = datetime.now(timezone.utc)

    # 35 minutos después del inicio de la conferencia: aún bloqueado por ser discurso largo (45 min)
    t_during_speech = speech_time + timedelta(minutes=35)
    blocked, reason = service.is_news_blocked("XAUUSDm", current_time=t_during_speech)
    assert blocked is True
    assert "FOMC Press Conference" in reason

    # 55 minutos después: ya libre
    t_after_speech = speech_time + timedelta(minutes=55)
    blocked, reason = service.is_news_blocked("XAUUSDm", current_time=t_after_speech)
    assert blocked is False


def test_macro_calendar_currency_isolation() -> None:
    service = MacroCalendarService(enabled=True)
    cad_time = datetime(2026, 9, 14, 12, 30, tzinfo=timezone.utc)
    service._cached_events = [
        MacroEvent(
            title="CPI m/m",
            country="CAD",
            date_utc=cad_time,
            impact="High",
        )
    ]
    service._last_fetch_time = datetime.now(timezone.utc)

    # CAD CPI no debería bloquear XAUUSDm ni BTCUSDTm
    blocked, _ = service.is_news_blocked("XAUUSDm", current_time=cad_time)
    assert blocked is False
    blocked, _ = service.is_news_blocked("BTCUSDTm", current_time=cad_time)
    assert blocked is False
