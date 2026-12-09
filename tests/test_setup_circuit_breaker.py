from datetime import datetime, timezone, timedelta
import pytest

from backend.risk.setup_circuit_breaker import SetupCircuitBreaker


def test_circuit_breaker_blocks_after_consecutive_losses():
    breaker = SetupCircuitBreaker()
    now = datetime(2026, 9, 10, 12, 0, 0, tzinfo=timezone.utc)

    # 1ª pérdida
    breaker.record_outcome("USDJPYm", "forex_htf_trend_pullback_short", "SHORT", False, -2.50, timestamp=now)
    blocked, _ = breaker.is_blocked("USDJPYm", "forex_htf_trend_pullback_short", "SHORT", now=now)
    assert blocked is False

    # 2ª pérdida
    breaker.record_outcome("USDJPYm", "forex_htf_trend_pullback_short", "SHORT", False, -2.50, timestamp=now)
    blocked, _ = breaker.is_blocked("USDJPYm", "forex_htf_trend_pullback_short", "SHORT", now=now)
    assert blocked is False

    # 3ª pérdida consecutiva -> DEBE ACTIVARSE EL BLOQUEO
    breaker.record_outcome("USDJPYm", "forex_htf_trend_pullback_short", "SHORT", False, -2.50, timestamp=now)
    blocked, reason = breaker.is_blocked("USDJPYm", "forex_htf_trend_pullback_short", "SHORT", now=now)
    assert blocked is True
    assert "3 pérdidas consecutivas" in reason

    # Otro símbolo o dirección no debe estar bloqueado
    other_blocked, _ = breaker.is_blocked("BTCUSDTm", "forex_htf_trend_pullback_short", "SHORT", now=now)
    assert other_blocked is False

    # Pasado el tiempo de cooldown (121 minutos), debe desbloquearse
    later = now + timedelta(minutes=121)
    blocked_later, _ = breaker.is_blocked("USDJPYm", "forex_htf_trend_pullback_short", "SHORT", now=later)
    assert blocked_later is False


def test_circuit_breaker_resets_on_win():
    breaker = SetupCircuitBreaker()
    now = datetime(2026, 9, 10, 12, 0, 0, tzinfo=timezone.utc)

    # 2 pérdidas
    breaker.record_outcome("XAUUSDm", "gold_ema_pullback_short", "SHORT", False, -2.0, timestamp=now)
    breaker.record_outcome("XAUUSDm", "gold_ema_pullback_short", "SHORT", False, -2.0, timestamp=now)

    # 1 victoria sólida (+5 USD) -> resetea la racha y mantiene PnL acumulado positivo
    breaker.record_outcome("XAUUSDm", "gold_ema_pullback_short", "SHORT", True, 5.0, timestamp=now)

    # 1 pérdida más (total consecutivas = 1, no 3; PnL acumulado = -1.0 USD)
    breaker.record_outcome("XAUUSDm", "gold_ema_pullback_short", "SHORT", False, -1.0, timestamp=now)
    blocked, _ = breaker.is_blocked("XAUUSDm", "gold_ema_pullback_short", "SHORT", now=now)
    assert blocked is False
