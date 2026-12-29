from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta

from trading_os.config import AppSettings
from trading_os.contracts import price_is_on_tick
from trading_os.domain import (
    AccountSnapshot,
    DecisionCode,
    MarketTick,
    Order,
    OrderIntent,
    OrderType,
    RiskDecision,
)


class RiskEngine:
    """Central pre-trade gate. Strategies never bypass this object."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.kill_switch_active = False
        self._seen_client_order_ids: set[str] = set()
        self._order_attempts: deque[datetime] = deque()

    def reset(self) -> None:
        self.kill_switch_active = False
        self._seen_client_order_ids.clear()
        self._order_attempts.clear()

    def set_kill_switch(self, active: bool) -> None:
        self.kill_switch_active = active

    def evaluate(
        self,
        intent: OrderIntent,
        last_tick: MarketTick | None,
        account: AccountSnapshot,
        open_orders: tuple[Order, ...] = (),
    ) -> RiskDecision:
        decision = self._evaluate(
            intent, last_tick, account, open_orders
        )
        self._seen_client_order_ids.add(intent.client_order_id)
        self._record_attempt(intent.created_at)
        return decision

    def _evaluate(
        self,
        intent: OrderIntent,
        last_tick: MarketTick | None,
        account: AccountSnapshot,
        open_orders: tuple[Order, ...],
    ) -> RiskDecision:
        reject = lambda code, reason: RiskDecision(
            timestamp=intent.created_at,
            client_order_id=intent.client_order_id,
            approved=False,
            code=code,
            reason=reason,
        )

        if intent.account_id not in self.settings.allowed_account_ids:
            return reject(
                DecisionCode.ACCOUNT_NOT_ALLOWED,
                "Order account is not on the paper-account allow-list.",
            )
        if intent.client_order_id in self._seen_client_order_ids:
            return reject(
                DecisionCode.DUPLICATE_CLIENT_ORDER_ID,
                "client_order_id has already been evaluated.",
            )
        if not isinstance(intent.quantity, int) or intent.quantity <= 0:
            return reject(
                DecisionCode.INVALID_QUANTITY,
                "Quantity must be a positive whole number.",
            )
        if intent.symbol not in self.settings.symbols:
            return reject(
                DecisionCode.SYMBOL_NOT_ALLOWED,
                "Symbol is not enabled in the current paper profile.",
            )
        if intent.quantity > self.settings.risk.max_order_quantity:
            return reject(
                DecisionCode.ORDER_QUANTITY_LIMIT,
                "Order quantity exceeds the configured safety limit.",
            )
        if last_tick is None or last_tick.symbol != intent.symbol:
            return reject(
                DecisionCode.MARKET_DATA_MISSING,
                "No current market tick exists for this symbol.",
            )
        data_age = (intent.created_at - last_tick.timestamp).total_seconds()
        if data_age > self.settings.risk.stale_after_seconds:
            return reject(
                DecisionCode.MARKET_DATA_STALE,
                f"Market data is {data_age:.1f}s old.",
            )

        spec = self.settings.symbols[intent.symbol]
        if intent.order_type is OrderType.LIMIT:
            if (
                intent.limit_price is None
                or intent.limit_price <= 0
                or not price_is_on_tick(intent.limit_price, spec)
            ):
                return reject(
                    DecisionCode.INVALID_ORDER_PRICE,
                    "Limit price is missing, non-positive, or off tick.",
                )
        if intent.order_type is OrderType.STOP:
            if (
                intent.stop_price is None
                or intent.stop_price <= 0
                or not price_is_on_tick(intent.stop_price, spec)
            ):
                return reject(
                    DecisionCode.INVALID_ORDER_PRICE,
                    "Stop price is missing, non-positive, or off tick.",
                )

        current_quantity = account.position_quantity

        if intent.reduce_only:
            reduces_long = current_quantity > 0 and intent.side.sign < 0
            reduces_short = current_quantity < 0 and intent.side.sign > 0
            already_reserved_exit = sum(
                order.remaining_quantity
                for order in open_orders
                if order.symbol == intent.symbol
                and order.reduce_only
                and order.side is intent.side
            )
            available_to_reduce = max(
                0, abs(current_quantity) - already_reserved_exit
            )
            if (
                current_quantity == 0
                or not (reduces_long or reduces_short)
                or intent.quantity > available_to_reduce
            ):
                return reject(
                    DecisionCode.INVALID_REDUCE_ONLY,
                    "Reduce-only order would open, increase, or reverse risk.",
                )
        else:
            pending_entries = [
                order
                for order in open_orders
                if order.symbol == intent.symbol and not order.reduce_only
            ]
            pending_signed_quantity = sum(
                order.side.sign * order.remaining_quantity
                for order in pending_entries
            )
            effective_quantity = current_quantity + pending_signed_quantity
            if effective_quantity and (
                effective_quantity * intent.side.sign < 0
            ):
                return reject(
                    DecisionCode.POSITION_REVERSAL_BLOCKED,
                    "Opposing entry is blocked while exposure exists or is pending.",
                )
            projected_quantity = (
                effective_quantity + intent.side.sign * intent.quantity
            )
            if self.kill_switch_active:
                return reject(
                    DecisionCode.KILL_SWITCH_ACTIVE,
                    "Kill switch blocks new exposure.",
                )
            net_pnl = account.realized_pnl + account.unrealized_pnl
            if net_pnl <= -self.settings.risk.daily_loss_limit:
                return reject(
                    DecisionCode.DAILY_LOSS_LIMIT,
                    "Internal daily loss limit has been reached.",
                )
            if (
                abs(projected_quantity)
                > self.settings.risk.max_position_quantity
            ):
                return reject(
                    DecisionCode.POSITION_LIMIT,
                    "Projected position exceeds the configured safety limit.",
                )
            if self._attempts_in_last_minute(intent.created_at) >= (
                self.settings.risk.max_orders_per_minute
            ):
                return reject(
                    DecisionCode.ORDER_RATE_LIMIT,
                    "Order-attempt rate limit has been reached.",
                )

        return RiskDecision(
            timestamp=intent.created_at,
            client_order_id=intent.client_order_id,
            approved=True,
            code=DecisionCode.APPROVED,
            reason="Order passed every configured pre-trade gate.",
        )

    def _record_attempt(self, timestamp: datetime) -> None:
        self._drop_old_attempts(timestamp)
        self._order_attempts.append(timestamp)

    def _attempts_in_last_minute(self, timestamp: datetime) -> int:
        self._drop_old_attempts(timestamp)
        return len(self._order_attempts)

    def _drop_old_attempts(self, timestamp: datetime) -> None:
        cutoff = timestamp - timedelta(minutes=1)
        while self._order_attempts and self._order_attempts[0] < cutoff:
            self._order_attempts.popleft()
