"""V3.0 Unified Feature Flags, Governance, and Runtime Execution Guards."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
from typing import Any, Mapping


class FeatureFlagError(ValueError):
    """Raised when V3 feature flag configuration or transition is invalid."""


class ComponentMode(str, Enum):
    """Execution and isolation modes for BOTXRP V3.0 components."""

    DISABLED = "DISABLED"
    PASSIVE = "PASSIVE"
    LOG_ONLY = "LOG_ONLY"
    SHADOW = "SHADOW"
    ACTIVE = "ACTIVE"
    OFFLINE = "OFFLINE"
    SIMULATION = "SIMULATION"


@dataclass(frozen=True)
class ComponentCapability:
    """Static capability and allowed-mode policy for a V3 component."""

    name: str
    can_execute_orders: bool = False
    can_modify_positions: bool = False
    allowed_modes: frozenset[ComponentMode] = frozenset(ComponentMode)
    requires_explicit_auth_for_active: bool = False


COMPONENT_CAPABILITIES: dict[str, ComponentCapability] = {
    "champion_zbr": ComponentCapability(
        name="champion_zbr",
        can_execute_orders=True,
        can_modify_positions=True,
        allowed_modes=frozenset({ComponentMode.DISABLED, ComponentMode.SHADOW, ComponentMode.ACTIVE}),
    ),
    "market_intelligence": ComponentCapability(
        name="market_intelligence",
        can_execute_orders=False,
        can_modify_positions=False,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.PASSIVE, ComponentMode.LOG_ONLY, ComponentMode.ACTIVE}
        ),
    ),
    "monitoring_dashboard": ComponentCapability(
        name="monitoring_dashboard",
        can_execute_orders=False,
        can_modify_positions=False,
        allowed_modes=frozenset({ComponentMode.DISABLED, ComponentMode.PASSIVE, ComponentMode.ACTIVE}),
    ),
    "adaptive_router": ComponentCapability(
        name="adaptive_router",
        can_execute_orders=False,
        can_modify_positions=False,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.LOG_ONLY, ComponentMode.SHADOW, ComponentMode.ACTIVE}
        ),
    ),
    "trend_following": ComponentCapability(
        name="trend_following",
        can_execute_orders=True,
        can_modify_positions=True,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.SHADOW, ComponentMode.SIMULATION, ComponentMode.ACTIVE}
        ),
    ),
    "momentum_breakout": ComponentCapability(
        name="momentum_breakout",
        can_execute_orders=True,
        can_modify_positions=True,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.SHADOW, ComponentMode.SIMULATION, ComponentMode.ACTIVE}
        ),
    ),
    "trend_reversal": ComponentCapability(
        name="trend_reversal",
        can_execute_orders=True,
        can_modify_positions=True,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.SHADOW, ComponentMode.SIMULATION, ComponentMode.ACTIVE}
        ),
    ),
    "scalping": ComponentCapability(
        name="scalping",
        can_execute_orders=True,
        can_modify_positions=True,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.SHADOW, ComponentMode.SIMULATION, ComponentMode.ACTIVE}
        ),
    ),
    "smc_ict": ComponentCapability(
        name="smc_ict",
        can_execute_orders=True,
        can_modify_positions=True,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.SHADOW, ComponentMode.SIMULATION, ComponentMode.ACTIVE}
        ),
    ),
    "adaptive_capital_manager": ComponentCapability(
        name="adaptive_capital_manager",
        can_execute_orders=False,
        can_modify_positions=False,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.LOG_ONLY, ComponentMode.SHADOW, ComponentMode.ACTIVE}
        ),
    ),
    "portfolio_profit_p7": ComponentCapability(
        name="portfolio_profit_p7",
        can_execute_orders=False,
        can_modify_positions=True,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.LOG_ONLY, ComponentMode.SHADOW, ComponentMode.ACTIVE}
        ),
    ),
    "rag_experience": ComponentCapability(
        name="rag_experience",
        can_execute_orders=False,
        can_modify_positions=False,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.PASSIVE, ComponentMode.LOG_ONLY, ComponentMode.OFFLINE}
        ),
    ),
    "knowledge_base": ComponentCapability(
        name="knowledge_base",
        can_execute_orders=False,
        can_modify_positions=False,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.PASSIVE, ComponentMode.LOG_ONLY, ComponentMode.OFFLINE}
        ),
    ),
    "ml_filter": ComponentCapability(
        name="ml_filter",
        can_execute_orders=False,
        can_modify_positions=False,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.PASSIVE, ComponentMode.LOG_ONLY, ComponentMode.OFFLINE}
        ),
    ),
    "continuous_learning": ComponentCapability(
        name="continuous_learning",
        can_execute_orders=False,
        can_modify_positions=False,
        allowed_modes=frozenset({ComponentMode.DISABLED, ComponentMode.OFFLINE, ComponentMode.PASSIVE}),
    ),
    "capital_scaling": ComponentCapability(
        name="capital_scaling",
        can_execute_orders=False,
        can_modify_positions=False,
        allowed_modes=frozenset(
            {ComponentMode.DISABLED, ComponentMode.SIMULATION, ComponentMode.LOG_ONLY}
        ),
    ),
    "real_trading": ComponentCapability(
        name="real_trading",
        can_execute_orders=True,
        can_modify_positions=True,
        allowed_modes=frozenset({ComponentMode.DISABLED, ComponentMode.ACTIVE}),
        requires_explicit_auth_for_active=True,
    ),
}


DEFAULT_V3_COMPONENT_MODES: dict[str, ComponentMode] = {
    "champion_zbr": ComponentMode.ACTIVE,
    "market_intelligence": ComponentMode.ACTIVE,
    "monitoring_dashboard": ComponentMode.ACTIVE,
    "adaptive_router": ComponentMode.SHADOW,
    "trend_following": ComponentMode.SHADOW,
    "momentum_breakout": ComponentMode.SHADOW,
    "trend_reversal": ComponentMode.SHADOW,
    "scalping": ComponentMode.SHADOW,
    "smc_ict": ComponentMode.SHADOW,
    "adaptive_capital_manager": ComponentMode.SHADOW,
    "portfolio_profit_p7": ComponentMode.LOG_ONLY,
    "rag_experience": ComponentMode.PASSIVE,
    "knowledge_base": ComponentMode.PASSIVE,
    "ml_filter": ComponentMode.PASSIVE,
    "continuous_learning": ComponentMode.OFFLINE,
    "capital_scaling": ComponentMode.SIMULATION,
    "real_trading": ComponentMode.DISABLED,
}


@dataclass(frozen=True)
class FlagChangeEvent:
    """Immutable audit record for any feature flag mode transition."""

    timestamp_utc: str
    component: str
    old_mode: ComponentMode
    new_mode: ComponentMode
    actor: str
    reason: str
    config_hash_before: str
    config_hash_after: str


def _coerce_mode(value: ComponentMode | str) -> ComponentMode:
    if isinstance(value, ComponentMode):
        return value
    if isinstance(value, str):
        try:
            return ComponentMode(value.strip().upper())
        except ValueError as exc:
            raise FeatureFlagError(f"Invalid ComponentMode: {value!r}") from exc
    raise FeatureFlagError(f"Invalid ComponentMode type: {type(value).__name__}")


@dataclass
class V3FeatureFlags:
    """Strictly validated V3.0 feature flag registry with Demo/Real isolation."""

    components: dict[str, ComponentMode] = field(
        default_factory=lambda: dict(DEFAULT_V3_COMPONENT_MODES)
    )
    version: str = "3.0.0"
    trading_mode: str = "demo"
    real_trading_authorized: bool = False
    real_trading_authorized_by: str = ""
    auto_promotion_enabled: bool = False
    audit_log: list[FlagChangeEvent] = field(default_factory=list)
    fallback_used: bool = False
    validation_errors: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        normalized: dict[str, ComponentMode] = {}
        for name, mode in self.components.items():
            normalized[str(name)] = _coerce_mode(mode)
        self.components = normalized
        self.trading_mode = str(self.trading_mode).strip().lower()
        self.validate()

    def validate(self) -> None:
        """Validate invariants, allowed modes, Demo/Real boundary, and fixed flags."""
        if not self.version or not isinstance(self.version, str):
            raise FeatureFlagError("version must be a non-empty string")

        if self.auto_promotion_enabled is not False:
            raise FeatureFlagError(
                "auto_promotion_enabled is permanently fixed to False in V3.0"
            )

        if self.trading_mode not in {"demo", "real"}:
            raise FeatureFlagError(
                f"Invalid trading_mode {self.trading_mode!r}; expected 'demo' or 'real'"
            )

        missing = set(DEFAULT_V3_COMPONENT_MODES) - set(self.components)
        if missing:
            raise FeatureFlagError(f"Missing required components: {sorted(missing)}")

        unknown = set(self.components) - set(COMPONENT_CAPABILITIES)
        if unknown:
            raise FeatureFlagError(f"Unknown components: {sorted(unknown)}")

        for name, mode in self.components.items():
            cap = COMPONENT_CAPABILITIES[name]
            if mode not in cap.allowed_modes:
                raise FeatureFlagError(
                    f"Mode {mode.value} is not allowed for component {name!r}"
                )

        real_mode = self.components["real_trading"]
        if real_mode != ComponentMode.DISABLED:
            if not self.real_trading_authorized or not self.real_trading_authorized_by.strip():
                raise FeatureFlagError(
                    "real_trading cannot be enabled without explicit authorization"
                )
            if self.trading_mode != "real":
                raise FeatureFlagError(
                    "real_trading cannot be ACTIVE while trading_mode is 'demo'"
                )

        if self.trading_mode == "real" and not self.real_trading_authorized:
            raise FeatureFlagError(
                "trading_mode='real' requires explicit real_trading_authorized=True"
            )

    @property
    def config_hash(self) -> str:
        """Deterministic SHA-256 digest of the effective flag configuration."""
        payload = {
            "version": self.version,
            "trading_mode": self.trading_mode,
            "real_trading_authorized": self.real_trading_authorized,
            "auto_promotion_enabled": self.auto_promotion_enabled,
            "components": {
                k: self.components[k].value for k in sorted(self.components)
            },
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def get_mode(self, component: str) -> ComponentMode:
        if component not in self.components:
            raise FeatureFlagError(f"Unknown component: {component!r}")
        return self.components[component]

    def is_active(self, component: str) -> bool:
        """Return True iff the component is currently in ComponentMode.ACTIVE."""
        return self.get_mode(component) == ComponentMode.ACTIVE

    def can_execute_orders(self, component: str) -> bool:
        """Runtime guard: True only if component is ACTIVE, trade-capable, and env-authorized."""
        mode = self.get_mode(component)
        if mode != ComponentMode.ACTIVE:
            return False
        cap = COMPONENT_CAPABILITIES[component]
        if not cap.can_execute_orders:
            return False
        if self.trading_mode == "real":
            return (
                self.real_trading_authorized
                and bool(self.real_trading_authorized_by.strip())
                and self.components["real_trading"] == ComponentMode.ACTIVE
            )
        return True

    def can_modify_positions(self, component: str) -> bool:
        """Runtime guard: True only if component is ACTIVE and position-modification capable."""
        mode = self.get_mode(component)
        if mode != ComponentMode.ACTIVE:
            return False
        cap = COMPONENT_CAPABILITIES[component]
        if not cap.can_modify_positions:
            return False
        if self.trading_mode == "real":
            return (
                self.real_trading_authorized
                and bool(self.real_trading_authorized_by.strip())
                and self.components["real_trading"] == ComponentMode.ACTIVE
            )
        return True

    def set_mode(
        self,
        component: str,
        new_mode: ComponentMode | str,
        *,
        actor: str = "system",
        reason: str = "",
        explicit_real_auth: bool = False,
    ) -> FlagChangeEvent:
        """Transition a component mode with validation and audit logging."""
        if component not in self.components:
            raise FeatureFlagError(f"Unknown component: {component!r}")
        if not reason.strip():
            raise FeatureFlagError("A non-empty reason is required for flag changes")

        target_mode = _coerce_mode(new_mode)
        cap = COMPONENT_CAPABILITIES[component]
        if target_mode not in cap.allowed_modes:
            raise FeatureFlagError(
                f"Mode {target_mode.value} is not allowed for component {component!r}"
            )

        if component == "real_trading" and target_mode != ComponentMode.DISABLED:
            if not explicit_real_auth or not self.real_trading_authorized or self.trading_mode != "real":
                raise FeatureFlagError(
                    "Enabling real_trading requires explicit_real_auth=True, "
                    "real_trading_authorized=True, and trading_mode='real'"
                )

        old_mode = self.components[component]
        hash_before = self.config_hash
        self.components[component] = target_mode
        try:
            self.validate()
        except Exception:
            self.components[component] = old_mode
            raise

        event = FlagChangeEvent(
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
            component=component,
            old_mode=old_mode,
            new_mode=target_mode,
            actor=actor,
            reason=reason,
            config_hash_before=hash_before,
            config_hash_after=self.config_hash,
        )
        self.audit_log.append(event)
        return event

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "trading_mode": self.trading_mode,
            "real_trading_authorized": self.real_trading_authorized,
            "real_trading_authorized_by": self.real_trading_authorized_by,
            "auto_promotion_enabled": self.auto_promotion_enabled,
            "config_hash": self.config_hash,
            "fallback_used": self.fallback_used,
            "validation_errors": list(self.validation_errors),
            "components": {k: v.value for k, v in sorted(self.components.items())},
        }

    @classmethod
    def from_dict(
        cls,
        payload: Mapping[str, Any],
        *,
        fail_safe: bool = True,
    ) -> "V3FeatureFlags":
        """Load flags from a mapping; in fail_safe mode returns safe Demo defaults on error."""
        try:
            raw_components = payload.get("components")
            if not isinstance(raw_components, Mapping):
                raise FeatureFlagError("'components' must be a mapping")
            raw_auth = payload.get("real_trading_authorized", False)
            if not isinstance(raw_auth, bool):
                raise FeatureFlagError("real_trading_authorized must be a strict boolean")
            raw_auto = payload.get("auto_promotion_enabled", False)
            if not isinstance(raw_auto, bool):
                raise FeatureFlagError("auto_promotion_enabled must be a strict boolean")
            return cls(
                components=dict(raw_components),
                version=str(payload.get("version", "3.0.0")),
                trading_mode=str(payload.get("trading_mode", "demo")),
                real_trading_authorized=raw_auth,
                real_trading_authorized_by=str(payload.get("real_trading_authorized_by", "")),
                auto_promotion_enabled=raw_auto,
            )
        except Exception as exc:
            if not fail_safe:
                raise
            safe = cls(
                components=dict(DEFAULT_V3_COMPONENT_MODES),
                version="3.0.0",
                trading_mode="demo",
                real_trading_authorized=False,
                real_trading_authorized_by="",
                auto_promotion_enabled=False,
            )
            safe.fallback_used = True
            safe.validation_errors = (str(exc),)
            return safe
