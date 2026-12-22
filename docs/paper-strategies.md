# Running a strategy on paper

A backtest asks how a strategy would have done on old prices. A paper run asks how it does on
prices nobody has seen yet, which is the harder test. Backtest a strategy, press **Run on paper**,
and it carries on from the next trading day under **Strategies**.

Each run has its own pretend money. It never touches your broker unless you turn on
[real order suggestions](live-suggestions.md) and approve one, and it isn't part of the paper
account on the Portfolio page: that account uses simulated prices, because FYERS' terms rule out
paper trading on theirs. Runs use NSE's published daily prices instead.

## A day in a run

| When             | What happens                                                             |
| ---------------- | ------------------------------------------------------------------------ |
| 9:15 am          | the order decided the evening before fills at the day's open             |
| after about 6:30 pm | NSE publishes the day's prices and Klynt downloads them               |
| then             | the run is valued at the close, and the strategy decides the next order  |

Klynt works out the morning's fill in the evening, because that is when the opening price becomes
available. Fills, charges, slippage, circuit limits and splits follow the
[backtest's rules](backtesting.md): both use the same `Book` (`backend/backtesting/book.py`), and a
test checks that a run and a backtest over the same days give identical results for every template.

## Controls

A change made before 9:15 am applies that day. Later than that it applies from the next day, since
the opening price is already known.

- **Pause** keeps any shares and stops trading. The strategy still gives an answer every day, and
  orders it would have placed are logged as skipped.
- **Resume** acts on signals from then on. It doesn't make up for the ones it missed.
- **End** sells any shares at the next open and finishes for good. The history stays until deleted.
- The **emergency stop** pauses every run. Releasing it doesn't resume them.

## Restarts and missing prices

Every finished day is saved in one database transaction, and nothing needed to carry on is kept only
in memory. After a restart or a long outage, a run downloads the days it missed and works through
them in order. If one day can't be downloaded the run waits and says which day it needs, because
skipping it could miss a trade. Market holidays don't hold it up.

The indicators are rebuilt from stored prices each evening. That is why a strategy must not let
`holding` change what it remembers (see `Strategy.on_bar`).

## Limits

- One decision a day, at the close. Nothing happens during market hours.
- A bonus issue or demerger that Klynt can't recognise looks like a price fall. It is logged when
  shares are held, so check the company's announcements.
- Up to 20 runs at a time in a workspace.

The code is in `backend/strategies/runtime/`, and the loop that drives it is
`daily_prices_cycle` in `backend/api/main.py`.
