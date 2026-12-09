from backend.controllers.bot_controller import BotController


def test_controller_can_start_paused_and_resume():
    controller = BotController(initially_paused=True)

    assert controller.is_paused()
    controller.resume()
    assert not controller.is_paused()


def test_controller_caps_risk_at_one_percent_for_scaled_paper_plan():
    controller = BotController()

    assert controller.set_capital_fraction(0.10) == 0.01
    assert controller.get_capital_fraction() == 0.01
def test_demo_budget_can_exceed_one_percent_without_changing_real_limit():
    from backend.execution.execution import calculate_entry_risk_budget

    demo = BotController(trading_mode="demo")
    assert demo.set_capital_fraction(0.50) == 0.50
    budget = calculate_entry_risk_budget(
        free_balance=35.98,
        capital_fraction=demo.get_capital_fraction(),
        account_trade_cap=10.0,
        daily_loss_limit=30.0,
        daily_realized_pnl=0.0,
    )
    assert budget == 10.0
    assert BotController(trading_mode="real").set_capital_fraction(0.50) == 0.01
    assert BotController(trading_mode="paper").set_capital_fraction(0.50) == 0.01
