from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from trading_os.adapters import LocalProjectXMockAdapter
from trading_os.broker import SimulatedBroker
from trading_os.config import load_settings
from trading_os.domain import (
    AccountSnapshot,
    DecisionCode,
    MarketTick,
    OrderIntent,
    OrderStatus,
    OrderType,
    Side,
    jsonable,
)
from trading_os.engine import TradingEngine
from trading_os.replay import CsvReplay
from trading_os.risk import RiskEngine
from trading_os.store import InMemoryAuditStore
from trading_os.strategy import ScriptedSmokeStrategy


ROOT = Path(__file__).resolve().parents[1]


class TradingEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = load_settings(ROOT / "config" / "paper.json")

    def build_stack(self):
        broker = SimulatedBroker(self.settings)
        adapter = LocalProjectXMockAdapter(
            broker, self.settings.account_id
        )
        risk = RiskEngine(self.settings)
        store = InMemoryAuditStore()
        engine = TradingEngine(adapter, risk, store)
        return broker, adapter, risk, store, engine

    def test_smoke_replay_has_exact_expected_result(self) -> None:
        _, _, _, store, engine = self.build_stack()
        summary = engine.run(
            run_id="TEST-RUN",
            ticks=CsvReplay(ROOT / "data" / "sample_mnq_ticks.csv"),
            strategy=ScriptedSmokeStrategy(self.settings.account_id),
        )

        self.assertEqual(summary.ticks_processed, 12)
        self.assertEqual(summary.orders_approved, 2)
        self.assertEqual(summary.orders_rejected, 0)
        self.assertEqual(summary.fills, 2)
        self.assertEqual(summary.ending_snapshot.position_quantity, 0)
        self.assertAlmostEqual(
            summary.ending_snapshot.realized_pnl, 1.26, places=2
        )
        self.assertAlmostEqual(
            summary.ending_snapshot.equity, 50001.26, places=2
        )
        self.assertEqual(store.events[-1]["kind"], "RUN_COMPLETED")

    def test_replay_is_deterministic(self) -> None:
        results = []
        for _ in range(2):
            _, _, _, _, engine = self.build_stack()
            summary = engine.run(
                run_id="SAME-RUN-ID",
                ticks=CsvReplay(ROOT / "data" / "sample_mnq_ticks.csv"),
                strategy=ScriptedSmokeStrategy(
                    self.settings.account_id
                ),
            )
            results.append(jsonable(summary))
        self.assertEqual(results[0], results[1])

    def test_partial_fills_are_deterministic(self) -> None:
        broker, adapter, _, _, _ = self.build_stack()
        ticks = CsvReplay(
            ROOT / "data" / "sample_mnq_ticks.csv"
        ).load()
        adapter.on_market_tick(ticks[0])
        order = adapter.submit_order(
            OrderIntent(
                client_order_id="PARTIAL-1",
                account_id=self.settings.account_id,
                strategy_id="TEST",
                created_at=ticks[0].timestamp,
                symbol="MNQ",
                side=Side.BUY,
                quantity=2,
                order_type=OrderType.MARKET,
            )
        )
        first_fills = adapter.on_market_tick(ticks[1])
        self.assertEqual(first_fills[0].quantity, 1)
        self.assertEqual(order.status, OrderStatus.PARTIALLY_FILLED)
        second_fills = adapter.on_market_tick(ticks[2])
        self.assertEqual(second_fills[0].quantity, 1)
        self.assertEqual(order.status, OrderStatus.FILLED)
        self.assertEqual(broker.snapshot().position_quantity, 2)

    def test_mock_adapter_rejects_non_allowlisted_account(self) -> None:
        _, adapter, _, _, _ = self.build_stack()
        tick = CsvReplay(
            ROOT / "data" / "sample_mnq_ticks.csv"
        ).load()[0]
        with self.assertRaises(PermissionError):
            adapter.submit_order(
                OrderIntent(
                    client_order_id="WRONG-ACCOUNT-1",
                    account_id="REAL-ACCOUNT",
                    strategy_id="TEST",
                    created_at=tick.timestamp,
                    symbol="MNQ",
                    side=Side.BUY,
                    quantity=1,
                    order_type=OrderType.MARKET,
                )
            )


class RiskEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = load_settings(ROOT / "config" / "paper.json")
        self.risk = RiskEngine(self.settings)
        self.tick = CsvReplay(
            ROOT / "data" / "sample_mnq_ticks.csv"
        ).load()[0]
        self.flat = AccountSnapshot(
            timestamp=self.tick.timestamp,
            starting_balance=50000.0,
            equity=50000.0,
            realized_pnl=0.0,
            unrealized_pnl=0.0,
            commissions=0.0,
            position_symbol=None,
            position_quantity=0,
            position_average_price=0.0,
            open_orders=0,
        )

    def intent(self, **changes) -> OrderIntent:
        base = OrderIntent(
            client_order_id="RISK-TEST-1",
            account_id=self.settings.account_id,
            strategy_id="TEST",
            created_at=self.tick.timestamp,
            symbol="MNQ",
            side=Side.BUY,
            quantity=1,
            order_type=OrderType.MARKET,
        )
        return replace(base, **changes)

    def test_wrong_account_is_rejected(self) -> None:
        result = self.risk.evaluate(
            self.intent(account_id="NOT-ALLOWED"), self.tick, self.flat
        )
        self.assertEqual(result.code, DecisionCode.ACCOUNT_NOT_ALLOWED)

    def test_duplicate_client_id_is_rejected(self) -> None:
        first = self.risk.evaluate(self.intent(), self.tick, self.flat)
        second = self.risk.evaluate(self.intent(), self.tick, self.flat)
        self.assertTrue(first.approved)
        self.assertEqual(
            second.code, DecisionCode.DUPLICATE_CLIENT_ORDER_ID
        )

    def test_stale_market_data_is_rejected(self) -> None:
        result = self.risk.evaluate(
            self.intent(
                created_at=self.tick.timestamp
                + timedelta(
                    seconds=self.settings.risk.stale_after_seconds + 1
                )
            ),
            self.tick,
            self.flat,
        )
        self.assertEqual(result.code, DecisionCode.MARKET_DATA_STALE)

    def test_kill_switch_blocks_new_exposure(self) -> None:
        self.risk.set_kill_switch(True)
        result = self.risk.evaluate(self.intent(), self.tick, self.flat)
        self.assertEqual(result.code, DecisionCode.KILL_SWITCH_ACTIVE)

    def test_kill_switch_still_allows_valid_reduce_only_exit(self) -> None:
        self.risk.set_kill_switch(True)
        long_account = replace(
            self.flat,
            position_symbol="MNQ",
            position_quantity=1,
            position_average_price=20000.0,
        )
        result = self.risk.evaluate(
            self.intent(
                side=Side.SELL,
                reduce_only=True,
            ),
            self.tick,
            long_account,
        )
        self.assertTrue(result.approved)

    def test_reduce_only_cannot_open_position(self) -> None:
        result = self.risk.evaluate(
            self.intent(side=Side.SELL, reduce_only=True),
            self.tick,
            self.flat,
        )
        self.assertEqual(result.code, DecisionCode.INVALID_REDUCE_ONLY)

    def test_daily_loss_limit_blocks_new_exposure(self) -> None:
        losing_account = replace(
            self.flat,
            equity=49799.0,
            realized_pnl=-201.0,
        )
        result = self.risk.evaluate(
            self.intent(), self.tick, losing_account
        )
        self.assertEqual(result.code, DecisionCode.DAILY_LOSS_LIMIT)

    def test_off_tick_limit_price_is_rejected(self) -> None:
        result = self.risk.evaluate(
            self.intent(
                order_type=OrderType.LIMIT,
                limit_price=20000.13,
            ),
            self.tick,
            self.flat,
        )
        self.assertEqual(result.code, DecisionCode.INVALID_ORDER_PRICE)

    def test_pending_entries_reserve_position_capacity(self) -> None:
        broker = SimulatedBroker(self.settings)
        pending = broker.submit(
            self.intent(
                client_order_id="PENDING-1",
                quantity=self.settings.risk.max_position_quantity,
            )
        )
        result = self.risk.evaluate(
            self.intent(client_order_id="PENDING-2"),
            self.tick,
            self.flat,
            open_orders=(pending,),
        )
        self.assertEqual(result.code, DecisionCode.POSITION_LIMIT)

    def test_pending_reduce_only_orders_reserve_exit_quantity(self) -> None:
        broker = SimulatedBroker(self.settings)
        long_account = replace(
            self.flat,
            position_symbol="MNQ",
            position_quantity=1,
            position_average_price=20000.0,
        )
        pending_exit = broker.submit(
            self.intent(
                client_order_id="EXIT-PENDING-1",
                side=Side.SELL,
                reduce_only=True,
            )
        )
        result = self.risk.evaluate(
            self.intent(
                client_order_id="EXIT-PENDING-2",
                side=Side.SELL,
                reduce_only=True,
            ),
            self.tick,
            long_account,
            open_orders=(pending_exit,),
        )
        self.assertEqual(result.code, DecisionCode.INVALID_REDUCE_ONLY)


if __name__ == "__main__":
    unittest.main()
