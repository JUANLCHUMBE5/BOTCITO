from __future__ import annotations

from typing import Any
from backend.storage.models import Position


def display_currency_value(
    usdt_value: float,
    display_currency: str = "S/",
    rate: float = 3.8,
) -> str:
    """Formatea un monto en USDT y su equivalente en moneda local (ej. Soles)."""
    if rate <= 0:
        return f"{usdt_value:.4f} USDT"
    return f"{usdt_value:.4f} USDT (~{display_currency} {usdt_value * rate:.2f})"


def build_scalp_reference_lines(
    notional_usdt: float,
    leverage: float,
    exchange_leverage: int,
    target_display: float,
    display_currency: str,
    rate: float,
    maintenance_margin_pct: float,
) -> list[str]:
    """Genera líneas de referencia de movimiento y metas de beneficio."""
    lines = [
        "Motor: `futures scalping 5m/10s LONG+SHORT`",
        f"Apalancamiento exchange: `x{exchange_leverage}` | efectivo bot: `x{leverage:.1f}`",
    ]
    if notional_usdt <= 0:
        return lines

    one_percent_pnl = notional_usdt * 0.01
    lines.append(
        f"Movimiento 1% precio ~= `{display_currency_value(one_percent_pnl, display_currency, rate)}` antes de fees"
    )

    if target_display > 0 and rate > 0:
        target_usdt = target_display / rate
        move_needed_pct = (target_usdt / notional_usdt) * 100
        lines.append(
            f"Para ~{display_currency} {target_display:.2f}: necesita ~`{move_needed_pct:.2f}%` a favor"
        )

    if leverage >= 50:
        approx_liq_move_pct = max(0.0, ((1 / leverage) - maintenance_margin_pct) * 100)
        lines.append(
            f"Riesgo x{leverage:.0f}: liquidación aprox si va ~`{approx_liq_move_pct:.2f}%` en contra"
        )
    return lines


def format_fuegos(grade: int) -> str:
    """Genera representación visual de la calidad de zona."""
    if grade <= 0:
        return ""
    return f" ({grade} {'🔥' * grade})"


