from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd

from backend.config.config import StrategyConfig
from backend.storage.models import Position
from backend.risk.risk import calculate_breakeven_offset_price


def _breakeven_offset(position: Position, row: pd.Series, config: StrategyConfig) -> float:
    return calculate_breakeven_offset_price(
        position.entry_price,
        float(row.get("spread_price", 0.0)),
        config.value_for_symbol(position.symbol, "open_fee_rate", config.open_fee_rate),
        config.breakeven_spread_multiplier,
        config.breakeven_fee_sides,
        config.breakeven_safety_buffer_pct,
    )


def _unprotected_time_stop_due(position: Position, config: StrategyConfig) -> bool:
    if config.bool_for_symbol(position.symbol, "structure_exit_enabled", False):
        return False
    max_minutes = config.value_for_symbol(position.symbol, "max_unprotected_hold_minutes", 0.0)
    if max_minutes <= 0 or not position.opened_at:
        return False
    if position.breakeven_armed or position.trailing_stop_price > 0:
        return False
    try:
        opened_at = datetime.fromisoformat(str(position.opened_at).replace("Z", "+00:00"))
        if opened_at.tzinfo is None:
            opened_at = opened_at.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False
    age_minutes = (datetime.now(timezone.utc) - opened_at.astimezone(timezone.utc)).total_seconds() / 60.0
    return age_minutes >= max_minutes


def _contract_units(position: Position) -> float:
    denominator = position.entry_price * max(position.quantity, 1e-12)
    contract_size = position.cost_usdt / denominator if denominator > 0 else 0.0
    return max(0.0, position.quantity * contract_size)


