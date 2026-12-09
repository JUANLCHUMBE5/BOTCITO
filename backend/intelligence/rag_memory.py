from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import logging
from pathlib import Path
import threading
import numpy as np

from backend.intelligence.ml_filter import asset_family_for_symbol, canonical_setup_name


@dataclass
class TradeMemoryEntry:
    symbol: str
    direction: str
    setup: str
    features: list[float]
    pnl_usd: float
    won: bool
    timestamp: str
    risk_usd: float = 0.0
    pnl_r: float | None = None
    asset_family: str = ""
    session: str = ""
    regime: str = ""
    trade_metrics: dict[str, Any] | None = None


@dataclass
class RAGMemoryInsight:
    available: bool
    samples_found: int
    win_rate: float
    average_pnl_usd: float
    confidence_delta: float
    reason: str
    average_pnl_r: float = 0.0
    effective_samples: float = 0.0
    same_symbol_chronic_trap: bool = False
    historical_behavior: dict[str, float] | None = None


def _neighbor_stats(neighbors: list[tuple[float, TradeMemoryEntry]]) -> tuple[float, float, float, float | None]:
    weights = np.array([weight for weight, _ in neighbors])
    total = weights.sum()
    effective_samples = float(total**2 / np.dot(weights, weights))
    win_rate = float(np.dot(weights, [entry.won for _, entry in neighbors]) / total)
    avg_pnl = float(np.dot(weights, [entry.pnl_usd for _, entry in neighbors]) / total)
    rated = [(weight, entry.pnl_r) for weight, entry in neighbors if entry.pnl_r is not None]
    avg_r = sum(weight * pnl_r for weight, pnl_r in rated) / sum(weight for weight, _ in rated) if rated else None
    return effective_samples, win_rate, avg_pnl, avg_r


def _shrunk_win_rate(effective_samples: float, win_rate: float) -> float:
    # Beta(1, 1) prior with the effective count of weighted neighbors.
    return (effective_samples * win_rate + 1.0) / (effective_samples + 2.0)


def _is_chronic(win_rate: float, avg_pnl: float, avg_r: float | None) -> bool:
    return win_rate <= 0.25 and (avg_pnl < -1.0 if avg_r is None else avg_r <= -1.0)


