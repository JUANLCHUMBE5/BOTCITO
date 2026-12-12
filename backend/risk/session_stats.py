"""Rendimiento por sesión de mercado: win-rate móvil que auto-ajusta score y riesgo.

Registra cada cierre por nombre de sesión (TOKYO_SYDNEY_SESSION, US_CASH_MARKET,
etc.) y devuelve ajustes cuando hay suficiente muestra. Persiste en JSON para
sobrevivir reinicios del bot.
"""

from __future__ import annotations

import json
import logging
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_MAX_SAMPLES_PER_SESSION = 300
_NEUTRAL = {"score_bonus": 0.0, "risk_factor": 1.0, "samples": 0, "win_rate": 0.0}


class SessionPerformanceTracker:
    """Win-rate móvil por sesión con persistencia JSON."""

    def __init__(self, path: str | Path = "data/session_stats.json") -> None:
        self._path = Path(path)
        self._lock = threading.RLock()
        self._samples: dict[str, deque[dict[str, Any]]] = {}
        self._load()

    def _load(self) -> None:
        try:
            if not self._path.exists():
                return
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            for session, items in (raw.get("sessions") or {}).items():
                dq = deque(maxlen=_MAX_SAMPLES_PER_SESSION)
                for item in items[-_MAX_SAMPLES_PER_SESSION:]:
                    dq.append({"won": bool(item.get("won")), "pnl": float(item.get("pnl", 0.0))})
                if dq:
                    self._samples[str(session)] = dq
        except Exception as exc:  # archivo corrupto: arrancar limpio
            logger.warning("session_stats: no se pudo cargar %s (%s)", self._path, exc)

    def _persist(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "sessions": {
                    name: [{"won": s["won"], "pnl": s["pnl"]} for s in dq]
                    for name, dq in self._samples.items()
                }
            }
            self._path.write_text(json.dumps(payload), encoding="utf-8")
        except Exception as exc:
            logger.warning("session_stats: no se pudo persistir (%s)", exc)

    def record(self, session: str, won: bool, pnl: float) -> None:
        name = str(session or "UNKNOWN").strip() or "UNKNOWN"
        with self._lock:
            dq = self._samples.get(name)
            if dq is None:
                dq = deque(maxlen=_MAX_SAMPLES_PER_SESSION)
                self._samples[name] = dq
            dq.append({"won": bool(won), "pnl": float(pnl), "ts": datetime.now(timezone.utc).isoformat()})
            self._persist()

    def stats(self, session: str, min_samples: int = 8, window: int = 60) -> dict[str, Any]:
        """Win-rate de los últimos `window` cierres de la sesión."""
        name = str(session or "").strip()
        with self._lock:
            dq = self._samples.get(name)
            if not dq:
                return dict(_NEUTRAL)
            recent = list(dq)[-window:]
        n = len(recent)
        wins = sum(1 for s in recent if s["won"])
        return {
            "samples": n,
            "wins": wins,
            "win_rate": (wins / n) if n else 0.0,
            "pnl_sum": round(sum(float(s["pnl"]) for s in recent), 2),
        }

    def adjustment(self, session: str, min_samples: int = 8, window: int = 60) -> dict[str, float]:
        """Ajuste de entrada según rendimiento histórico de la sesión.

        Debajo del umbral de muestra → neutral. Win-rate pobre → más score
        requerido y menos riesgo. Win-rate bueno → leve relajación del score.
        """
        st = self.stats(session, min_samples=min_samples, window=window)
        n = int(st.get("samples", 0))
        if n < min_samples:
            return {"score_bonus": 0.0, "risk_factor": 1.0, "samples": n, "win_rate": st.get("win_rate", 0.0)}
        wr = float(st.get("win_rate", 0.0))
        if wr < 0.45:
            bonus, factor = 12.0, 0.6
        elif wr < 0.55:
            bonus, factor = 6.0, 0.8
        elif wr >= 0.62:
            bonus, factor = -4.0, 1.0
        else:
            bonus, factor = 0.0, 1.0
        return {"score_bonus": bonus, "risk_factor": factor, "samples": n, "win_rate": wr}

    def summary(self) -> dict[str, Any]:
        with self._lock:
            return {
                name: self.stats(name)
                for name in sorted(self._samples.keys())
            }


_shared_tracker: "SessionPerformanceTracker | None" = None
_shared_lock = threading.Lock()


def get_session_tracker() -> "SessionPerformanceTracker":
    """Instancia única compartida por todos los workers/símbolos."""
    global _shared_tracker
    if _shared_tracker is None:
        with _shared_lock:
            if _shared_tracker is None:
                _shared_tracker = SessionPerformanceTracker()
    return _shared_tracker


__all__ = ["SessionPerformanceTracker", "get_session_tracker"]
