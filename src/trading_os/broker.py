from __future__ import annotations

from collections.abc import Iterable

from trading_os.config import AppSettings
from trading_os.contracts import round_to_tick
from trading_os.domain import (
    AccountSnapshot,
    Fill,
    MarketTick,
    Order,
    OrderIntent,
    OrderStatus,
    OrderType,
    Position,
    Side,
)


class SimulatedBroker:
    """Deterministic local execution model for free development."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.last_ticks: dict[str, MarketTick] = {}
        self.positions: dict[str, Position] = {
            symbol: Position(symbol=symbol) for symbol in settings.symbols
        }
        self.orders: dict[str, Order] = {}
        self._open_order_ids: list[str] = []
        self._order_counter = 0
        self._fill_counter = 0
        self._gross_realized_pnl = 0.0
        self._commissions = 0.0

    def reset(self) -> None:
        self.last_ticks.clear()
        self.positions = {
            symbol: Position(symbol=symbol)
            for symbol in self.settings.symbols
        }
        self.orders.clear()
        self._open_order_ids.clear()
        self._order_counter = 0
        self._fill_counter = 0
        self._gross_realized_pnl = 0.0
        self._commissions = 0.0

    def submit(self, intent: OrderIntent) -> Order:
        self._order_counter += 1
        order_id = f"ORD-{self._order_counter:06d}"
        order = Order(
            order_id=order_id,
            client_order_id=intent.client_order_id,
            account_id=intent.account_id,
            strategy_id=intent.strategy_id,
            created_at=intent.created_at,
            symbol=intent.symbol,
            side=intent.side,
            quantity=intent.quantity,
            remaining_quantity=intent.quantity,
            order_type=intent.order_type,
            status=OrderStatus.NEW,
            limit_price=intent.limit_price,
            stop_price=intent.stop_price,
            reduce_only=intent.reduce_only,
        )
        self.orders[order_id] = order
        self._open_order_ids.append(order_id)
        return order

    def on_tick(self, tick: MarketTick) -> list[Fill]:
        self.last_ticks[tick.symbol] = tick
        fills: list[Fill] = []
        for order_id in tuple(self._open_order_ids):
            order = self.orders[order_id]
            if order.symbol != tick.symbol:
                continue
            price = self._eligible_fill_price(order, tick)
            if price is None:
                continue
            fill_quantity = min(
                order.remaining_quantity,
                self.settings.execution.max_fill_quantity_per_tick,
            )
            fill = self._create_fill(
                order=order,
                tick=tick,
                quantity=fill_quantity,
                price=price,
            )
            fills.append(fill)
        return fills

    def cancel_all(self) -> list[Order]:
        cancelled: list[Order] = []
        for order_id in tuple(self._open_order_ids):
            order = self.orders[order_id]
            order.status = OrderStatus.CANCELLED
            self._open_order_ids.remove(order_id)
            cancelled.append(order)
        return cancelled

    def snapshot(self, timestamp=None) -> AccountSnapshot:
        if timestamp is None:
            timestamp = max(
                (tick.timestamp for tick in self.last_ticks.values()),
                default=None,
            )
        if timestamp is None:
            from datetime import UTC, datetime

            timestamp = datetime.now(UTC)

        unrealized = sum(
            self._unrealized_pnl(position)
            for position in self.positions.values()
        )
        net_realized = self._gross_realized_pnl - self._commissions
        active_positions = [
            position
            for position in self.positions.values()
            if position.quantity != 0
        ]
        position = active_positions[0] if active_positions else None
        equity = self.settings.starting_balance + net_realized + unrealized
        return AccountSnapshot(
            timestamp=timestamp,
            starting_balance=self.settings.starting_balance,
            equity=round(equity, 2),
            realized_pnl=round(net_realized, 2),
            unrealized_pnl=round(unrealized, 2),
            commissions=round(self._commissions, 2),
            position_symbol=position.symbol if position else None,
            position_quantity=position.quantity if position else 0,
            position_average_price=(
                round(position.average_price, 5) if position else 0.0
            ),
            open_orders=len(self._open_order_ids),
        )

    @property
    def open_orders(self) -> Iterable[Order]:
        return (self.orders[order_id] for order_id in self._open_order_ids)

    def _eligible_fill_price(
        self, order: Order, tick: MarketTick
    ) -> float | None:
        spec = self.settings.symbols[order.symbol]
        slip = self.settings.execution.slippage_ticks * spec.tick_size
        if order.order_type is OrderType.MARKET:
            raw = tick.ask + slip if order.side is Side.BUY else tick.bid - slip
            return round_to_tick(raw, spec)
        if order.order_type is OrderType.LIMIT:
            if order.side is Side.BUY and tick.ask <= float(order.limit_price):
                return round_to_tick(
                    min(tick.ask, float(order.limit_price)), spec
                )
            if order.side is Side.SELL and tick.bid >= float(order.limit_price):
                return round_to_tick(
                    max(tick.bid, float(order.limit_price)), spec
                )
            return None
        if order.order_type is OrderType.STOP:
            buy_triggered = (
                order.side is Side.BUY
                and tick.ask >= float(order.stop_price)
            )
            sell_triggered = (
                order.side is Side.SELL
                and tick.bid <= float(order.stop_price)
            )
            if buy_triggered:
                return round_to_tick(tick.ask + slip, spec)
            if sell_triggered:
                return round_to_tick(tick.bid - slip, spec)
        return None

    def _create_fill(
        self,
        order: Order,
        tick: MarketTick,
        quantity: int,
        price: float,
    ) -> Fill:
        self._fill_counter += 1
        commission = (
            self.settings.execution.commission_per_contract_side * quantity
        )
        fill = Fill(
            fill_id=f"FILL-{self._fill_counter:06d}",
            order_id=order.order_id,
            timestamp=tick.timestamp,
            symbol=order.symbol,
            side=order.side,
            quantity=quantity,
            price=price,
            commission=round(commission, 4),
        )
        order.remaining_quantity -= quantity
        if order.remaining_quantity == 0:
            order.status = OrderStatus.FILLED
            self._open_order_ids.remove(order.order_id)
        else:
            order.status = OrderStatus.PARTIALLY_FILLED
        self._commissions += commission
        self._apply_fill(fill)
        return fill

    def _apply_fill(self, fill: Fill) -> None:
        position = self.positions[fill.symbol]
        spec = self.settings.symbols[fill.symbol]
        old_quantity = position.quantity
        signed_fill = fill.side.sign * fill.quantity

        if old_quantity == 0 or old_quantity * signed_fill > 0:
            new_quantity = old_quantity + signed_fill
            weighted_notional = (
                abs(old_quantity) * position.average_price
                + fill.quantity * fill.price
            )
            position.quantity = new_quantity
            position.average_price = weighted_notional / abs(new_quantity)
            return

        closing_quantity = min(abs(old_quantity), fill.quantity)
        direction = 1 if old_quantity > 0 else -1
        self._gross_realized_pnl += (
            (fill.price - position.average_price)
            * direction
            * closing_quantity
            * spec.point_value
        )
        new_quantity = old_quantity + signed_fill
        position.quantity = new_quantity
        if new_quantity == 0:
            position.average_price = 0.0
        elif old_quantity * new_quantity > 0:
            pass
        else:
            position.average_price = fill.price

    def _unrealized_pnl(self, position: Position) -> float:
        if position.quantity == 0:
            return 0.0
        tick = self.last_ticks.get(position.symbol)
        if tick is None:
            return 0.0
        mark = tick.bid if position.quantity > 0 else tick.ask
        spec = self.settings.symbols[position.symbol]
        return (
            (mark - position.average_price)
            * (1 if position.quantity > 0 else -1)
            * abs(position.quantity)
            * spec.point_value
        )

