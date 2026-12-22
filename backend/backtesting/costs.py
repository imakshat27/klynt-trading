"""What a delivery (CNC) trade costs at FYERS, in rupees.

Rates from FYERS' support pages, December 2026. They have changed over the years; a backtest uses
today's for the whole period, because the question is whether the strategy would work now.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

BROKERAGE_RATE, BROKERAGE_CAP = Decimal("0.003"), Decimal(20)  # 0.3% or Rs 20 an order, whichever is lower
STT = Decimal("0.001")  # securities transaction tax, on both buys and sells
EXCHANGE = Decimal("0.0000297")
SEBI = Decimal("0.000001")  # Rs 10 per crore
STAMP_DUTY = Decimal("0.00015")  # buys only
GST = Decimal("0.18")  # on brokerage and exchange charges
DP_CHARGE = Decimal("12.5") * (1 + GST)  # taking shares out of the demat account, per sell

PAISA = Decimal("0.01")


def charges(value: Decimal, *, buy: bool) -> Decimal:
    """Total charges on one order worth `value`."""
    brokerage, exchange = min(value * BROKERAGE_RATE, BROKERAGE_CAP), value * EXCHANGE
    total = brokerage + exchange + (brokerage + exchange) * GST + value * (STT + SEBI)
    total += value * STAMP_DUTY if buy else DP_CHARGE
    return total.quantize(PAISA, ROUND_HALF_UP)