def _parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _apply_small_profit_protection(
    position: Position,
    row: pd.Series,
    config: StrategyConfig,
    favorable_price: float,
    jpy_usd_rate: float = 0.0,
) -> tuple[float, bool]:
    """Protege una ganancia monetaria usando PnL ejecutable y retención dinámica del pico."""
    units = _contract_units(position)
    if units <= 0:
        return 0.0, False

    current_executable = (
        float(row.get("bid", row["close"]))
        if position.side == "LONG"
        else float(row.get("ask", row["close"]))
    )
    # Conversión JPY→USD: el PnL cotizado en JPY se divide por la tasa USDJPY
    # real. Para USDJPYm el propio precio sirve; para cruces (EURJPY, GBPJPY)
    # se requiere jpy_usd_rate explícito para no dividir por el cruce errado.
    jpy_divisor = jpy_usd_rate if jpy_usd_rate > 0 else current_executable
    peak_pnl = (
        (favorable_price - position.entry_price) * units
        if position.side == "LONG"
        else (position.entry_price - favorable_price) * units
    )
    current_pnl = (
        (current_executable - position.entry_price) * units
        if position.side == "LONG"
        else (position.entry_price - current_executable) * units
    )
    is_jpy = "JPY" in position.symbol.upper()
    if is_jpy and jpy_divisor > 0:
        peak_pnl /= jpy_divisor
        current_pnl /= jpy_divisor

    # Solo telemetria: minimo observado en esta instancia, sin alterar las salidas.
    position.mae_usd = min(position.mae_usd or 0.0, current_pnl)

    improvement = config.value_for_symbol(
        position.symbol,
        "profit_peak_improvement_usd",
        config.profit_peak_improvement_usd,
    )
    now = datetime.now(timezone.utc)
    # Mantener el máximo observado en cada ciclo. El umbral solo evita mover
    # favorable_peak_at por mejoras diminutas y reiniciar el temporizador de
    # estancamiento; no debe impedir que se registre el pico monetario real.
    if position.favorable_peak_at is None or peak_pnl >= (
        position.favorable_peak_pnl_usd + max(improvement, 0.01)
    ):
        position.favorable_peak_at = now.isoformat()
    position.favorable_peak_pnl_usd = max(position.favorable_peak_pnl_usd, peak_pnl)

    activation = config.value_for_symbol(
        position.symbol,
        "profit_lock_activation_usd",
        config.profit_lock_activation_usd,
    )
    if activation <= 0:
        r_multiple = config.value_for_symbol(
            position.symbol,
            "profit_lock_r_multiple",
            config.profit_lock_r_multiple,
        )
        ref_sl = float(getattr(position, "initial_stop_loss_price", 0.0) or 0.0)
        if ref_sl > 0:
            initial_sl_dist = abs(position.entry_price - ref_sl)
        elif not position.breakeven_armed and position.stop_loss_price > 0:
            initial_sl_dist = abs(position.entry_price - position.stop_loss_price)
        else:
            initial_sl_dist = 0.0
        r_based_lock = True
        r_initial_usd = initial_sl_dist * units
        atr_pct = max(float(row.get("atr_pct", 0.0)), 1e-6)
        atr_usd = position.entry_price * atr_pct * units
        if is_jpy and jpy_divisor > 0:
            r_initial_usd /= jpy_divisor
            atr_usd /= jpy_divisor
        activation = max(r_initial_usd * r_multiple, atr_usd * 1.0)

    else:
        r_based_lock = False

    if activation <= 0 or position.favorable_peak_pnl_usd < activation:
        return current_pnl, False

    retain_ratio = config.value_for_symbol(
        position.symbol,
        "profit_lock_retain_ratio",
        config.profit_lock_retain_ratio,
    )
    floor_base_usd = config.value_for_symbol(
        position.symbol,
        "profit_lock_floor_usd",
        config.profit_lock_floor_usd,
    )

    opened_at = _parse_utc(position.opened_at)
    age_seconds = (now - opened_at).total_seconds() if opened_at else 999.0
    # Periodo de maduración de 2 a 3 velas M1 (150s): no estrangular con pisos de centavos en el rebote inicial
    is_maturing = age_seconds < 150.0

    peak = position.favorable_peak_pnl_usd
    if (activation >= 4.0 or r_based_lock) and retain_ratio > 0.0:
        # Runner protection mode: respect configured retain_ratio (e.g. 45% of peak) without 80-90% ratchet strangling
        dynamic_floor_usd = max(floor_base_usd, peak * retain_ratio)
    else:
        ratchet_floor = 0.0
        if peak >= 20.0:
            ratchet_floor = 16.00
        elif peak >= 15.0:
            ratchet_floor = 10.50
        elif peak >= 12.0:
            ratchet_floor = 8.50
        elif peak >= 7.0:
            ratchet_floor = 5.00
        elif peak >= 4.0:
            ratchet_floor = 2.80
        elif peak >= 3.0:
            ratchet_floor = 2.10
        elif peak >= 2.0:
            ratchet_floor = 1.35
        elif not is_maturing:
            if peak >= 1.00:
                ratchet_floor = 0.60
            elif peak >= 0.70:
                ratchet_floor = 0.40

        if is_maturing and peak < 2.50:
            hard_retention_floor = max(floor_base_usd, ratchet_floor)
        else:
            hard_retention_floor = max(floor_base_usd, peak * 0.50, ratchet_floor)

        atr_val = float(row.get("atr_14", 0.0)) if hasattr(row, "get") else 0.0
        if atr_val > 0 and units > 0:
            symbol = position.symbol.upper()
            breath_mult = 0.8
            if "XAU" in symbol:
                breath_mult = 1.5 if is_maturing else 1.0
            elif symbol.startswith(("US30", "USTEC", "US500", "BTC", "ETH", "SOL")):
                breath_mult = 1.3
            min_breath_usd = atr_val * breath_mult * units
            if is_jpy and jpy_divisor > 0:
                min_breath_usd /= jpy_divisor
            dynamic_floor_usd = max(hard_retention_floor, peak - min_breath_usd)
        else:
            dynamic_floor_usd = max(hard_retention_floor, peak * retain_ratio)

    floor_usd = max(0.0, dynamic_floor_usd)

    price_delta = (
        (floor_usd * jpy_divisor / units)
        if (is_jpy and jpy_divisor > 0)
        else (floor_usd / units if units > 0 else 0.0)
    )
    if position.side == "LONG":
        floor_price = position.entry_price + price_delta
        position.stop_loss_price = max(position.stop_loss_price, floor_price)
    else:
        floor_price = position.entry_price - price_delta
        position.stop_loss_price = min(position.stop_loss_price, floor_price)
    position.breakeven_armed = True
    position.profit_lock_armed = True

    ceiling = config.value_for_symbol(
        position.symbol,
        "profit_stagnation_ceiling_usd",
        config.profit_stagnation_ceiling_usd,
    )
    stagnation_minutes = config.value_for_symbol(
        position.symbol,
        "profit_stagnation_minutes",
        config.profit_stagnation_minutes,
    )
    has_indicators = ("ema_20" in row) if hasattr(row, "__contains__") else False
    if not has_indicators:
        reversal_pattern = True
    elif position.side == "LONG":
        reversal_pattern = bool(
            row.get("is_bearish_engulfing", False)
            or row.get("is_bearish_pinbar", False)
            or float(row["close"]) < float(row.get("ema_20", row["close"]))
            or (float(row.get("rsi_14", 50.0)) > 70.0 and float(row.get("macd_hist", 0.0)) < float(row.get("prev_macd_hist", 0.0)))
        )
    else:
        reversal_pattern = bool(
            row.get("is_bullish_engulfing", False)
            or row.get("is_bullish_pinbar", False)
            or float(row["close"]) > float(row.get("ema_20", row["close"]))
            or (float(row.get("rsi_14", 50.0)) < 30.0 and float(row.get("macd_hist", 0.0)) > float(row.get("prev_macd_hist", 0.0)))
        )

    peak_at = _parse_utc(position.favorable_peak_at)
    within_stagnation_band = ceiling <= 0 or position.favorable_peak_pnl_usd <= ceiling
    stagnated = bool(
        stagnation_minutes > 0
        and peak_at is not None
        and within_stagnation_band
        and current_pnl >= floor_usd
        and (now - peak_at).total_seconds() >= stagnation_minutes * 60.0
        and reversal_pattern
    )
    return current_pnl, stagnated


