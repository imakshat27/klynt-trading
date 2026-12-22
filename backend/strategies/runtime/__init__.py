"""Run strategies on paper, one finished trading day at a time.

Each evening NSE publishes the day's prices. For every run, and for each new day in order:
    1. an order decided the evening before fills at that day's open;
    2. the run is valued at the close;
    3. the strategy sees the day and answers BUY, SELL or HOLD, which becomes the next order.
That is what a backtest does with old days, and both trade through the same Book.

Why not the paper account? Its prices are simulated (FYERS' terms rule out paper trading on
theirs), so a decision made on real history can't sensibly be filled there. Each run has its own
pretend money instead, at NSE's real prices.

Nothing lives only in memory. A day is saved in one transaction, so after a crash or restart a run
continues from its last finished day, and days missed meanwhile are caught up in order. If a day's
prices are missing the run waits for them rather than skipping ahead.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.audit.log import audit
from backend.backtesting.book import Book, Outcome, Trade, paise, split_shares
from backend.backtesting.engine import buy_and_hold
from backend.core.database import session_scope, utcnow
from backend.core.domain import ActorType
from backend.core.models import (
    OrderSuggestion,
    PriceHistoryDay,
    RiskPolicy,
    StrategyRun,
    StrategyRunDay,
    StrategyRunEvent,
)
from backend.market_data.adjust import adjust
from backend.market_data.feed import IST
from backend.market_data.history import FAILED, IMPORTED, bars_for, to_bars
from backend.strategies.base import ParamError, Signal
from backend.strategies.runtime import suggestions
from backend.strategies.templates import TEMPLATES

logger = logging.getLogger(__name__)

RUNNING, PAUSED, STOPPING, STOPPED = "running", "paused", "stopping", "stopped"
MAX_RUNS = 20
MARKET_OPENS = time(9, 15)
STALE_DAYS = 7


class RunError(ValueError):
    """The request can't be done. The message is for the user."""


@dataclass(frozen=True)
class RunInput:
    strategy: str
    params: Mapping[str, object]
    symbol: str
    capital: Decimal
    slippage_pct: Decimal


def takes_effect(now: datetime) -> date:
    """The first day a change made now can apply to: today until the market opens, else tomorrow.
    Otherwise starting at noon would buy at a 9:15 price that everybody already knows."""
    local = now.astimezone(IST)
    return local.date() if local.time() < MARKET_OPENS else local.date() + timedelta(days=1)


def is_active(run: StrategyRun, day: date) -> bool:
    active = False
    for change in run.schedule:
        if change["from"] <= day.isoformat():
            active = change["active"]
    return active


def next_order(run: StrategyRun) -> Signal:
    """The order that will be tried at the next open."""
    if run.status == STOPPING:
        return Signal.SELL if run.book["position"] else Signal.HOLD
    return Signal(run.book["order"]) if run.status == RUNNING else Signal.HOLD


# --- the book, to and from JSON -------------------------------------------------------------


def _load(run: StrategyRun) -> Book:
    b, p = run.book, run.book["position"]
    position = p and Trade(date.fromisoformat(p["entry_date"]), Decimal(p["entry_price"]), p["quantity"],
                           Decimal(p["costs"]))
    return Book(Decimal(b["cash"]), run.slippage_pct / 100, position, Signal(b["order"]))


def _store(run: StrategyRun, book: Book, hold: tuple[int, Decimal] | None) -> None:
    p = book.position
    run.book = {
        "cash": str(book.cash), "order": book.order.value,
        "position": p and {"entry_date": p.entry_date.isoformat(), "entry_price": str(p.entry_price),
                           "quantity": p.quantity, "costs": str(p.costs)},
        "hold": hold and [hold[0], str(hold[1])],
    }


