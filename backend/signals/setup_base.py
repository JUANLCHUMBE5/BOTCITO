"""Base dataclass for signal setup results.

Campos comunes a los setups de entrada (swing_h1, swing_htf, capitulation,
zone_bos_retest). Los setups concretos heredan de SignalSetup y solo declaran
sus campos extra. NO unifica smc_fvg_fib (SMCFibonacciSetup) ni
institutional_tracker_models (InstitutionalSetup): tienen contratos distintos.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SignalSetup:
    valid: bool
    direction: str = ""
    setup_name: str = ""
    score: float = 0.0
    stop_loss_price: float = 0.0
    take_profit_price: float = 0.0
    reason: str = ""
