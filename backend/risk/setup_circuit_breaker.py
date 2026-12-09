from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
import logging
import threading
from typing import Any


@dataclass
class SetupOutcome:
    won: bool
    pnl_usd: float
    timestamp: datetime


@dataclass
class SetupTracker:
    symbol: str
    setup: str
    direction: str
    outcomes: list[SetupOutcome] = field(default_factory=list)
    consecutive_losses: int = 0
    cooldown_until: datetime | None = None
    last_blocked_reason: str = ""

    def add_outcome(self, won: bool, pnl_usd: float, now: datetime | None = None) -> None:
        now = now or datetime.now(timezone.utc)
        outcome = SetupOutcome(won=won, pnl_usd=pnl_usd, timestamp=now)
        self.outcomes.append(outcome)
        if len(self.outcomes) > 50:
            self.outcomes = self.outcomes[-50:]

        if won:
            self.consecutive_losses = 0
        else:
            self.consecutive_losses += 1

        # Evaluar activación de cooldown dinámico corto (5-8 minutos para refresco de micro-ciclo)
        if self.consecutive_losses >= 3:
            self.cooldown_until = now + timedelta(minutes=5)
            self.last_blocked_reason = (
                f"Circuit breaker activo: {self.consecutive_losses} pérdidas consecutivas "
                f"(cooldown corto de 5 min hasta {self.cooldown_until.strftime('%H:%M:%S')} UTC)"
            )
        elif len(self.outcomes) >= 4:
            recent = self.outcomes[-5:]
            recent_wins = sum(1 for o in recent if o.won)
            win_rate = recent_wins / len(recent)
            recent_pnl = sum(o.pnl_usd for o in recent)
            if win_rate <= 0.25 and recent_pnl < -1.0:
                self.cooldown_until = now + timedelta(minutes=8)
                self.last_blocked_reason = (
                    f"Circuit breaker activo: WinRate bajo ({win_rate:.0%}, PnL: {recent_pnl:.2f} USD) "
                    f"en últimos {len(recent)} trades (cooldown corto de 8 min hasta {self.cooldown_until.strftime('%H:%M:%S')} UTC)"
                )


class SetupCircuitBreaker:
    """Disyuntor y filtro de enfriamiento por combinación (símbolo, setup, dirección).
    
    Protege la cuenta congelando temporalmente patrones que entren en rachas
    adversas de pérdidas, evitando la erosión continua del capital.
    """

    def __init__(self) -> None:
        self._trackers: dict[tuple[str, str, str], SetupTracker] = {}
        self._lock = threading.RLock()
        self.logger = logging.getLogger(__name__)

    def _get_key(self, symbol: str, setup: str, direction: str) -> tuple[str, str, str]:
        return (str(symbol or "").strip(), str(setup or "").strip().lower(), str(direction or "").strip().upper())

    def record_outcome(
        self,
        symbol: str,
        setup: str,
        direction: str,
        won: bool,
        pnl_usd: float,
        timestamp: datetime | None = None,
        log_activation: bool = True,
    ) -> None:
        key = self._get_key(symbol, setup, direction)
        with self._lock:
            if key not in self._trackers:
                self._trackers[key] = SetupTracker(symbol=key[0], setup=key[1], direction=key[2])
            tracker = self._trackers[key]
            tracker.add_outcome(won=won, pnl_usd=pnl_usd, now=timestamp)
            now_utc = datetime.now(timezone.utc)
            if log_activation and tracker.cooldown_until and now_utc < tracker.cooldown_until:
                self.logger.warning(
                    "🛡️ SetupCircuitBreaker activado para %s | %s | %s: %s",
                    key[0], key[1], key[2], tracker.last_blocked_reason
                )

    def is_blocked(
        self,
        symbol: str,
        setup: str,
        direction: str,
        now: datetime | None = None,
    ) -> tuple[bool, str]:
        """Comprueba si el setup está temporalmente bloqueado por racha perdedora."""
        key = self._get_key(symbol, setup, direction)
        now = now or datetime.now(timezone.utc)
        with self._lock:
            tracker = self._trackers.get(key)
            if not tracker or not tracker.cooldown_until:
                return False, ""

            if now < tracker.cooldown_until:
                remaining = int((tracker.cooldown_until - now).total_seconds() / 60)
                return True, f"{tracker.last_blocked_reason} (restan {remaining} min)"
            else:
                # El tiempo de enfriamiento expiró; se levanta el bloqueo y se resetea la racha
                tracker.cooldown_until = None
                tracker.consecutive_losses = 0
                self.logger.info("🛡️ SetupCircuitBreaker: Cooldown finalizado para %s | %s | %s", key[0], key[1], key[2])
                return False, ""

    def get_summary(self) -> dict[str, Any]:
        with self._lock:
            now = datetime.now(timezone.utc)
            return {
                f"{k[0]}:{k[1]}:{k[2]}": {
                    "consecutive_losses": t.consecutive_losses,
                    "total_recorded": len(t.outcomes),
                    "is_blocked": bool(t.cooldown_until and now < t.cooldown_until),
                    "cooldown_until": t.cooldown_until.isoformat() if t.cooldown_until else None,
                    "reason": t.last_blocked_reason,
                }
                for k, t in self._trackers.items()
            }
