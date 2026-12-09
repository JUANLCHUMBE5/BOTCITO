from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
import threading
from collections import Counter
from collections.abc import Iterable
from backend.storage.models import Position


SYMBOL_EXPOSURE_BUCKETS = {
    "US_EQUITY": ("USTECm", "US30m", "US500m", "NVDAm", "TSLAm", "AAPLm", "AMDm"),
    "USD_EXPOSURE": ("EURUSDm", "GBPUSDm", "AUDUSDm", "XAUUSDm", "XAGUSDm", "USDJPYm"),
    "EUR_EXPOSURE": ("EURUSDm", "EURJPYm"),
    "JPY_CARRY": ("USDJPYm", "EURJPYm", "GBPJPYm"),
    "CRYPTO_BETA": ("BTCUSDTm", "ETHUSDm", "SOLUSDm"),
    "ENERGY": ("USOILm", "UKOILm"),
}


def get_exposure_keys(symbol: str, side: str) -> list[tuple[str, str]]:
    symbol, side = symbol.upper(), side.upper()
    if side not in {"LONG", "SHORT"}:
        return []
    opposite = "SHORT" if side == "LONG" else "LONG"
    return [
        (bucket, opposite if bucket == "USD_EXPOSURE" and symbol == "USDJPYM" else side)
        for bucket, symbols in SYMBOL_EXPOSURE_BUCKETS.items()
        if any(symbol == member.upper() for member in symbols)
    ]


def is_position_protected(position: Position) -> bool:
    if position.breakeven_armed:
        return True
    stop, entry = position.stop_loss_price, position.entry_price
    return stop > 0 and entry > 0 and (
        (position.side == "LONG" and stop >= entry)
        or (position.side == "SHORT" and stop <= entry)
    )


@dataclass
class AccountState:
    paper_balance_usdt: float
    paper_xrp_balance: float = 0.0
    wallet_total_usdt: float = 0.0
    daily_start_equity: float = 0.0
    daily_realized_pnl: float = 0.0
    current_day: date | None = None
    circuit_breaker_triggered: bool = False
    post_profit_cooldown_until: datetime | None = None
    post_loss_cooldown_until: datetime | None = None
    last_profitable_pnl: float = 0.0
    consecutive_losses_by_symbol: dict[str, int] = field(default_factory=dict)
    symbol_block_until: dict[str, datetime] = field(default_factory=dict)
    last_high_score_entry_at: datetime | None = None