class StrategyRunner:
    def __init__(self, session_factory: sessionmaker) -> None:
        self.session_factory = session_factory
        # One change at a time: the evening loop and a click on Pause or Approve must not overlap.
        self.lock = threading.Lock()

    # --- controls ----------------------------------------------------------------------

    def start(self, workspace_id: str, actor_id: str | None, inp: RunInput, now: datetime | None = None) -> str:
        now = now or utcnow()
        template = TEMPLATES.get(inp.strategy)
        if template is None:
            raise RunError("Unknown strategy")
        try:
            strategy = template(inp.params)
        except ParamError as exc:
            raise RunError(str(exc)) from exc
        symbol = inp.symbol.strip().upper()
        with self.lock, session_scope(self.session_factory) as s:
            _refuse_if_stopped(s, workspace_id)
            count = s.scalar(select(func.count()).select_from(StrategyRun).where(
                StrategyRun.workspace_id == workspace_id, StrategyRun.status != STOPPED)) or 0
            if count >= MAX_RUNS:
                raise RunError(f"You already have {MAX_RUNS} strategies going. Stop one first.")
            today = now.astimezone(IST).date()
            last = s.scalar(select(func.max(PriceHistoryDay.trading_date)).where(
                PriceHistoryDay.status == IMPORTED, PriceHistoryDay.trading_date <= today.isoformat()))
            if last is None:
                raise RunError("Download some price history first")
            day = date.fromisoformat(last)
            since = day - timedelta(days=strategy.warmup() * 8 // 5 + 15)
            bars = bars_for(s, symbol, since, day)
            if not bars or (day - date.fromisoformat(bars[-1].trading_date)).days > STALE_DAYS:
                raise RunError(f"There are no recent prices for {symbol}. Check the ticker, or download more "
                               "history on the Price history page.")
            if len(bars) < strategy.warmup():
                raise RunError(f"These settings need {strategy.warmup()} days of earlier prices for {symbol}, and "
                               f"only {len(bars)} are stored. Download more history first.")
            checked: date | None = date.fromisoformat(bars[-strategy.warmup()].trading_date)
            while checked:  # a hole in the warm-up would leave the indicators slightly wrong
                checked, missing = _next_day(s, checked, day)
                if missing:
                    raise RunError(f"NSE's prices for {missing:%d %b %Y} are missing. Download them on the Price "
                                   "history page first.")
            begins = takes_effect(now)
            run = StrategyRun(
                workspace_id=workspace_id, strategy=template.key, strategy_version=template.version,
                params=strategy.p, symbol=symbol, capital=inp.capital, slippage_pct=inp.slippage_pct,
                status=RUNNING, schedule=[{"from": begins.isoformat(), "active": True}],
                prices_from=since.isoformat(), last_day=(day - timedelta(days=1)).isoformat(),
                last_price_day=bars[-1].trading_date, last_close=bars[-1].close, equity=inp.capital,
                benchmark=inp.capital, book={},
            )
            _store(run, Book(inp.capital), None)
            s.add(run)
            s.flush()
            _event(s, run, begins, "STARTED")
            self._day(s, run, day)  # it may already have an order for the next open
            _audit(s, run, actor_id, "started", {"strategy": run.strategy, "symbol": symbol,
                                                  "capital": str(inp.capital)})
            return run.id

    def pause(self, workspace_id: str, actor_id: str | None, run_id: str, now: datetime | None = None) -> None:
        with self.lock, session_scope(self.session_factory) as s:
            run = _get(s, workspace_id, run_id)
            if run.status != RUNNING:
                raise RunError("Only a running strategy can be paused")
            self._pause(s, run, now or utcnow(), actor_id, "")

    def pause_all(self, workspace_id: str, actor_id: str | None, reason: str, now: datetime | None = None) -> int:
        with self.lock, session_scope(self.session_factory) as s:
            runs = list(s.scalars(select(StrategyRun).where(StrategyRun.workspace_id == workspace_id,
                                                            StrategyRun.status == RUNNING)))
            for run in runs:
                self._pause(s, run, now or utcnow(), actor_id, reason)
            return len(runs)

    def _pause(self, s: Session, run: StrategyRun, now: datetime, actor_id: str | None, reason: str) -> None:
        run.status = PAUSED
        _event(s, run, _switch(run, now, active=False), "PAUSED", detail=reason)
        _audit(s, run, actor_id, "paused", {"reason": reason} if reason else {})
        _suggest(s, run, now)

    def resume(self, workspace_id: str, actor_id: str | None, run_id: str, now: datetime | None = None) -> None:
        with self.lock, session_scope(self.session_factory) as s:
            _refuse_if_stopped(s, workspace_id)
            run = _get(s, workspace_id, run_id)
            if run.status != PAUSED:
                raise RunError("Only a paused strategy can be resumed")
            run.status = RUNNING
            _event(s, run, _switch(run, now or utcnow(), active=True), "RESUMED")
            _audit(s, run, actor_id, "resumed", {})
            _suggest(s, run, now or utcnow())

    def stop(self, workspace_id: str, actor_id: str | None, run_id: str, now: datetime | None = None) -> None:
        """Stop for good. Shares still held are sold at the next open."""
        with self.lock, session_scope(self.session_factory) as s:
            run = _get(s, workspace_id, run_id)
            if run.status in (STOPPING, STOPPED):
                raise RunError("This strategy is already stopped")
            day = takes_effect(now or utcnow())
            # An order may have filled on a day whose prices haven't been processed yet.
            behind = _next_day(s, date.fromisoformat(run.last_day)) != (None, None)
            may_hold = run.book["position"] or run.book["order"] == Signal.BUY or behind
            run.stop_from = day.isoformat()
            run.status = STOPPING if may_hold else STOPPED
            _event(s, run, day, run.status.upper())
            _audit(s, run, actor_id, "stopped", {})
            _suggest(s, run, now or utcnow())

    def set_live(self, workspace_id: str, actor_id: str | None, run_id: str, budget: Decimal | None,
                 now: datetime | None = None) -> None:
        """Start suggesting real orders of up to `budget` each, or stop with None."""
        now = now or utcnow()
        with self.lock, session_scope(self.session_factory) as s:
            run = _get(s, workspace_id, run_id)
            if run.status not in (RUNNING, PAUSED):
                raise RunError("This strategy has ended")
            run.live_budget = budget
            _event(s, run, now.astimezone(IST).date(), "LIVE_OFF" if budget is None else "LIVE_ON", price=budget)
            _audit(s, run, actor_id, "live_off" if budget is None else "live_on",
                   {} if budget is None else {"budget": str(budget)})
            _suggest(s, run, now)

    def delete(self, workspace_id: str, actor_id: str | None, run_id: str) -> None:
        with self.lock, session_scope(self.session_factory) as s:
            run = _get(s, workspace_id, run_id)
            if run.status != STOPPED:
                raise RunError("Stop the strategy before deleting it")
            _audit(s, run, actor_id, "deleted", {"strategy": run.strategy, "symbol": run.symbol})
            for model in (StrategyRunDay, StrategyRunEvent, OrderSuggestion):
                s.query(model).filter(model.run_id == run_id).delete(synchronize_session=False)
            s.delete(run)

    # --- moving forward ----------------------------------------------------------------

    def oldest_day(self) -> date | None:
        """The earliest day any run still needs prices after, so a long outage is caught up fully."""
        with session_scope(self.session_factory) as s:
            day = s.scalar(select(func.min(StrategyRun.last_day)).where(StrategyRun.status != STOPPED))
        return date.fromisoformat(day) if day else None

    def advance_all(self, now: datetime | None = None) -> int:
        """Process every new day for every run. Returns the number of run-days processed."""
        with session_scope(self.session_factory) as s:
            ids = list(s.scalars(select(StrategyRun.id).where(StrategyRun.status != STOPPED)
                                 .order_by(StrategyRun.created_at)))
        done = 0
        for run_id in ids:
            try:
                while self._advance(run_id):
                    done += 1
                with self.lock, session_scope(self.session_factory) as s:
                    if run := s.get(StrategyRun, run_id):
                        _suggest(s, run, now or utcnow())
            except Exception:  # one broken run must not hold up the others
                logger.exception("Strategy run %s could not process a day", run_id)
                with session_scope(self.session_factory) as s:
                    run = s.get(StrategyRun, run_id)
                    if run:
                        run.problem = "Something went wrong processing the next day. Klynt keeps retrying."
        return done

    def _advance(self, run_id: str) -> bool:
        """Process the next day, in one transaction. False if there isn't one to process."""
        with self.lock, session_scope(self.session_factory) as s:
            run = s.get(StrategyRun, run_id)
            if run is None or run.status == STOPPED:
                return False
            day, missing = _next_day(s, date.fromisoformat(run.last_day))
            if day is None:
                run.problem = missing and (f"Waiting for NSE's prices for {missing:%d %b %Y}. If this stays, download "
                                           "them on the Price history page.")
                return False
            self._day(s, run, day)
            run.problem = None
            return True

    def _day(self, s: Session, run: StrategyRun, day: date) -> None:
        run.last_day = day.isoformat()
        prices = adjust(to_bars(bars_for(s, run.symbol, date.fromisoformat(run.prices_from), day)))
        if not prices.bars or prices.bars[-1].trading_date != day:
            return  # the stock didn't trade: nothing fills and there is nothing new to decide on
        bar, prev = prices.bars[-1], prices.bars[-2] if len(prices.bars) > 1 else None
        book, started = _load(run), run.schedule[0]["from"] <= run.last_day
        hold = run.book["hold"] and (run.book["hold"][0], Decimal(run.book["hold"][1]))

        if prices.adjustments and prices.adjustments[-1].day == day:
            ratio = prices.adjustments[-1].ratio
            hold = hold and _split_hold(hold, ratio, bar.open)
            if book.position:
                book.split(ratio, bar.open)
                _event(s, run, day, "SPLIT", quantity=book.position.quantity if book.position else 0, price=bar.open,
                       detail=f"{ratio.denominator}:{ratio.numerator}")

        elif prices.gaps and prices.gaps[-1].day == day and book.position:
            _event(s, run, day, "GAP", price=bar.open, detail=f"{prices.gaps[-1].change * 100:+.0f}%")

        stopping = run.stop_from is not None and run.stop_from <= run.last_day
        if stopping:
            book.order = Signal.SELL if book.position else Signal.HOLD
        elif book.order is not Signal.HOLD and not is_active(run, day):
            if started:  # before the start nothing was meant to trade, so there's nothing to report
                _event(s, run, day, "SKIPPED", detail=book.order.value)
            book.order = Signal.HOLD

        fill = book.open_day(bar, prev)
        if fill:
            t = fill.trade
            sold = fill.outcome is Outcome.SOLD
            _event(s, run, day, fill.outcome.value, quantity=t.quantity if t else None, price=fill.price or None,
                   charges=fill.charges or None, pnl=t.pnl if t and sold else None)

        strategy = TEMPLATES[run.strategy](run.params)
        for earlier in prices.bars[:-1]:
            strategy.on_bar(earlier, False)
        signal = strategy.on_bar(bar, book.position is not None)
        if not stopping:
            book.decide(signal)

        run.last_close, run.last_price_day = bar.close, run.last_day
        if started:
            hold = hold or buy_and_hold(bar, run.capital, run.slippage_pct / 100)
            run.equity, run.benchmark = book.value(bar.close), paise(hold[1] + hold[0] * bar.close)
            s.add(StrategyRunDay(run_id=run.id, trading_date=run.last_day, close=bar.close, equity=run.equity,
                                 benchmark=run.benchmark, signal=signal.value, note=strategy.note,
                                 active=is_active(run, day) and not stopping))
        _store(run, book, hold)
        if stopping and book.position is None:
            run.status = STOPPED
            _event(s, run, day, "STOPPED")


def _next_day(s: Session, last: date, until: date = date.max) -> tuple[date | None, date | None]:
    """(the next market day with prices, or the weekday whose missing prices are in the way)"""
    rows = {d: status for d, status in s.execute(
        select(PriceHistoryDay.trading_date, PriceHistoryDay.status)
        .where(PriceHistoryDay.trading_date > last.isoformat(), PriceHistoryDay.trading_date <= until.isoformat()))}
    imported = [d for d, status in rows.items() if status == IMPORTED]
    if not imported:
        return None, None
    day, end = last + timedelta(days=1), date.fromisoformat(max(imported))
    while day <= end:
        status = rows.get(day.isoformat())
        if status == IMPORTED:
            return day, None
        if day.weekday() < 5 and status in (None, FAILED):
            return None, day
        day += timedelta(days=1)
    return None, None


def _suggest(s: Session, run: StrategyRun, now: datetime) -> None:
    s.flush()
    # Old decisions, or decisions with prices still missing, aren't worth real money.
    caught_up = _next_day(s, date.fromisoformat(run.last_day)) == (None, None)
    suggestions.refresh(s, run, now, on=run.status == RUNNING and caught_up, active=lambda day: is_active(run, day))


def _split_hold(hold: tuple[int, Decimal], ratio: Fraction, price: Decimal) -> tuple[int, Decimal]:
    shares, extra = split_shares(hold[0], ratio, price)
    return shares, hold[1] + extra


def _switch(run: StrategyRun, now: datetime, *, active: bool) -> date:
    day = takes_effect(now)
    kept = [c for c in run.schedule if c["from"] < day.isoformat()]  # a later change of mind replaces it
    # The first entry marks when the run began, even if it is paused before it ever trades.
    run.schedule = [*kept, {"from": day.isoformat(), "active": active}]
    return day


def _get(s: Session, workspace_id: str, run_id: str) -> StrategyRun:
    run = s.get(StrategyRun, run_id, populate_existing=True)
    if run is None or run.workspace_id != workspace_id:
        raise LookupError("Strategy not found")
    return run


def _refuse_if_stopped(s: Session, workspace_id: str) -> None:
    policy = s.get(RiskPolicy, workspace_id)
    if policy and policy.emergency_stop:
        raise RunError("The emergency stop is on. Release it first.")


def _event(s: Session, run: StrategyRun, day: date, kind: str, *, quantity: int | None = None,
           price: Decimal | None = None, charges: Decimal | None = None, pnl: Decimal | None = None,
           detail: str = "") -> None:
    s.add(StrategyRunEvent(run_id=run.id, trading_date=day.isoformat(), kind=kind, quantity=quantity, price=price,
                           charges=charges, pnl=pnl, detail=detail))


def _audit(s: Session, run: StrategyRun, actor_id: str | None, what: str, details: dict) -> None:
    audit(s, workspace_id=run.workspace_id, actor_type=ActorType.USER, actor_id=actor_id,
          action=f"strategy.{what}", details={"run_id": run.id, **details})
