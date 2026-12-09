"""Offline-learned guardrail built from closed-trade history, not live retraining."""
from __future__ import annotations
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LossPolicyDecision:
    blocked: bool
    reason: str = ""


class LossPatternGuard:
    def __init__(self, path: str | Path, enabled: bool, paper_only: bool) -> None:
        self.enabled, self.paper_only = enabled, paper_only
        try:
            self.rules = json.loads(Path(path).read_text(encoding="utf-8")).get("blocked", {})
        except (OSError, json.JSONDecodeError):
            self.rules = {}

    def evaluate(self, symbol: str, setup: str, direction: str, trading_mode: str) -> LossPolicyDecision:
        if not self.enabled or (self.paper_only and trading_mode != "paper"):
            return LossPolicyDecision(False)
        rule = self.rules.get(f"{symbol}|{setup}|{direction}")
        if not rule:
            return LossPolicyDecision(False)
        return LossPolicyDecision(True, f"filtro histórico: {setup} ({rule['operations']} ops, WR {rule['win_rate']:.0%}, PnL {rule['net_pnl_usd']:.2f} USD)")
