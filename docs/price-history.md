# Price history

Backtests replay past prices, so Klynt keeps its own copy of daily prices for every NSE stock.
Open **Price history** from the account menu to see what is stored and to download more.

## Where the prices come from

After each trading day NSE publishes a free file called the *bhavcopy*: one zipped CSV with
the open, high, low, close and volume of everything traded that day. Klynt downloads one file
per day and keeps the regular stocks (series EQ and BE), about 2,500 to 2,800 a day.

NSE changed the file's format and address on 8 July 2024; Klynt reads both:

| Days                | Address                                                                                   |
| ------------------- | ----------------------------------------------------------------------------------------- |
| Before 8 July 2024  | `archives.nseindia.com/content/historical/EQUITIES/2023/JAN/cm02JAN2023bhav.csv.zip`      |
| From 8 July 2024    | `nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20240708_F_0000.csv.zip`       |

A weekday with no file (404) was a market holiday.

These are daily candles only. Free minute-by-minute history for Indian stocks isn't
published, so backtests run on daily prices.

Klynt doesn't use FYERS' history API for this: FYERS' terms don't allow simulated trading on
their data, and it would use up the 5,000-requests-a-day allowance that live prices need.

## How the download works

- **One file at a time, a second apart.** NSE's servers dislike fast automated traffic, so a
  year (about 250 trading days) takes around five minutes. You can leave the page meanwhile.
- **Never the same day twice.** `price_history_days` records each day as `imported`,
  `no_trading` or `failed`. Downloading again fetches only what's missing, and retries failures.
- **A late file isn't mistaken for a holiday.** A "no file" answer given within two days of the
  date is checked again later.
- **Every evening, by itself.** Once some history exists, the server checks every half hour
  for recent days it doesn't have yet. A day's file counts as published from 18:30 IST.
- **Stoppable.** Stop finishes the current day; everything fetched so far is kept.

## Storage

`daily_bars` holds one row per stock per day: about 700,000 rows a year, which Postgres handles
easily. Ten years is roughly 7 million rows.

## API

| Method | Path                            | What it does                                  |
| ------ | ------------------------------- | --------------------------------------------- |
| GET    | `/api/v1/history`               | stored range, stock count, import progress    |
| POST   | `/api/v1/history/import`        | `{"years": 1-10}`; starts a background import |
| POST   | `/api/v1/history/import/stop`   | stop after the current day                    |
| GET    | `/api/v1/history/bars?symbol=`  | one stock's daily bars, oldest first          |
