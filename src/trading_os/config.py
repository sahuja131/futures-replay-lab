from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from trading_os.domain import ContractSpec


@dataclass(frozen=True, slots=True)
class RiskSettings:
    daily_loss_limit: float
    max_order_quantity: int
    max_position_quantity: int
    max_orders_per_minute: int
    stale_after_seconds: int


@dataclass(frozen=True, slots=True)
class ExecutionSettings:
    slippage_ticks: int
    commission_per_contract_side: float
    max_fill_quantity_per_tick: int


@dataclass(frozen=True, slots=True)
class AppSettings:
    mode: str
    account_id: str
    allowed_account_ids: frozenset[str]
    starting_balance: float
    symbols: dict[str, ContractSpec]
    risk: RiskSettings
    execution: ExecutionSettings

    def __post_init__(self) -> None:
        if self.mode != "PAPER":
            raise ValueError("Trading OS is hard-locked to PAPER mode")
        if self.account_id not in self.allowed_account_ids:
            raise ValueError("configured account_id is not allow-listed")
        if self.starting_balance <= 0:
            raise ValueError("starting_balance must be positive")
        if not self.symbols:
            raise ValueError("at least one contract must be configured")


def _positive_number(raw: dict[str, Any], key: str) -> float:
    value = float(raw[key])
    if value <= 0:
        raise ValueError(f"{key} must be positive")
    return value


def load_settings(path: str | Path | None = None) -> AppSettings:
    config_path = Path(
        path
        or os.environ.get("TRADING_OS_CONFIG", "config/paper.json")
    ).resolve()
    raw = json.loads(config_path.read_text(encoding="utf-8"))

    symbols = {
        symbol: ContractSpec(
            symbol=symbol,
            tick_size=_positive_number(values, "tick_size"),
            tick_value=_positive_number(values, "tick_value"),
            point_value=_positive_number(values, "point_value"),
        )
        for symbol, values in raw["symbols"].items()
    }
    risk_raw = raw["risk"]
    execution_raw = raw["execution"]

    return AppSettings(
        mode=str(raw["mode"]).upper(),
        account_id=str(raw["account_id"]),
        allowed_account_ids=frozenset(map(str, raw["allowed_account_ids"])),
        starting_balance=_positive_number(raw, "starting_balance"),
        symbols=symbols,
        risk=RiskSettings(
            daily_loss_limit=_positive_number(
                risk_raw, "daily_loss_limit"
            ),
            max_order_quantity=int(
                _positive_number(risk_raw, "max_order_quantity")
            ),
            max_position_quantity=int(
                _positive_number(risk_raw, "max_position_quantity")
            ),
            max_orders_per_minute=int(
                _positive_number(risk_raw, "max_orders_per_minute")
            ),
            stale_after_seconds=int(
                _positive_number(risk_raw, "stale_after_seconds")
            ),
        ),
        execution=ExecutionSettings(
            slippage_ticks=int(execution_raw["slippage_ticks"]),
            commission_per_contract_side=float(
                execution_raw["commission_per_contract_side"]
            ),
            max_fill_quantity_per_tick=int(
                _positive_number(
                    execution_raw, "max_fill_quantity_per_tick"
                )
            ),
        ),
    )