@dataclass
class AccountRuntime:
    """Estado y bloqueos compartidos por todos los símbolos de una cuenta."""

    state: AccountState
    lock: threading.RLock = field(default_factory=threading.RLock, repr=False)
    pending_entries: int = 0
    restored: bool = False
    symbol_unrealized_pnl: dict[str, float] = field(default_factory=dict)
    pending_bucket_entries: dict[tuple[str, str], int] = field(default_factory=dict)

    @classmethod
    def from_balance(cls, balance: float) -> "AccountRuntime":
        return cls(
            state=AccountState(
                paper_balance_usdt=balance,
                wallet_total_usdt=balance,
                daily_start_equity=balance,
            )
        )

    def reserve_entry(self, open_positions: int, maximum: int) -> bool:
        with self.lock:
            effective_ceiling = min(maximum, 8) if maximum > 0 else 8
            if open_positions + self.pending_entries >= effective_ceiling:
                return False
            self.pending_entries += 1
            return True

    def reserve_portfolio_entry(
        self,
        open_positions: int,
        maximum: int,
        score: float,
        second_min_score: float,
        second_requires_protected: bool,
        third_min_score: float,
        third_requires_protected: bool,
        existing_positions_protected: bool,
        *,
        symbol: str = "",
        side: str = "",
        bucket_cap: int | None = None,
        portfolio_positions: Iterable[Position] = (),
    ) -> tuple[bool, str]:
        """Reserva atómica por nivel con techo global inviolable de 8 operaciones totales en la cuenta."""
        with self.lock:
            occupied = open_positions + self.pending_entries
            # R4: Techo global inviolable de 8 operaciones totales
            effective_ceiling = min(maximum, 8) if maximum > 0 else 8
            if occupied >= effective_ceiling:
                return False, f"techo global de posiciones alcanzado ({occupied}/{effective_ceiling})"

            if occupied == 1 and score < second_min_score:
                return False, f"segunda posición requiere score {second_min_score:.0f}"
            if occupied >= 2 and score < third_min_score:
                return False, f"posición adicional requiere score {third_min_score:.0f}"

            # Exigencia estricta de protección previa para posiciones adicionales
            if occupied == 1 and second_requires_protected and not existing_positions_protected:
                return False, "segunda posición requiere que las previas estén protegidas en Break-Even"
            if occupied >= 2 and third_requires_protected and not existing_positions_protected:
                return False, "posición adicional requiere que las previas estén protegidas en Break-Even"

            if bucket_cap is not None:
                exposure_keys = get_exposure_keys(symbol, side)
                unprotected = Counter(
                    key
                    for position in portfolio_positions
                    if not is_position_protected(position)
                    for key in get_exposure_keys(position.symbol, position.side)
                )
                all_open_keys = Counter(
                    key
                    for position in portfolio_positions
                    for key in get_exposure_keys(position.symbol, position.side)
                )
                for key in exposure_keys:
                    if key[0] == "US_EQUITY":
                        opp_side = "SHORT" if key[1] == "LONG" else "LONG"
                        opp_key = ("US_EQUITY", opp_side)
                        if all_open_keys.get(opp_key, 0) + self.pending_bucket_entries.get(opp_key, 0) > 0:
                            return False, f"exposición correlacionada opuesta US_EQUITY ({opp_side} activa)"
                    count = unprotected[key] + self.pending_bucket_entries.get(key, 0)
                    if count >= bucket_cap:
                        return False, f"exposición correlacionada {key[0]} {key[1]} ({count}/{bucket_cap})"
                for key in exposure_keys:
                    self.pending_bucket_entries[key] = self.pending_bucket_entries.get(key, 0) + 1
            self.pending_entries += 1
            return True, ""

    def release_entry(self, exposure_keys: Iterable[tuple[str, str]] = ()) -> None:
        with self.lock:
            self.pending_entries = max(0, self.pending_entries - 1)
            for key in exposure_keys:
                count = self.pending_bucket_entries.get(key, 0)
                if count > 1:
                    self.pending_bucket_entries[key] = count - 1
                else:
                    self.pending_bucket_entries.pop(key, None)


def is_cooldown_active(until_dt: datetime | None) -> bool:
    """Verifica si un cooldown está activo actualmente."""
    if until_dt is None:
        return False
    return datetime.now(timezone.utc) < until_dt


def cooldown_remaining_minutes(until_dt: datetime | None) -> float:
    """Retorna los minutos restantes de un cooldown."""
    if until_dt is None:
        return 0.0
    remaining = (until_dt - datetime.now(timezone.utc)).total_seconds() / 60.0
    return max(0.0, remaining)


def calculate_position_metrics(
    current_price: float,
    position: Position | None,
    contract_size: float = 1.0,
    *,
    tick_value: float = 0.0,
    tick_size: float = 0.0,
    jpy_usd_rate: float = 0.0,
) -> tuple[float, float, float, float, float]:
    """Calcula margen usado, costo, nocional, PnL flotante y % de PnL de una posición abierta en USD."""
    if position is None:
        return 0.0, 0.0, 0.0, 0.0, 0.0

    current_notional = position.quantity * contract_size * current_price
    if tick_value > 0 and tick_size > 0 and position.entry_price > 0:
        sign = 1.0 if position.side == "LONG" else -1.0
        unrealized_pnl = sign * ((current_price - position.entry_price) / tick_size) * tick_value * position.quantity
    else:
        unrealized_pnl = (
            current_notional - position.cost_usdt
            if position.side == "LONG"
            else position.cost_usdt - current_notional
        )
        if "JPY" in position.symbol.upper() and current_price > 0:
            divisor = jpy_usd_rate if jpy_usd_rate > 0 else current_price
            unrealized_pnl = unrealized_pnl / divisor

    cost_usd = position.cost_usdt
    if "JPY" in position.symbol.upper() and current_price > 0:
        divisor = jpy_usd_rate if jpy_usd_rate > 0 else current_price
        current_notional = current_notional / divisor
        cost_divisor = jpy_usd_rate if jpy_usd_rate > 0 else (position.entry_price if position.entry_price > 0 else current_price)
        cost_usd = position.cost_usdt / cost_divisor

    margin_used = position.margin_used_usdt if position.margin_used_usdt > 0 else cost_usd
    unrealized_pct = (unrealized_pnl / margin_used * 100) if margin_used > 0 else 0.0
    return margin_used, cost_usd, current_notional, unrealized_pnl, unrealized_pct