class RAGMemoryEngine:
    """Motor local de memoria RAG para scalping.
    
    Almacena vectores de características de operaciones pasadas y recupera
    patrones análogos mediante similitud coseno para evaluar la probabilidad
    empírica de éxito antes de abrir nuevas órdenes.
    """

    def __init__(
        self,
        storage_path: str | Path = "data/memory/rag_trade_memory.json",
        similarity_threshold: float = 0.42,
        min_samples: int = 4,
        k_neighbors: int = 10,
    ) -> None:
        self.storage_path = Path(storage_path)
        self.similarity_threshold = float(similarity_threshold)
        self.min_samples = int(min_samples)
        self.k_neighbors = max(1, int(k_neighbors))
        self.memory: list[TradeMemoryEntry] = []
        self.logger = logging.getLogger(__name__)
        self._lock = threading.RLock()
        self._load()

    def _load(self) -> None:
        if not self.storage_path.exists():
            self._initialize_bootstrap_memory()
            return
        try:
            with open(self.storage_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            self.memory = [
                TradeMemoryEntry(
                    symbol=item["symbol"],
                    direction=item["direction"],
                    setup=item.get("setup", ""),
                    features=item["features"],
                    pnl_usd=float(item["pnl_usd"]),
                    won=bool(item["won"]),
                    timestamp=item.get("timestamp", ""),
                    risk_usd=float(item.get("risk_usd") or 0.0),
                    pnl_r=float(item["pnl_r"]) if item.get("pnl_r") is not None else None,
                    asset_family=item.get("asset_family") or "",
                    session=item.get("session") or "",
                    regime=item.get("regime") or "",
                    trade_metrics=item.get("trade_metrics"),
                )
                for item in payload.get("entries", [])
            ]
            self.logger.info("Memoria RAG cargada: %d arquetipos de mercado disponibles", len(self.memory))
        except Exception as exc:
            self.logger.warning("No se pudo cargar memoria RAG desde %s: %s", self.storage_path, exc)
            self.memory = []

    def _save(self) -> None:
        try:
            with self._lock:
                self.storage_path.parent.mkdir(parents=True, exist_ok=True)
                payload = {
                    "version": 2,
                    "total_entries": len(self.memory),
                    "entries": [asdict(entry) for entry in self.memory],
                }
                with open(self.storage_path, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2)
        except Exception as exc:
            self.logger.warning("Error al persistir memoria RAG en %s: %s", self.storage_path, exc)

    def record_trade_outcome(
        self,
        symbol: str,
        direction: str,
        setup: str,
        feature_vector: list[float] | np.ndarray,
        pnl_usd: float,
        timestamp: str = "",
        risk_usd: float = 0.0,
        session: str = "",
        regime: str = "",
        trade_metrics: dict[str, Any] | None = None,
    ) -> None:
        """Registra el desenlace de una posición para alimentar la memoria RAG."""
        vec = (
            [float(x) for x in feature_vector]
            if isinstance(feature_vector, (list, np.ndarray))
            else []
        )
        if not vec:
            return

        effective_risk = float(risk_usd)
        if not np.isfinite(effective_risk) or effective_risk <= 0:
            effective_risk = 0.0
        pnl_usd = float(pnl_usd)
        entry = TradeMemoryEntry(
            symbol=symbol,
            direction=direction,
            setup=setup,
            features=vec,
            pnl_usd=pnl_usd,
            won=pnl_usd > 0.0,
            timestamp=timestamp,
            risk_usd=effective_risk,
            pnl_r=float(np.clip(pnl_usd / effective_risk, -3.0, 5.0)) if effective_risk else None,
            asset_family=asset_family_for_symbol(symbol),
            session=session,
            regime=regime,
            trade_metrics=dict(trade_metrics) if isinstance(trade_metrics, dict) and trade_metrics else None,
        )
        with self._lock:
            self.memory.append(entry)
            if len(self.memory) > 2000:
                self.memory = self.memory[-2000:]
            self._save()
        self.logger.info(
            "🧠 RAG Memory: Registrado trade en %s (%s, PnL: %.2f USD). Memoria total: %d",
            symbol,
            direction,
            pnl_usd,
            len(self.memory),
        )

    def prune_incompatible_entries(self, expected_dim: int | None = None) -> int:
        """Elimina entradas heredadas con dimensión incompatible o inválida."""
        with self._lock:
            if not self.memory:
                return 0
            if expected_dim is None:
                # Mantener la dimensión mayoritaria más reciente
                dims: dict[int, int] = {}
                for entry in self.memory:
                    d = len(entry.features)
                    dims[d] = dims.get(d, 0) + 1
                expected_dim = max(dims, key=lambda d: (dims[d], d)) if dims else 0
            before = len(self.memory)
            self.memory = [e for e in self.memory if len(e.features) == expected_dim and expected_dim > 0]
            removed = before - len(self.memory)
            if removed > 0:
                self._save()
                self.logger.info("🧹 RAG Memory: eliminadas %d entradas heredadas incompatibles (dim != %d)", removed, expected_dim)
            return removed

    def query_similarity(
        self,
        symbol: str,
        direction: str,
        current_features: list[float] | np.ndarray,
        setup: str = "",
        session: str = "",
        regime: str = "",
    ) -> RAGMemoryInsight:
        """Busca patrones históricos similares usando estandarización por característica y similitud coseno."""
        with self._lock:
            memory_snapshot = list(self.memory)
        if not memory_snapshot:
            return RAGMemoryInsight(False, 0, 0.5, 0.0, 0.0, "memoria RAG vacía")

        current_vec = np.asarray(current_features, dtype=float)
        if current_vec.size == 0 or np.linalg.norm(current_vec) <= 1e-9:
            return RAGMemoryInsight(False, 0, 0.5, 0.0, 0.0, "vector de características nulo")

        target_canonical = canonical_setup_name(setup) if setup else ""
        target_family = asset_family_for_symbol(symbol)
        exact_candidates: list[TradeMemoryEntry] = []
        family_candidates: list[TradeMemoryEntry] = []
        for entry in memory_snapshot:
            if entry.direction != direction:
                continue
            if (entry.asset_family or asset_family_for_symbol(entry.symbol)) != target_family:
                continue
            common_len = min(len(entry.features), len(current_vec))
            # Keep same-schema comparisons available for existing compact vectors.
            if len(entry.features) != len(current_vec) and common_len < 50:
                continue
            if float(np.linalg.norm(entry.features[:common_len])) <= 1e-9:
                continue
            if setup and entry.setup:
                if entry.setup == setup:
                    exact_candidates.append(entry)
                elif target_canonical and canonical_setup_name(entry.setup) == target_canonical:
                    family_candidates.append(entry)
            else:
                exact_candidates.append(entry)

        candidates = exact_candidates if len(exact_candidates) >= self.min_samples else (exact_candidates + family_candidates)
        if not candidates:
            return RAGMemoryInsight(
                True,
                0,
                0.5,
                0.0,
                0.0,
                "sin coincidencias vectoriales significativas",
            )

        # Standardize within each shared width so mixed schemas can compete for top-k.
        by_width: dict[int, list[TradeMemoryEntry]] = {}
        for entry in candidates:
            common_len = min(len(entry.features), len(current_vec))
            by_width.setdefault(common_len, []).append(entry)

        similarities: list[tuple[float, TradeMemoryEntry]] = []
        for common_len, group in by_width.items():
            query = current_vec[:common_len]
            if np.linalg.norm(query) <= 1e-9:
                continue
            matrix = np.asarray([e.features[:common_len] for e in group], dtype=float)
            # Estandarización por característica cuando hay >= 3 muestras distintas para evitar que
            # variables de escala grande dominen el coseno; preserva 1.0 para vectores idénticos.
            if len(group) >= 3:
                mean = matrix.mean(axis=0)
                std = matrix.std(axis=0)
                scale = np.where(std > 1e-6, std, 1.0)
                norm_matrix = (matrix - mean) / scale
                norm_query = (query - mean) / scale
            else:
                norm_matrix = matrix
                norm_query = query

            q_norm = float(np.linalg.norm(norm_query))
            if q_norm <= 1e-9:
                norm_matrix = matrix
                norm_query = query
                q_norm = float(np.linalg.norm(norm_query))

            for entry, entry_scaled in zip(group, norm_matrix):
                e_norm = float(np.linalg.norm(entry_scaled))
                if e_norm <= 1e-9:
                    continue
                cosine_sim = float(np.dot(norm_query, entry_scaled) / (q_norm * e_norm))
                if cosine_sim >= self.similarity_threshold and cosine_sim > 0:
                    weight = min(1.0, cosine_sim) * (1.35 if entry.symbol == symbol else 0.65)
                    if session:
                        weight *= 1.20 if entry.session == session else 0.85
                    if regime:
                        weight *= 1.20 if entry.regime == regime else 0.80
                    similarities.append((weight, entry))

        if not similarities:
            return RAGMemoryInsight(
                True,
                0,
                0.5,
                0.0,
                0.0,
                "sin coincidencias vectoriales significativas",
            )

        similarities.sort(key=lambda x: x[0], reverse=True)
        top_k = similarities[: self.k_neighbors]
        sample_count = len(top_k)

        n_eff, weighted_wr, avg_pnl, avg_r = _neighbor_stats(top_k)
        win_rate = _shrunk_win_rate(n_eff, weighted_wr)
        same_symbol = [(weight, entry) for weight, entry in top_k if entry.symbol == symbol]
        same_symbol_chronic = False
        if len(same_symbol) >= self.min_samples:
            local_n, local_wr, local_usd, local_r = _neighbor_stats(same_symbol)
            same_symbol_chronic = _is_chronic(
                _shrunk_win_rate(local_n, local_wr), local_usd, local_r
            )
        outcome = avg_pnl if avg_r is None else avg_r
        outcome_label = f"{outcome:+.2f} {'USD' if avg_r is None else 'R'}"

        if sample_count < self.min_samples:
            delta = 0.0
            reason = f"RAG: {sample_count} patrones gemelos (muestras insuficientes < {self.min_samples})"
        elif _is_chronic(win_rate, avg_pnl, avg_r):
            delta = -20.0
            reason = f"RAG ALERTA TRAMPA (CRÓNICA): {sample_count} patrones gemelos fallidos ({win_rate:.0%}, avg {outcome_label})"
        elif (win_rate <= 0.35 and outcome < -0.30) or (win_rate <= 0.20 and outcome <= 0.0):
            delta = -12.0
            reason = f"RAG ALERTA TRAMPA: {sample_count} patrones gemelos fallidos ({win_rate:.0%}, avg {outcome_label})"
        elif avg_r is not None and avg_r < 0.0:
            delta = -5.0
            reason = f"RAG: {sample_count} patrones con expectativa negativa ({win_rate:.0%}, avg {outcome_label})"
        elif win_rate >= 0.60 and outcome > 0.0:
            delta = 8.0
            reason = f"RAG: {sample_count} patrones similares ganadores ({win_rate:.0%}, {outcome_label})"
        elif win_rate >= 0.50:
            delta = 3.0
            reason = f"RAG: {sample_count} patrones moderadamente favorables ({win_rate:.0%})"
        else:
            delta = -5.0
            reason = f"RAG: {sample_count} patrones con sesgo desfavorable ({win_rate:.0%}, avg {outcome_label})"

        hist_behavior: dict[str, float] = {}
        for key, out_key in (("mae_r", "avg_mae_r"), ("mfe_r", "avg_mfe_r"), ("duration_minutes", "avg_duration_min")):
            vals = [
                float(e.trade_metrics[key])
                for _, e in top_k
                if isinstance(e.trade_metrics, dict) and e.trade_metrics.get(key) is not None
            ]
            if vals:
                hist_behavior[out_key] = round(sum(vals) / len(vals), 3)

        return RAGMemoryInsight(
            available=True,
            samples_found=sample_count,
            win_rate=weighted_wr if avg_r is None else win_rate,
            average_pnl_usd=avg_pnl,
            confidence_delta=delta,
            reason=reason,
            average_pnl_r=avg_r if avg_r is not None else 0.0,
            effective_samples=n_eff,
            same_symbol_chronic_trap=same_symbol_chronic,
            historical_behavior=hist_behavior or None,
        )

    def _initialize_bootstrap_memory(self) -> None:
        """Crea arquetipos base de mercado para inicialización rápida."""
        self.memory = []
        self._save()


def evaluate_causal_rag_veto(
    query_vec: np.ndarray | list[float],
    prior_episodes: list[dict],
    *,
    as_of_ts: object = None,
    min_effective_n: float = 30.0,
    similarity_threshold: float = 0.42,
    z_ucb95: float = 1.645,
) -> dict:
    """Evalúa veto causal RAG 24D con deduplicación, abstención por n_eff y UCB unilateral 95%."""
    qv = np.asarray(query_vec, dtype=float)
    qn = float(np.linalg.norm(qv))
    if qv.size == 0 or qn <= 1e-9:
        return {"veto": False, "abstained": True, "n_eff": 0.0, "mu_w": 0.0, "ucb95": 0.0, "reason": "null_query"}

    if as_of_ts is None:
        return {"veto": False, "abstained": True, "n_eff": 0.0, "mu_w": 0.0, "ucb95": 0.0, "reason": "missing_as_of_ts"}

    # Filtro causal estricto + deduplicación de episodios
    causal_pool: list[dict] = []
    seen_keys: set[tuple] = set()
    for ep in prior_episodes:
        ep_exit = ep.get("exit_ts")
        try:
            is_causal = ep_exit is not None and bool(ep_exit <= as_of_ts)
        except TypeError:
            is_causal = False
        if not is_causal:
            continue
        key = (ep.get("symbol", ""), ep.get("direction", ""), str(ep.get("entry_ts", ep.get("exit_ts", len(causal_pool)))))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        causal_pool.append(ep)

    if not causal_pool:
        return {"veto": False, "abstained": True, "n_eff": 0.0, "mu_w": 0.0, "ucb95": 0.0, "reason": "empty_pool"}

    mv = np.asarray([ep["f24"] for ep in causal_pool], dtype=float)
    mn = np.linalg.norm(mv, axis=1)
    sims = (mv @ qv) / np.maximum(qn * mn, 1e-12)
    mask = sims >= similarity_threshold
    if not np.any(mask):
        return {"veto": False, "abstained": True, "n_eff": 0.0, "mu_w": 0.0, "ucb95": 0.0, "reason": "no_matches"}

    w = sims[mask].astype(float)
    r = np.asarray([float(causal_pool[idx]["net_r"]) for idx in np.where(mask)[0]], dtype=float)
    sum_w = float(np.sum(w))
    sum_w2 = float(np.sum(w * w))
    n_eff = (sum_w * sum_w / sum_w2) if sum_w2 > 0 else 0.0

    if n_eff < min_effective_n:
        return {
            "veto": False,
            "abstained": True,
            "n_eff": n_eff,
            "mu_w": 0.0,
            "ucb95": 0.0,
            "reason": f"abstain_low_n_eff ({n_eff:.1f} < {min_effective_n:.0f})",
        }

    mu_w = float(np.sum(w * r) / sum_w)
    var_w = float(np.sum(w * (r - mu_w) ** 2) / sum_w)
    if n_eff > 1.0:
        var_w *= n_eff / (n_eff - 1.0)
    se_w = float(np.sqrt(max(var_w, 0.0) / n_eff))
    ucb95 = mu_w + z_ucb95 * se_w
    veto = bool(ucb95 < 0.0)
    return {
        "veto": veto,
        "abstained": False,
        "n_eff": n_eff,
        "mu_w": mu_w,
        "ucb95": ucb95,
        "reason": "ucb95_negative" if veto else "ucb95_non_negative",
    }
