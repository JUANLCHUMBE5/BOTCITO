from __future__ import annotations

import threading


class BotController:
    VALID_STRATEGY_MODES = {"scalper_smc", "adaptive_grid", "hybrid_auto", "conservative", "zone_bos_retest"}

    def __init__(self, initially_paused: bool = False, trading_mode: str = "paper") -> None:
        self._lock = threading.Lock()
        self._capital_fraction_limit = 0.50 if trading_mode == "demo" else 0.01
        self._paused = bool(initially_paused)
        self._force_close_generation = 0
        self._profile = "agresivo"
        self._strategy_mode = "scalper_smc"
        self._capital_fraction = 0.01
        self._history_weight = 1.0

    def pause(self) -> None:
        with self._lock:
            self._paused = True

    def resume(self) -> None:
        with self._lock:
            self._paused = False

    def is_paused(self) -> bool:
        with self._lock:
            return self._paused

    def request_force_close(self) -> None:
        with self._lock:
            self._force_close_generation += 1

    def get_force_close_generation(self) -> int:
        with self._lock:
            return self._force_close_generation

    def set_profile(self, profile: str) -> str:
        normalized = profile.strip().lower()
        if normalized not in {"conservador", "agresivo"}:
            raise ValueError("Perfil inválido. Usa conservador o agresivo.")
        with self._lock:
            self._profile = normalized
        return normalized

    def get_profile(self) -> str:
        with self._lock:
            return self._profile

    def set_strategy_mode(self, mode: str) -> str:
        normalized = mode.strip().lower()
        if normalized not in self.VALID_STRATEGY_MODES:
            raise ValueError(
                f"Modo de estrategia inválido '{mode}'. Usa: {', '.join(sorted(self.VALID_STRATEGY_MODES))}"
            )
        with self._lock:
            self._strategy_mode = normalized
        return normalized

    def get_strategy_mode(self) -> str:
        with self._lock:
            return self._strategy_mode

    def set_capital_fraction(self, value: float) -> float:
        # DEMO accepts the explicit test budget; PAPER/REAL retain the 1% cap.
        sanitized = max(0.001, min(self._capital_fraction_limit, value))
        with self._lock:
            self._capital_fraction = sanitized
        return sanitized

    def get_capital_fraction(self) -> float:
        with self._lock:
            return self._capital_fraction

    def set_history_weight(self, value: float) -> float:
        sanitized = max(0.0, min(1.5, value))
        with self._lock:
            self._history_weight = sanitized
        return sanitized

    def get_history_weight(self) -> float:
        with self._lock:
            return self._history_weight
