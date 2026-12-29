from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"

    @property
    def sign(self) -> int:
        return 1 if self is Side.BUY else -1


class OrderType(StrEnum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"


class OrderStatus(StrEnum):
    NEW = "NEW"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class DecisionCode(StrEnum):
    APPROVED = "APPROVED"
    ACCOUNT_NOT_ALLOWED = "ACCOUNT_NOT_ALLOWED"
    DUPLICATE_CLIENT_ORDER_ID = "DUPLICATE_CLIENT_ORDER_ID"
    INVALID_QUANTITY = "INVALID_QUANTITY"
    INVALID_ORDER_PRICE = "INVALID_ORDER_PRICE"
    SYMBOL_NOT_ALLOWED = "SYMBOL_NOT_ALLOWED"
    MARKET_DATA_MISSING = "MARKET_DATA_MISSING"
    MARKET_DATA_STALE = "MARKET_DATA_STALE"
    KILL_SWITCH_ACTIVE = "KILL_SWITCH_ACTIVE"
    DAILY_LOSS_LIMIT = "DAILY_LOSS_LIMIT"
    ORDER_QUANTITY_LIMIT = "ORDER_QUANTITY_LIMIT"
    POSITION_LIMIT = "POSITION_LIMIT"
    ORDER_RATE_LIMIT = "ORDER_RATE_LIMIT"
    INVALID_REDUCE_ONLY = "INVALID_REDUCE_ONLY"
    POSITION_REVERSAL_BLOCKED = "POSITION_REVERSAL_BLOCKED"


@dataclass(frozen=True, slots=True)
class ContractSpec:
    symbol: str
    tick_size: float
    tick_value: float
    point_value: float


@dataclass(frozen=True, slots=True)
class MarketTick:
    sequence: int
    timestamp: datetime
    symbol: str
    bid: float
    ask: float
    last: float

    def __post_init__(self) -> None:
        if self.sequence < 1:
            raise ValueError("sequence must be positive")
        if self.bid <= 0 or self.ask <= 0 or self.last <= 0:
            raise ValueError("prices must be positive")
        if self.bid > self.ask:
            raise ValueError("bid cannot be above ask")


@dataclass(frozen=True, slots=True)
class OrderIntent:
    client_order_id: str
    account_id: str
    strategy_id: str
    created_at: datetime
    symbol: str
    side: Side
    quantity: int
    order_type: OrderType
    limit_price: float | None = None
    stop_price: float | None = None
    reduce_only: bool = False


@dataclass(slots=True)
class Order:
    order_id: str
    client_order_id: str
    account_id: str
    strategy_id: str
    created_at: datetime
    symbol: str
    side: Side
    quantity: int
    remaining_quantity: int
    order_type: OrderType
    status: OrderStatus
    limit_price: float | None = None
    stop_price: float | None = None
    reduce_only: bool = False


@dataclass(frozen=True, slots=True)
class Fill:
    fill_id: str
    order_id: str
    timestamp: datetime
    symbol: str
    side: Side
    quantity: int
    price: float
    commission: float


@dataclass(frozen=True, slots=True)
class RiskDecision:
    timestamp: datetime
    client_order_id: str
    approved: bool
    code: DecisionCode
    reason: str


@dataclass(slots=True)
class Position:
    symbol: str
    quantity: int = 0
    average_price: float = 0.0


@dataclass(frozen=True, slots=True)
class AccountSnapshot:
    timestamp: datetime
    starting_balance: float
    equity: float
    realized_pnl: float
    unrealized_pnl: float
    commissions: float
    position_symbol: str | None
    position_quantity: int
    position_average_price: float
    open_orders: int


def jsonable(value: Any) -> Any:
    """Convert dataclass/enum/datetime values into JSON-safe primitives."""
    if hasattr(value, "__dataclass_fields__"):
        return {key: jsonable(item) for key, item in asdict(value).items()}
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    return value
