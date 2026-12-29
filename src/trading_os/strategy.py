from __future__ import annotations

from typing import Protocol

from trading_os.domain import (
    AccountSnapshot,
    MarketTick,
    OrderIntent,
    OrderType,
    Side,
)


class Strategy(Protocol):
    strategy_id: str

    def reset(self) -> None: ...

    def on_tick(
        self, tick: MarketTick, account: AccountSnapshot
    ) -> list[OrderIntent]: ...


class ScriptedSmokeStrategy:
    """
    Test-only order script.

    This is deliberately not a trading strategy and has no research claim. It
    exists only to exercise entry, fill, position, exit, P&L, and audit paths.
    """

    strategy_id = "SMOKE-TEST-ONLY"

    def __init__(self, account_id: str) -> None:
        self.account_id = account_id
        self._entry_sent = False
        self._exit_sent = False

    def reset(self) -> None:
        self._entry_sent = False
        self._exit_sent = False

    def on_tick(
        self, tick: MarketTick, account: AccountSnapshot
    ) -> list[OrderIntent]:
        if tick.sequence == 3 and not self._entry_sent:
            self._entry_sent = True
            return [
                OrderIntent(
                    client_order_id="SMOKE-ENTRY-0001",
                    account_id=self.account_id,
                    strategy_id=self.strategy_id,
                    created_at=tick.timestamp,
                    symbol=tick.symbol,
                    side=Side.BUY,
                    quantity=1,
                    order_type=OrderType.MARKET,
                )
            ]
        if (
            tick.sequence == 8
            and account.position_quantity > 0
            and not self._exit_sent
        ):
            self._exit_sent = True
            return [
                OrderIntent(
                    client_order_id="SMOKE-EXIT-0001",
                    account_id=self.account_id,
                    strategy_id=self.strategy_id,
                    created_at=tick.timestamp,
                    symbol=tick.symbol,
                    side=Side.SELL,
                    quantity=1,
                    order_type=OrderType.MARKET,
                    reduce_only=True,
                )
            ]
        return []

