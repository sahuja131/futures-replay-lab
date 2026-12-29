# Futures Replay Lab

An offline portfolio slice of TradingOS, a paper-only futures simulation and risk-control project. This edition recovers the existing execution/risk core and its original regression tests, adding a fictional paper-account configuration, synthetic 12-tick fixture and simple entry point. It is not a live trading system or a claim of profitable trading.

## Run locally

Python 3.12; no third-party dependency, external accounts or API access is required for this demo.

```sh
python run_demo.py
PYTHONPATH=src python -m unittest discover -s tests -v
```

Windows PowerShell:

```powershell
python run_demo.py
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

The runner executes a scripted test-only entry and exit, two simulated fills and twelve fictional MNQ ticks. Its arithmetic produces a final flat position and synthetic net P&L of $1.26 after the configured simulated commissions. That deliberately constructed result tests bookkeeping, not a trading edge.

## Architecture and validation

- CSV replay enforces contiguous sequences and ascending timestamps.
- The simulated execution adapter hard-locks the fictional account and has no network client.
- The broker models bid/ask fills, slippage, partial fills, commission and realized/unrealized P&L.
- The centralized risk gate evaluates allow-listed accounts and symbols, position limits, duplicate IDs, stale market data, size, order rates, loss limits and reduce-only exits.
- The in-memory audit store records deterministic run events.

The original 14 engine and risk regression tests passed against the new synthetic fixture on Python 3.12. They cover deterministic results, exact expected arithmetic, partial fills, an account hard-lock, loss limits, stale data, duplicate IDs, pending orders, kill switch and reduce-only exits.

## Limits

This is an independently runnable **simulation core**, not the entire original TradingOS system. Only one synthetic instrument fixture is included here. Live broker integrations, vendor data, real account IDs, commercial strategy/research configuration, and internal handoff documentation are deliberately excluded. The adapter is a local mock, not a connection to a prop firm or trading platform. No firm evaluation rules or live performance, market readiness, or profitability are verified by these tests. The source originated from the existing TradingOS project, and the portfolio packaging and synthetic tests were prepared with AI assistance.
