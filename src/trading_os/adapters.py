from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from trading_os.broker import SimulatedBroker
from trading_os.domain import (
    AccountSnapshot,
    Fill,
    MarketTick,
    Order,
    OrderIntent,
)


@dataclass(frozen=True, slots=True)
class AdapterAccount:
    account_id: str
    display_name: str
    simulated: bool
    active: bool


class ExecutionAdapter(Protocol):
    name: str

    def list_accounts(self) -> list[AdapterAccount]: ...

    def reset(self) -> None: ...

    def on_market_tick(self, tick: MarketTick) -> list[Fill]: ...

    def account_snapshot(self, timestamp=None) -> AccountSnapshot: ...

    def submit_order(self, intent: OrderIntent) -> Order: ...

    def get_order(self, order_id: str) -> Order: ...

    def list_open_orders(self) -> list[Order]: ...

    def cancel_all(self) -> list[Order]: ...


class LocalProjectXMockAdapter:
    """
    Offline boundary shaped for later ProjectX replacement.

    It exposes account discovery and order operations without containing any
    network client, API URL, or credential path. Real routing is impossible.
    """

    name = "PROJECTX_LOCAL_MOCK"

    def __init__(
        self, broker: SimulatedBroker, allowed_account_id: str
    ) -> None:
        self._broker = broker
        self._allowed_account_id = allowed_account_id

    def list_accounts(self) -> list[AdapterAccount]:
        return [
            AdapterAccount(
                account_id=self._allowed_account_id,
                display_name="Local Topstep-style Practice",
                simulated=True,
                active=True,
            )
        ]

    def reset(self) -> None:
        self._broker.reset()

    def on_market_tick(self, tick: MarketTick) -> list[Fill]:
        return self._broker.on_tick(tick)

    def account_snapshot(self, timestamp=None) -> AccountSnapshot:
        return self._broker.snapshot(timestamp)

    def submit_order(self, intent: OrderIntent) -> Order:
        if intent.account_id != self._allowed_account_id:
            raise PermissionError("Mock adapter account hard-lock rejected order")
        return self._broker.submit(intent)

    def get_order(self, order_id: str) -> Order:
        return self._broker.orders[order_id]

    def list_open_orders(self) -> list[Order]:
        return list(self._broker.open_orders)

    def cancel_all(self) -> list[Order]:
        return self._broker.cancel_all()
