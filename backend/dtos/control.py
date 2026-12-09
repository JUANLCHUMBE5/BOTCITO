"""Data Transfer Objects for Bot Control operations."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field, model_validator


class ControlRequestDTO(BaseModel):
    action: Literal["pause", "resume", "force_close", "profile", "strategy_mode", "risk"]
    profile: Literal["conservador", "agresivo"] | None = None
    mode: Literal["scalper_smc", "adaptive_grid", "hybrid_auto", "conservative"] | None = None
    risk: float | None = Field(default=None, ge=0.001, le=0.10)

    @model_validator(mode="after")
    def validate_action_payload(self) -> "ControlRequestDTO":
        if self.action == "profile" and self.profile is None:
            raise ValueError("profile es obligatorio para esta acción")
        if self.action == "strategy_mode" and self.mode is None:
            raise ValueError("mode es obligatorio para esta acción")
        if self.action == "risk" and self.risk is None:
            raise ValueError("risk es obligatorio para esta acción")
        return self


class ControlResponseDTO(BaseModel):
    status: str
    action: str
    message: str | None = None
    data: dict[str, object] | None = None
