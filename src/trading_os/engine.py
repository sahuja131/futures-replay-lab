from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from trading_os.adapters import ExecutionAdapter
from trading_os.domain import AccountSnapshot, MarketTick, jsonable
from trading_os.risk import RiskEngine
from trading_os.store import AuditStore
from trading_os.strategy import Strategy


@dataclass(frozen=True, slots=True)
class RunSummary:
    run_id: str
    ticks_processed: int
    orders_approved: int
    orders_rejected: int
    fills: int
    ending_snapshot: AccountSnapshot


class TradingEngine:
    def __init__(
        self,
        adapter: ExecutionAdapter,
        risk: RiskEngine,
        store: AuditStore,
    ) -> None:
        self.adapter = adapter
        self.risk = risk
        self.store = store

    def run(
        self,
        run_id: str,
        ticks: Iterable[MarketTick],
        strategy: Strategy,
    ) -> RunSummary:
        strategy.reset()
        self.store.start_run(run_id)
        tick_count = 0
        approved = 0
        rejected = 0
        fill_count = 0
        final_snapshot = self.adapter.account_snapshot()

        for tick in ticks:
            tick_count += 1
            event_timestamp = tick.timestamp.isoformat()
            self.store.append(run_id, event_timestamp, "MARKET_TICK", tick)

            fills = self.adapter.on_market_tick(tick)
            for fill in fills:
                fill_count += 1
                self.store.append(run_id, event_timestamp, "FILL", fill)
                order = self.adapter.get_order(fill.order_id)
                self.store.append(
                    run_id, event_timestamp, "ORDER_UPDATE", order
                )

            pre_trade_snapshot = self.adapter.account_snapshot(tick.timestamp)
            intents = strategy.on_tick(tick, pre_trade_snapshot)
            for intent in intents:
                decision = self.risk.evaluate(
                    intent=intent,
                    last_tick=tick,
                    account=pre_trade_snapshot,
                    open_orders=tuple(self.adapter.list_open_orders()),
                )
                self.store.append(
                    run_id, event_timestamp, "RISK_DECISION", decision
                )
                if decision.approved:
                    approved += 1
                    order = self.adapter.submit_order(intent)
                    self.store.append(
                        run_id, event_timestamp, "ORDER_SUBMITTED", order
                    )
                else:
                    rejected += 1

            final_snapshot = self.adapter.account_snapshot(tick.timestamp)
            self.store.append(
                run_id, event_timestamp, "ACCOUNT_SNAPSHOT", final_snapshot
            )

        summary = RunSummary(
            run_id=run_id,
            ticks_processed=tick_count,
            orders_approved=approved,
            orders_rejected=rejected,
            fills=fill_count,
            ending_snapshot=final_snapshot,
        )
        self.store.append(
            run_id,
            final_snapshot.timestamp.isoformat(),
            "RUN_COMPLETED",
            jsonable(summary),
        )
        return summary
