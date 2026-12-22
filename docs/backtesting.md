# Backtesting

A backtest replays past prices through a strategy as if it had been running then, and reports
what would have happened. Open **Strategies**, then **Backtest**. It needs stored prices first: see
[price-history.md](price-history.md).

A good backtest doesn't mean a strategy will make money. A bad one is a cheap way to find out.

## Strategies

| Template        | Buys when                                             | Sells when                          |
| --------------- | ----------------------------------------------------- | ----------------------------------- |
| SMA crossover   | the fast average crosses above the slow one           | it crosses back below               |
| EMA crossover   | same, with averages that favour recent prices         | it crosses back below               |
| RSI reversal    | RSI drops below the entry level                       | RSI rises above the exit level      |
| MACD crossover  | MACD crosses above its signal line                    | it crosses back below               |
| Bollinger Bands | the close is below the lower band                     | the close is above the middle line  |
| Momentum        | the price is up by the threshold over the lookback    | the gain over the lookback is gone  |
| Mean reversion  | the price is the chosen percentage below its average  | it is back at the average           |

All are long-only and use daily closes. Opening-range breakout and VWAP need minute prices, which
Klynt doesn't store.

A strategy (`backend/strategies/base.py`) gets one finished day at a time and answers BUY, SELL or
HOLD. It has no broker, no credentials and no say over order size. The backtester acts on its
answers with pretend money, and so does a [paper run](paper-strategies.md).

## What keeps the result honest

- **No peeking.** The strategy decides after a day's close and the order fills at the *next* day's
  open. A test rewrites all later prices and checks that earlier results don't change.
- **Real charges.** FYERS delivery rates (`backend/backtesting/costs.py`): brokerage of 0.3% or ₹20
  an order, whichever is lower; STT 0.1%; exchange 0.00297%; SEBI ₹10 a crore; 18% GST on brokerage
  and exchange charges; stamp duty 0.015% on buys; ₹12.50 plus GST per sell to debit the demat
  account. Today's rates are used for the whole period.
- **Slippage.** Buys fill above the open and sells below it, 0.1% by default.
- **Circuit limits.** If a stock is stuck at one price all day against the order, the order waits.
- **Whole shares, own money.** Each buy uses all the cash available. No borrowing or short selling.
- **Buy and hold alongside.** The same money put into the stock on the first day, with the same
  costs. A strategy that can't beat that isn't worth its effort.

## Splits and bonus issues

NSE's files hold raw prices. When Nestlé split 10-for-1 on 5 January 2024 its price went from
₹27,116 to ₹2,754 overnight, which looks like a 90% crash. Klynt scales the earlier prices down so
the series is continuous.

The files don't mark these events, so `backend/market_data/adjust.py` infers them: an overnight move
within 7% of a ratio that splits and bonuses use (1/2, 2/3, 1/5, 1/10 and so on). Every adjustment is
listed with the result. A smaller unexplained move, such as a 20% fall, may be real or may be a 1:4
bonus or a demerger, so it is reported and left alone.

## Reading the numbers

| Number        | Meaning                                                                                 |
| ------------- | --------------------------------------------------------------------------------------- |
| Total return  | gain or loss after charges, and per year when the period is at least a year             |
| Worst fall    | the biggest drop from a high point (drawdown): how bad it would have felt               |
| Win rate      | finished trades that made money. A low rate is fine if the wins are much larger         |
| Profit factor | money won ÷ money lost. Below 1 loses                                                   |
| Sharpe ratio  | return for each unit of day-to-day swing, over cash earning nothing. Above 1 is decent  |

## Known limits

- **Dividends** aren't counted, so both the strategy and buy-and-hold are slightly understated.
- **Survivorship:** choosing a stock because it did well makes any strategy on it look good.
- **Ticker changes** split a company's history: prices under the old name aren't joined on.
- **Overfitting:** trying settings until one looks great mostly finds luck. Fewer than 30 trades is
  too few to tell.
- One stock at a time, daily prices only.

## API

| Method | Path                            | What it does                                     |
| ------ | ------------------------------- | ------------------------------------------------ |
| GET    | `/api/v1/strategies/templates`  | the strategies and their settings                |
| POST   | `/api/v1/backtests`             | run one; the result is saved                     |
| GET    | `/api/v1/backtests`             | past runs, headline numbers only                 |
| GET    | `/api/v1/backtests/{id}`        | one run with its daily values, trades and notes  |
| DELETE | `/api/v1/backtests/{id}`        | delete a run                                     |
