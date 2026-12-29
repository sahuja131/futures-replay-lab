from __future__ import annotations

import csv
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path

from trading_os.domain import MarketTick


class CsvReplay:
    """Strict, deterministic CSV market-data replay."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def __iter__(self) -> Iterator[MarketTick]:
        yield from self.load()

    def load(self) -> list[MarketTick]:
        ticks: list[MarketTick] = []
        with self.path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            expected = {
                "sequence",
                "timestamp",
                "symbol",
                "bid",
                "ask",
                "last",
            }
            if set(reader.fieldnames or []) != expected:
                raise ValueError(
                    f"Replay columns must be exactly {sorted(expected)}"
                )
            for row in reader:
                ticks.append(
                    MarketTick(
                        sequence=int(row["sequence"]),
                        timestamp=datetime.fromisoformat(row["timestamp"]),
                        symbol=row["symbol"],
                        bid=float(row["bid"]),
                        ask=float(row["ask"]),
                        last=float(row["last"]),
                    )
                )
        self._validate(ticks)
        return ticks

    @staticmethod
    def _validate(ticks: Iterable[MarketTick]) -> None:
        previous: MarketTick | None = None
        count = 0
        for tick in ticks:
            count += 1
            if previous is not None:
                if tick.sequence != previous.sequence + 1:
                    raise ValueError("Replay sequences must be contiguous")
                if tick.timestamp <= previous.timestamp:
                    raise ValueError(
                        "Replay timestamps must be strictly increasing"
                    )
            previous = tick
        if count == 0:
            raise ValueError("Replay file contains no market ticks")