def build_status_lines(
    account_name: str,
    trading_mode: str,
    symbol: str,
    market_type: str,
    margin_mode: str,
    exchange_leverage: int,
    snapshot: dict[str, Any],
    position: Position | None,
    position_metrics: tuple[float, float, float, float, float],
    state_balance_usdt: float,
    state_xrp_balance: float,
    trade_amount_usdt: float,
    profile: str,
    capital_fraction: float,
    history_weight: float,
    post_profit_active: bool,
    post_profit_remaining: float,
    post_loss_active: bool,
    post_loss_remaining: float,
    is_paused: bool,
    display_currency: str = "S/",
    rate: float = 3.8,
) -> list[str]:
    """Construye las líneas de texto para el reporte /status de Telegram y logs."""
    if not snapshot:
        return [
            "🤖 Estado instantáneo",
            f"👤 Cuenta: `{account_name}`",
            "⚠️ Estado: `sin snapshot todavía`",
        ]

    margin_used, cost_usdt, current_notional, unrealized_pnl, unrealized_pct = position_metrics
    if snapshot.get("position_qty", 0.0) > 0 and position is not None:
        side_emoji = "🟢 LONG" if position.side == "LONG" else "🔴 SHORT"
        position_text = (
            f"{side_emoji} abierta | lev `x{position.leverage:.1f}` | qty `{snapshot['position_qty']:.6f}` | "
            f"entrada `{snapshot['position_entry']:.5f}` | margen `{display_currency_value(margin_used, display_currency, rate)}` | "
            f"nocional `{display_currency_value(current_notional, display_currency, rate)}` | PnL flotante `{display_currency_value(unrealized_pnl, display_currency, rate)}` ({unrealized_pct:.2f}%)"
        )
    else:
        position_text = "sin posición abierta"

    planned_notional = trade_amount_usdt * exchange_leverage
    base_asset = symbol.split("/")[0] if "/" in symbol else symbol.replace("USDm", "")

    long_grade = int(snapshot.get("zone_long_grade", 0))
    short_grade = int(snapshot.get("zone_short_grade", 0))

    return [
        "📊 Estado instantáneo",
        f"👤 Cuenta: `{account_name}`",
        f"⚙️ Modo: `{trading_mode}`",
        f"🪙 Par: `{symbol}`",
        f"🏗️ Mercado: `{market_type}` | Margen: `{margin_mode}` | Lev exchange: `x{exchange_leverage}`",
        f"🏷️ Precio: `{float(snapshot.get('price', 0.0)):.5f}`",
        f"📊 RSI: `{float(snapshot.get('rsi', 50.0)):.2f}` | MACD: `{float(snapshot.get('macd', 0.0)):.5f}`",
        f"🔊 Vol ratio: `{float(snapshot.get('volume_ratio', 1.0)):.2f}` | ATR %: `{float(snapshot.get('atr_pct', 0.0)):.4f}`",
        f"🔄 Régimen: `{snapshot.get('market_regime', 'desconocido')}` | Riesgo mercado: `{snapshot.get('risk_state', 'normal')}`",
        f"⏱️ Alineación: 15m `{snapshot.get('trend_15m_aligned', 'False')}` | 1h `{snapshot.get('trend_1h_aligned', 'False')}`",
        f"⏰ Sesión: `{snapshot.get('session_direction', 'NEUTRAL')}` | cont `{float(snapshot.get('session_continuation_probability', 50.0)):.0f}%`",
        f"🟢 Zona LONG: `{float(snapshot.get('zone_long_probability', 0.0)):.0f}%`{format_fuegos(long_grade)} | liquidez `{float(snapshot.get('next_long_liquidity', 0.0)):.5f}`",
        f"🔴 Zona SHORT: `{float(snapshot.get('zone_short_probability', 0.0)):.0f}%`{format_fuegos(short_grade)} | liquidez `{float(snapshot.get('next_short_liquidity', 0.0)):.5f}`",
        f"💰 USDT libre: `{display_currency_value(state_balance_usdt, display_currency, rate)}`",
        f"🪙 Balance {base_asset}: `{state_xrp_balance:.6f}`",
        f"📈 Equity: `{display_currency_value(float(snapshot.get('equity', 0.0)), display_currency, rate)}`",
        f"🎯 Plan entrada: margen `{display_currency_value(trade_amount_usdt, display_currency, rate)}` | nocional `{display_currency_value(planned_notional, display_currency, rate)}`",
        f"👤 Perfil: `{profile}` | Riesgo: `{capital_fraction * 100:.1f}%`",
        f"💼 Posición: {position_text}",
        f"⏳ Cooldown: Ganancia={post_profit_active} ({post_profit_remaining:.1f}m) | Pérdida={post_loss_active} ({post_loss_remaining:.1f}m)",
        f"⏸️ Bot pausado: `{is_paused}`",
    ]


def build_pnl_lines(
    account_name: str,
    trades: list[dict[str, Any]],
    display_currency: str = "S/",
    rate: float = 3.8,
) -> list[str]:
    """Construye las líneas para el comando /pnl."""
    if not trades:
        return [
            f"PnL del día — `{account_name}`",
            "Sin operaciones registradas hoy.",
        ]
    wins = [t for t in trades if float(t["pnl"]) > 0]
    losses = [t for t in trades if float(t["pnl"]) <= 0]
    total_pnl = sum(float(t["pnl"]) for t in trades)
    best = max(trades, key=lambda t: float(t["pnl"]))
    worst = min(trades, key=lambda t: float(t["pnl"]))
    trade_lines = []
    for t in trades[-8:]:
        emoji = "✅" if float(t["pnl"]) > 0 else "❌"
        trade_lines.append(
            f"{emoji} `{t['side']}` {t['reason']} → `{display_currency_value(float(t['pnl']), display_currency, rate)}`"
        )
    return [
        f"📊 PnL del día — `{account_name}`",
        f"Operaciones: `{len(trades)}` | Ganadoras: `{len(wins)}` | Perdedoras: `{len(losses)}`",
        f"Win rate: `{len(wins)/len(trades)*100:.0f}%`",
        f"PnL total: `{display_currency_value(total_pnl, display_currency, rate)}`",
        f"Mejor trade: `{display_currency_value(float(best['pnl']), display_currency, rate)}` ({best['reason']})",
        f"Peor trade: `{display_currency_value(float(worst['pnl']), display_currency, rate)}` ({worst['reason']})",
        "— Últimas operaciones —",
        *trade_lines,
    ]
