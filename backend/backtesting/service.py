"""Run a backtest on the stored prices and keep the result."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.backtesting.book import Trade
from backend.backtesting.engine import Result, run
from backend.core.models import Backtest, PriceHistoryDay
from backend.market_data.adjust import Adjusted, adjust
from backend.market_data.history import IMPORTED, Bar, bars_for, days_to_fetch, to_bars
from backend.strategies.base import ParamError
from backend.strategies.templates import TEMPLATES

MIN_DAYS = 20
FEW_TRADES = 30


class BacktestError(ValueError):
    """The request can't be run as asked. The message is for the user."""


@dataclass(frozen=True)
class BacktestInput:
    strategy: str
    params: Mapping[str, object]
    symbol: str
    start: date
    end: date
    capital: Decimal
    slippage_pct: Decimal


def run_backtest(session: Session, workspace_id: str, inp: BacktestInput) -> Backtest:
    template = TEMPLATES.get(inp.strategy)
    if template is None:
        raise BacktestError("Unknown strategy")
    try:
        strategy = template(inp.params)
    except ParamError as exc:
        raise BacktestError(str(exc)) from exc
    if inp.start >= inp.end:
        raise BacktestError("The start date must be before the end date")

    symbol = inp.symbol.strip().upper()
    # Also load enough earlier days for the indicators to settle (weekends and holidays included).
    warmup_from = inp.start - timedelta(days=strategy.warmup() * 8 // 5 + 15)
    prices = adjust(to_bars(bars_for(session, symbol, warmup_from, inp.end)))
    live = [b for b in prices.bars if b.trading_date >= inp.start]
    if not live:
        raise BacktestError(f"No stored prices for {symbol} in that period. Check the ticker, or download "
                            "more history on the Price history page.")
    if len(live) < MIN_DAYS:
        raise BacktestError(f"Only {len(live)} days of prices for {symbol} in that period; "
                            f"a backtest needs at least {MIN_DAYS}")

    result = run(prices.bars, strategy, start=inp.start, capital=inp.capital, slippage=inp.slippage_pct / 100)
    earlier = len(prices.bars) - len(live)
    row = Backtest(
        workspace_id=workspace_id, strategy=template.key, strategy_version=template.version, params=strategy.p,
        symbol=symbol, start_date=live[0].trading_date.isoformat(), end_date=live[-1].trading_date.isoformat(),
        capital=inp.capital, slippage_pct=inp.slippage_pct,
        summary=_summary(result),
        detail={
            "curve": [[p.day.isoformat(), float(p.equity), float(p.benchmark), round(p.drawdown * 100, 3)]
                      for p in result.curve],
            "trades": [_trade(t) for t in result.trades],
            "adjustments": [{"date": a.day.isoformat(), "ratio": f"{a.ratio.denominator}:{a.ratio.numerator}"}
                            for a in prices.adjustments],
            "warnings": _warnings(session, inp, live, prices, result, short_by=strategy.warmup() - earlier),
        },
    )
    session.add(row)
    session.flush()
    session.refresh(row)  # so a new result reads the same as one opened later
    return row


def _summary(r: Result) -> dict:
    return {
        "final": str(r.final), "benchmark_final": str(r.benchmark_final), "total_costs": str(r.total_costs),
        "trades": sum(t.exit_date is not None for t in r.trades),
        "open_trade": any(t.exit_date is None for t in r.trades),
        **{k: None if v is None else round(v, 4) for k, v in r.stats.items()},
    }


def _trade(t: Trade) -> dict:
    return {
        "entry_date": t.entry_date.isoformat(), "entry_price": str(t.entry_price), "quantity": t.quantity,
        "exit_date": t.exit_date.isoformat() if t.exit_date else None,
        "exit_price": str(t.exit_price) if t.exit_price is not None else None,
        "costs": str(t.costs), "pnl": str(t.pnl), "return_pct": round(t.return_pct, 4), "days": t.days,
    }


def _warnings(session: Session, inp: BacktestInput, live: list[Bar], prices: Adjusted, r: Result,
              short_by: int) -> list[str]:
    """Everything about this particular run that should make the reader trust it less."""
    out: list[str] = []
    closed = sum(t.exit_date is not None for t in r.trades)
    if not r.trades and not r.unaffordable:
        out.append("The strategy never bought anything in this period.")
    elif closed < FEW_TRADES:
        out.append(f"Only {closed} finished {'trade' if closed == 1 else 'trades'}. With fewer than {FEW_TRADES}, "
                   "a good or bad result can easily be luck.")
    if r.unaffordable:
        out.append(f"{_n(r.unaffordable, 'buy signal')} skipped: there wasn't enough cash for one share.")
    first = live[0].trading_date
    if (first - inp.start).days > 7:
        out.append(f"Stored prices for this stock only start on {_day(first)}, later than you asked. It may have "
                   "listed or changed its ticker then, or you may need to download more history.")
    if (inp.end - live[-1].trading_date).days > 7:
        out.append(f"Stored prices for this stock stop on {_day(live[-1].trading_date)}, earlier than you asked.")
    if short_by > 0:
        out.append(f"The indicators needed {_n(short_by, 'more day')} of earlier prices, so the first signals "
                   "are late or less reliable.")
    for h in prices.holes:
        if h.until >= first:
            out.append(f"There are no prices between {_day(h.after)} and {_day(h.until)}. The strategy ran straight "
                       "across that hole, and a split during it would go unnoticed.")
    for g in prices.gaps:
        if g.day >= first:
            way = "lower" if g.change < 0 else "higher"
            out.append(f"On {_day(g.day)} the price opened {abs(g.change) * 100:.0f}% {way}. That may be a real "
                       "move, or a bonus issue or demerger Klynt couldn't recognise. Check it before trusting this.")
    last = live[-1].trading_date
    absent = len(days_to_fetch(session, first, last))
    if absent:
        out.append(f"{_n(absent, 'weekday')} in this period {'is' if absent == 1 else 'are'} missing: not downloaded "
                   "from NSE yet, or the download failed. The Price history page can fetch them.")
    market_days = session.scalar(select(func.count()).select_from(PriceHistoryDay).where(
        PriceHistoryDay.status == IMPORTED,
        PriceHistoryDay.trading_date.between(first.isoformat(), last.isoformat()))) or 0
    missing = market_days - len(live)
    if missing > 0:
        out.append(f"The stock didn't trade on {_n(missing, 'day')} when the market was open.")
    if r.large_orders:
        out.append(f"{_n(r.large_orders, 'order')} came to more than 1% of the day's volume. A real order that "
                   "size could have moved the price against you.")
    if r.delayed_orders:
        out.append(f"Orders waited {_n(r.delayed_orders, 'day')} because the stock was locked at its circuit limit.")
    return out


def _n(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def _day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"
