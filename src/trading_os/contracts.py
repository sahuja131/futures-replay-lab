from __future__ import annotations

import math
from decimal import Decimal

from trading_os.domain import ContractSpec


def round_to_tick(price: float, spec: ContractSpec) -> float:
    ticks = round(price / spec.tick_size)
    decimals = max(
        0, -Decimal(str(spec.tick_size)).normalize().as_tuple().exponent
    )
    return round(ticks * spec.tick_size, decimals)


def price_is_on_tick(price: float, spec: ContractSpec) -> bool:
    ticks = price / spec.tick_size
    return math.isclose(ticks, round(ticks), abs_tol=1e-9)
