"""Market data primitives for TFEX contracts.

TFEX bars use a standard OHLCV layout. Contracts typically traded:
    - S50 (SET50 Index Futures)
    - GF (Gold Futures)
    - USD (USD Futures)
    - SF (Single Stock Futures)

The framework is instrument-agnostic: feeds just need to yield `Bar` objects
sorted by timestamp.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Iterator, List, Optional, Protocol


@dataclass(frozen=True)
class Bar:
    """A single OHLCV bar for a TFEX contract."""

    symbol: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    open_interest: float = 0.0

    @property
    def typical(self) -> float:
        return (self.high + self.low + self.close) / 3.0

    @property
    def range(self) -> float:
        return self.high - self.low


class DataFeed(Protocol):
    """Anything that iterates bars in chronological order."""

    symbol: str

    def __iter__(self) -> Iterator[Bar]: ...


class CSVFeed:
    """Load bars from a CSV file.

    Expected columns (header required): timestamp, open, high, low, close, volume
    timestamp is ISO-8601. Extra columns are ignored.
    """

    def __init__(
        self,
        path: str | Path,
        symbol: str,
        timestamp_format: Optional[str] = None,
    ) -> None:
        self.path = Path(path)
        self.symbol = symbol
        self._fmt = timestamp_format
        self._bars: Optional[List[Bar]] = None

    def _parse_ts(self, raw: str) -> datetime:
        if self._fmt:
            return datetime.strptime(raw, self._fmt)
        return datetime.fromisoformat(raw)

    def load(self) -> List[Bar]:
        if self._bars is not None:
            return self._bars
        bars: List[Bar] = []
        with self.path.open(newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                bars.append(
                    Bar(
                        symbol=self.symbol,
                        timestamp=self._parse_ts(row["timestamp"]),
                        open=float(row["open"]),
                        high=float(row["high"]),
                        low=float(row["low"]),
                        close=float(row["close"]),
                        volume=float(row.get("volume") or 0.0),
                        open_interest=float(row.get("open_interest") or 0.0),
                    )
                )
        bars.sort(key=lambda b: b.timestamp)
        self._bars = bars
        return bars

    def __iter__(self) -> Iterator[Bar]:
        return iter(self.load())


class InMemoryFeed:
    """Wrap a list of bars as a feed — useful for tests and live streaming."""

    def __init__(self, symbol: str, bars: Iterable[Bar]) -> None:
        self.symbol = symbol
        self._bars = list(bars)

    def append(self, bar: Bar) -> None:
        self._bars.append(bar)

    def __iter__(self) -> Iterator[Bar]:
        return iter(self._bars)