def evaluate_institutional_invalidation(
    position: Position,
    row: pd.Series,
    config: StrategyConfig | None = None,
    tracker: Any = None,
    setup: Any = None,
) -> dict[str, Any]:
    """
    Evaluates dynamic invalidation for an open position tied to an institutional setup.
    If the setup reaches "Idea Muerta/Invalidada" or breaches its structural invalidator,
    triggers a protective close before the full Stop Loss is hit.
    """
    setup_id = getattr(position, "institutional_setup_id", None)
    entry_order_id = str(getattr(position, "entry_order_id", "") or "")
    setup_name = str(getattr(position, "setup_name", "") or "")

    is_inst = bool(
        setup_id
        or "inst:" in entry_order_id
        or "inst_" in entry_order_id
        or "inst_" in setup_name
        or "hammer" in setup_name
        or "equilibrium" in setup_name
        or "poc" in setup_name
        or "imbalance" in setup_name
        or getattr(position, "invalidation_price", None) is not None
        or setup is not None
    )

    if not is_inst and tracker is None:
        return {"should_close": False, "reason": "", "quantity": 0.0}

    price = float(row.get("bid", row["close"])) if position.side == "LONG" else float(row.get("ask", row["close"]))
    c = float(row["close"])
    o = float(row.get("open", c))

    # 1. Check via tracker if provided
    if tracker is not None and hasattr(tracker, "check_position_invalidation"):
        invalidated, reason = tracker.check_position_invalidation(position, price, candle=row)
        if invalidated:
            return {
                "should_close": True,
                "reason": "institutional_idea_invalidated",
                "quantity": position.quantity,
                "detail": reason,
            }

    # 2. Check explicit setup object
    if setup is not None:
        state = getattr(setup, "state", "")
        if state == "Idea Muerta/Invalidada":
            return {
                "should_close": True,
                "reason": "institutional_idea_invalidated",
                "quantity": position.quantity,
                "detail": f"Setup {getattr(setup, 'setup_id', '')} en estado Idea Muerta/Invalidada",
            }
        setup_type = getattr(setup, "setup_type", "")
        if setup_type == "equilibrium_50":
            level = getattr(setup, "level_50", None) or getattr(setup, "key_level", None)
            if level is not None:
                if position.side == "LONG" and c < level:
                    return {
                        "should_close": True,
                        "reason": "institutional_idea_invalidated",
                        "quantity": position.quantity,
                        "detail": f"Cierre M5 ({c:.5f}) bajo 50% Equilibrium ({level:.5f})",
                    }
                elif position.side == "SHORT" and c > level:
                    return {
                        "should_close": True,
                        "reason": "institutional_idea_invalidated",
                        "quantity": position.quantity,
                        "detail": f"Cierre M5 ({c:.5f}) sobre 50% Equilibrium ({level:.5f})",
                    }
        elif setup_type == "volume_profile_poc":
            poc = getattr(setup, "poc_price", None) or getattr(setup, "key_level", None)
            if poc is not None:
                if position.side == "LONG" and c < poc:
                    return {
                        "should_close": True,
                        "reason": "institutional_idea_invalidated",
                        "quantity": position.quantity,
                        "detail": f"Cierre ({c:.5f}) bajo POC ({poc:.5f})",
                    }
                elif position.side == "SHORT" and c > poc:
                    return {
                        "should_close": True,
                        "reason": "institutional_idea_invalidated",
                        "quantity": position.quantity,
                        "detail": f"Cierre ({c:.5f}) sobre POC ({poc:.5f})",
                    }
        elif setup_type == "hammer_m5_fvg":
            fvg_bot = getattr(setup, "fvg_bottom", None) or getattr(setup, "zone_low", None)
            fvg_top = getattr(setup, "fvg_top", None) or getattr(setup, "zone_high", None)
            if position.side == "LONG" and fvg_bot and c < fvg_bot:
                return {
                    "should_close": True,
                    "reason": "institutional_idea_invalidated",
                    "quantity": position.quantity,
                    "detail": f"Cierre ({c:.5f}) perforó fondo FVG ({fvg_bot:.5f})",
                }
            elif position.side == "SHORT" and fvg_top and c > fvg_top:
                return {
                    "should_close": True,
                    "reason": "institutional_idea_invalidated",
                    "quantity": position.quantity,
                    "detail": f"Cierre ({c:.5f}) perforó techo FVG ({fvg_top:.5f})",
                }
        elif setup_type == "volume_imbalance":
            band_bot = getattr(setup, "imbalance_bottom", None) or getattr(setup, "zone_low", None)
            band_top = getattr(setup, "imbalance_top", None) or getattr(setup, "zone_high", None)
            if position.side == "LONG" and band_bot and c < band_bot:
                return {
                    "should_close": True,
                    "reason": "institutional_idea_invalidated",
                    "quantity": position.quantity,
                    "detail": f"Cierre ({c:.5f}) perforó base de desbalance ({band_bot:.5f})",
                }
            elif position.side == "SHORT" and band_top and c > band_top:
                return {
                    "should_close": True,
                    "reason": "institutional_idea_invalidated",
                    "quantity": position.quantity,
                    "detail": f"Cierre ({c:.5f}) perforó techo de desbalance ({band_top:.5f})",
                }

    # 3. Check explicit invalidation_price on position
    inv_price = getattr(position, "invalidation_price", None)
    if inv_price and float(inv_price) > 0:
        inv_price = float(inv_price)
        if position.side == "LONG" and price < inv_price:
            return {
                "should_close": True,
                "reason": "institutional_idea_invalidated",
                "quantity": position.quantity,
                "detail": f"Precio {price:.5f} perforó nivel de invalidación {inv_price:.5f}",
            }
        elif position.side == "SHORT" and price > inv_price:
            return {
                "should_close": True,
                "reason": "institutional_idea_invalidated",
                "quantity": position.quantity,
                "detail": f"Precio {price:.5f} perforó nivel de invalidación {inv_price:.5f}",
            }

    return {"should_close": False, "reason": "", "quantity": 0.0}


