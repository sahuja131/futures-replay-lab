"""Run the recovered paper execution core using only the bundled synthetic fixture."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from trading_os.adapters import LocalProjectXMockAdapter
from trading_os.broker import SimulatedBroker
from trading_os.config import load_settings
from trading_os.domain import jsonable
from trading_os.engine import TradingEngine
from trading_os.replay import CsvReplay
from trading_os.risk import RiskEngine
from trading_os.store import InMemoryAuditStore
from trading_os.strategy import ScriptedSmokeStrategy

def main():
    settings = load_settings(ROOT / "config/paper.json")
    adapter = LocalProjectXMockAdapter(SimulatedBroker(settings), settings.account_id)
    engine = TradingEngine(adapter, RiskEngine(settings), InMemoryAuditStore())
    summary = engine.run(
        run_id="SYNTHETIC-DEMO",
        ticks=CsvReplay(ROOT / "data/sample_mnq_ticks.csv"),
        strategy=ScriptedSmokeStrategy(settings.account_id),
    )
    print(json.dumps(jsonable(summary), indent=2))

if __name__ == "__main__":
    main()
