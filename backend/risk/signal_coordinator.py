from __future__ import annotations

from dataclasses import dataclass, field
import threading
import time


@dataclass
class _RankingRound:
    created_at: float = field(default_factory=time.monotonic)
    candidates: dict[str, tuple[float, bool]] = field(default_factory=dict)
    finalized: bool = False
    winner: str | None = None
    winners: list[str] = field(default_factory=list)


class PortfolioSignalCoordinator:
    """Ranks portfolio-approved signals without letting late candidates starve."""

    def __init__(
        self,
        execution_symbols: list[str],
        ranking_window_seconds: float = 3.0,
        max_winners: int = 1,
    ) -> None:
        self.execution_symbols = frozenset(execution_symbols)
        self.ranking_window_seconds = max(0.05, float(ranking_window_seconds))
        self.max_winners = max(1, int(max_winners))
        self._condition = threading.Condition(threading.RLock())
        self._rounds: dict[tuple[str, str], _RankingRound] = {}

    def submit(
        self,
        account_name: str,
        candle_key: str,
        symbol: str,
        score: float,
        eligible: bool,
    ) -> tuple[bool, str | None]:
        """Returns whether this symbol won the ranking round and the winner name."""
        if symbol not in self.execution_symbols or len(self.execution_symbols) <= 1:
            return bool(eligible), symbol if eligible else None

        key = (account_name, candle_key)
        deadline = time.monotonic() + self.ranking_window_seconds
        with self._condition:
            self._prune_locked()
            round_state = self._rounds.setdefault(key, _RankingRound())
            round_state.candidates[symbol] = (float(score), bool(eligible))

            if round_state.finalized:
                # A signal can finish analysis after the short collection window.
                # Admit it while winner capacity remains instead of treating the
                # earlier partial round as a permanent rejection.
                if eligible and symbol not in round_state.winners and len(round_state.winners) < self.max_winners:
                    round_state.winners.append(symbol)
                    round_state.winners.sort(
                        key=lambda candidate: (
                            -round_state.candidates[candidate][0], candidate
                        )
                    )
                    round_state.winner = round_state.winners[0]
            elif len(round_state.candidates) >= len(self.execution_symbols):
                self._finalize_locked(round_state)
                self._condition.notify_all()

            while not round_state.finalized:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._finalize_locked(round_state)
                    self._condition.notify_all()
                    break
                self._condition.wait(timeout=remaining)

            is_winner = symbol in round_state.winners and bool(eligible)
            return is_winner, round_state.winner

    def _finalize_locked(self, round_state: _RankingRound) -> None:
        if round_state.finalized:
            return
        eligible = [
            (score, symbol)
            for symbol, (score, is_eligible) in round_state.candidates.items()
            if is_eligible
        ]
        if eligible:
            # Highest score wins; alphabetical symbol order makes ties deterministic.
            sorted_candidates = [
                sym for _, sym in sorted(eligible, key=lambda item: (-item[0], item[1]))
            ]
            round_state.winners = sorted_candidates[:self.max_winners]
            round_state.winner = sorted_candidates[0]
        round_state.finalized = True

    def _prune_locked(self) -> None:
        cutoff = time.monotonic() - 600.0
        stale = [key for key, value in self._rounds.items() if value.created_at < cutoff]
        for key in stale:
            self._rounds.pop(key, None)