def estimate_account_equity(
    current_price: float,
    state: AccountState,
    position: Position | None,
    contract_size: float = 1.0,
) -> float:
    """Calcula el patrimonio (equity) total actual de la cuenta."""
    if state.wallet_total_usdt > 0:
        base_wallet = state.wallet_total_usdt
    else:
        base_wallet = state.paper_balance_usdt

    if position is None:
        return max(0.0, base_wallet)

    _, _, _, unrealized_pnl, _ = calculate_position_metrics(current_price, position, contract_size)
    return max(0.0, base_wallet + unrealized_pnl)


def roll_daily_context(
    state: AccountState,
    today: date,
    current_equity: float,
) -> None:
    """Reinicia el balance base de inicio del día al cambiar de jornada."""
    if state.current_day != today:
        state.current_day = today
        state.daily_start_equity = current_equity
        state.daily_realized_pnl = 0.0
        state.circuit_breaker_triggered = False


def circuit_breaker_reached(
    start_equity: float,
    current_equity: float,
    loss_limit_pct: float,
    loss_limit_usd: float,
) -> bool:
    """Activa el límite que se alcance primero; cero significa desactivado."""
    loss = max(0.0, start_equity - current_equity)
    limits: list[float] = []
    if loss_limit_usd > 0:
        limits.append(loss_limit_usd)
    if loss_limit_pct > 0 and start_equity > 0:
        limits.append(start_equity * loss_limit_pct)
    return bool(limits) and loss >= min(limits)


def calculate_potential_loss(
    entry_price: float,
    stop_loss_price: float,
    contract_size: float,
    quantity: float,
    symbol: str = "",
    *,
    tick_value: float = 0.0,
    tick_size: float = 0.0,
    jpy_usd_rate: float = 0.0,
) -> float:
    """Pérdida bruta estimada en USD si el SL se ejecuta exactamente al precio solicitado."""
    dist = abs(entry_price - stop_loss_price)
    lots = max(0.0, quantity)
    if tick_value > 0 and tick_size > 0:
        return (dist / tick_size) * tick_value * lots
    raw_loss = dist * max(0.0, contract_size) * lots
    if "JPY" in symbol.upper():
        # Prioridad: (1) tick_value/tick_size real de MT5 (línea 257), (2) jpy_usd_rate dinámico (ej. USDJPYm),
        # (3) entry_price en USDJPYm; en cruces sin tasa ni tick_value exigir tasa explícita o usar proxy documentado.
        if jpy_usd_rate > 0:
            return raw_loss / jpy_usd_rate
        if symbol.upper().startswith("USDJPY") and entry_price > 0:
            return raw_loss / entry_price
        raise ValueError(f"Se requiere tick_value/tick_size o jpy_usd_rate dinámico para convertir pérdida JPY de {symbol}")
    return raw_loss


def calculate_breakeven_offset_price(
    entry_price: float,
    spread_price: float,
    fee_rate: float,
    spread_multiplier: float,
    fee_sides: float,
    safety_buffer_pct: float,
) -> float:
    """Convierte spread, comisiones estimadas y colchón en distancia de precio."""
    spread_component = max(0.0, spread_price) * max(1.0, spread_multiplier)
    fee_component = max(0.0, entry_price) * max(0.0, fee_rate) * max(0.0, fee_sides)
    safety_component = max(0.0, entry_price) * max(0.0, safety_buffer_pct)
    return spread_component + fee_component + safety_component
