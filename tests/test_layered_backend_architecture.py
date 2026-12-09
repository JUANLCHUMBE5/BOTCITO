"""Tests validating the new modular backend layers (DTOs, errors, repositories, providers)."""

from __future__ import annotations

import pytest
from unittest.mock import Mock

from backend.dtos.control import ControlRequestDTO, ControlResponseDTO
from backend.dtos.market import CandleDTO, TickerDTO
from backend.dtos.ai import SignalEvaluationDTO
from backend.errors.base import BrokerConnectionError, InsufficientMarginError, ValidationError
from backend.repositories.interfaces import IPositionRepository, ITradeRepository, IAuditRepository
from backend.repositories.storage_repositories import SqlitePositionRepository, SqliteTradeRepository, SqliteAuditRepository
from backend.providers.broker_provider import BrokerProvider
from backend.providers.notifier_provider import NotifierProvider


def test_control_dto_validation():
    # Valid pause request
    req = ControlRequestDTO(action="pause")
    assert req.action == "pause"

    # Profile requires profile field
    with pytest.raises(Exception):
        ControlRequestDTO(action="profile")

    valid_profile = ControlRequestDTO(action="profile", profile="conservador")
    assert valid_profile.profile == "conservador"


def test_market_dtos():
    candle = CandleDTO(time=1600000000, open=100.0, high=105.0, low=99.0, close=104.0, volume=150.0)
    assert candle.close == 104.0

    ticker = TickerDTO(symbol="XRPUSDT", bid=0.52, ask=0.5205, last=0.5202, spread=0.0005)
    assert ticker.symbol == "XRPUSDT"


def test_domain_errors():
    err = InsufficientMarginError()
    assert err.code == "INSUFFICIENT_MARGIN"

    conn_err = BrokerConnectionError("Connection lost")
    assert conn_err.code == "BROKER_CONNECTION_ERROR"


def test_storage_repositories_implement_interfaces():
    storage_mock = Mock()
    pos_repo = SqlitePositionRepository(storage_mock)
    trade_repo = SqliteTradeRepository(storage_mock)
    audit_repo = SqliteAuditRepository(storage_mock)

    assert isinstance(pos_repo, IPositionRepository)
    assert isinstance(trade_repo, ITradeRepository)
    assert isinstance(audit_repo, IAuditRepository)