def _evaluate_position(
    position: Position,
    row: pd.Series,
    config: StrategyConfig,
    tracker: Any,
    setup: Any,
    *,
    short: bool,
    jpy_usd_rate: float = 0.0,
) -> dict[str, Any]:
    invalidation = evaluate_institutional_invalidation(position, row, config=config, tracker=tracker, setup=setup)
    if invalidation["should_close"]:
        return invalidation

    sign = -1 if short else 1
    prefix = "short_" if short else ""
    better = min if short else max

    def close(reason: str) -> dict[str, Any]:
        return {"should_close": True, "reason": reason, "quantity": position.quantity}

    if _unprotected_time_stop_due(position, config):
        return close(prefix + "time_stop_unprotected")

    previous_protection = (
        position.stop_loss_price, position.take_profit_price, position.trailing_stop_price,
        position.breakeven_armed, position.profit_lock_armed,
    )
    price = float(row["close"])
    entry = position.entry_price
    atr_val = float(row.get("atr_14", 0.0) or 0.0) if hasattr(row, "get") else 0.0
    breakeven_trigger = config.value_for_symbol(position.symbol, "breakeven_trigger_pct", config.breakeven_trigger_pct)
    trailing_activation = config.value_for_symbol(position.symbol, "trailing_activation_pct", config.trailing_activation_pct)
    trailing_distance = config.value_for_symbol(position.symbol, "trailing_distance_pct", config.trailing_distance_pct)
    take_profit = config.value_for_symbol(position.symbol, "take_profit_pct", config.take_profit_pct)
    if take_profit > 0 and position.take_profit_price <= 0:
        position.take_profit_price = entry * (1 + sign * take_profit)

    position.highest_price = better(position.highest_price or entry, price)
    _, profit_stagnated = _apply_small_profit_protection(position, row, config, position.highest_price, jpy_usd_rate=jpy_usd_rate)
    be_trigger_dist = max(entry * breakeven_trigger, atr_val * 1.2)
    initial_sl_dist = abs(entry - position.stop_loss_price) if position.stop_loss_price > 0 else 0.0
    if not position.breakeven_armed and initial_sl_dist > 0:
        be_r_min = 1.1
        be_trigger_dist = max(be_trigger_dist, be_r_min * initial_sl_dist)
    trail_act_dist = max(entry * trailing_activation, atr_val * 1.8)
    trail_dist = max(position.highest_price * trailing_distance, atr_val * 1.4)
    trailing_active = sign * (position.highest_price - entry) >= trail_act_dist
    if not position.breakeven_armed and not trailing_active:
        position.trailing_stop_price = 0.0

    base_be_offset = _breakeven_offset(position, row, config)
    be_profit_offset = max(base_be_offset, 0.25 * initial_sl_dist if initial_sl_dist > 0 else 0.0)
    breakeven_price = entry + sign * be_profit_offset
    if sign * (price - breakeven_price) <= 0:
        breakeven_price = entry + sign * base_be_offset
    if (
        not position.breakeven_armed
        and (position.ladder_step > 0 or sign * (price - entry) >= be_trigger_dist)
        and sign * (price - breakeven_price) > 0
    ):
        position.breakeven_armed = True
        position.stop_loss_price = better(position.stop_loss_price or breakeven_price, breakeven_price)
    elif position.ladder_step > 0 and not position.breakeven_armed:
        # Si ya cobró parcial pero MT5 aún no confirmó BE y el precio retrocedió cerca del entry,
        # forzar protección defensiva sin esperar nuevo impulso.
        position.stop_loss_price = better(position.stop_loss_price or entry, entry)

    if trailing_active:
        candidate = position.highest_price - sign * trail_dist
        position.trailing_stop_price = better(position.trailing_stop_price or candidate, candidate)
        position.stop_loss_price = better(position.stop_loss_price or candidate, position.trailing_stop_price)

    liquidation_buffer = position.liquidation_price * (1 + sign * config.pre_liquidation_buffer_pct)
    if position.liquidation_price > 0 and sign * (price - liquidation_buffer) <= 0:
        return close(prefix + "pre_liquidation_exit")

    if position.take_profit_price > 0 and sign * (price - position.take_profit_price) >= 0:
        return close("take_profit_target")

    stop = position.stop_loss_price
    trailing = position.trailing_stop_price
    if stop > 0 and sign * (price - stop) <= 0:
        if position.profit_lock_armed and (trailing == 0 or sign * (stop - trailing) > 0):
            return close(prefix + "profit_lock_giveback")
        if trailing > 0 and sign * (stop - trailing) >= 0:
            return close(prefix + "trailing_stop")
        return close(prefix + ("breakeven_stop" if position.breakeven_armed else "stop_loss_initial"))

    # Cierres parciales (take_profit_ladder) para asegurar 50% en ganancia parcial y dejar correr el resto en BE
    ladder = list(getattr(config, "take_profit_ladder", []) or [])
    if ladder and position.ladder_step < len(ladder) and position.quantity >= 0.02:
        step_cfg = ladder[position.ladder_step]
        if isinstance(step_cfg, dict):
            pct_target = float(step_cfg.get("target_pct", step_cfg.get("profit_pct", 0.0)) or 0.0)
            close_frac = float(step_cfg.get("close_ratio", step_cfg.get("close_fraction", 0.5)) or 0.5)
        else:
            pct_target = float(getattr(step_cfg, "target_pct", 0.0) or 0.0)
            close_frac = float(getattr(step_cfg, "close_ratio", 0.5) or 0.5)
        target_move = max(entry * pct_target, atr_val) if pct_target > 0 else 0.0
        if target_move > 0 and sign * (price - entry) >= target_move:
            partial_qty = round(position.quantity * close_frac, 4)
            if partial_qty >= 0.01 and (position.quantity - partial_qty) >= 0.01 - 1e-9:
                (
                    position.stop_loss_price, position.take_profit_price, position.trailing_stop_price,
                    position.breakeven_armed, position.profit_lock_armed,
                ) = previous_protection
                return {
                    "should_close": True,
                    "reason": f"{prefix}partial_tp_ladder_{position.ladder_step + 1}",
                    "quantity": partial_qty,
                    "partial_breakeven_price": better(position.stop_loss_price or breakeven_price, breakeven_price),
                }

    if profit_stagnated:
        return close(prefix + "profit_stagnation_exit")

    # Dejar correr la tendencia hasta que cambie la dirección (trailing stop / profit lock / estructura);
    # no cortar ganadoras por una sola mecha de agotamiento en M1.
    return {"should_close": False, "reason": "", "quantity": 0.0}


def evaluate_long_position(
    position: Position, row: pd.Series, config: StrategyConfig, tracker: Any = None, setup: Any = None,
    jpy_usd_rate: float = 0.0,
) -> dict[str, Any]:
    return _evaluate_position(position, row, config, tracker, setup, short=False, jpy_usd_rate=jpy_usd_rate)


def evaluate_short_position(
    position: Position, row: pd.Series, config: StrategyConfig, tracker: Any = None, setup: Any = None,
    jpy_usd_rate: float = 0.0,
) -> dict[str, Any]:
    return _evaluate_position(position, row, config, tracker, setup, short=True, jpy_usd_rate=jpy_usd_rate)
