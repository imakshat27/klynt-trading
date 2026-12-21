# FYERS

Klynt connects to a FYERS account to show your real funds, holdings and today's positions,
and, in live mode, real prices and charts, and to place real orders.

## Paper and live

The Brokers page has a Paper/Live switch. Exactly one broker connection is the workspace's
default, and the default decides both where orders go and where prices come from:

- **Paper:** simulated prices, practice money. FYERS data is never used here (clause 11 below).
- **Live:** FYERS prices, charts and stock search, your FYERS funds, holdings and positions, and
  real orders.

Going live needs a logged-in FYERS account and the word LIVE typed in. Going back to paper is
one click. Removing FYERS while live switches the workspace back to paper first. The page
reloads after a switch so no screen ever mixes simulated and real prices, and open streams
switch price source on the server at the same moment.

## Live orders

Every live order passes the same risk checks as paper (funds, price band, tick and lot size,
limits) against a price fetched within the last 5 seconds, and the web app asks you to confirm
each one. Then:

- It goes to `POST /orders/sync` **once**. Orders are never retried: if FYERS doesn't answer in
  time (or answers "not acknowledged"), the order is marked UNKNOWN and Klynt looks for it in
  the order book instead of sending it again.
- Each order carries a tag, `K` plus 24 hex characters of a SHA-256 of Klynt's client order id,
  because FYERS tags allow only 1 to 30 letters and digits. That is how Klynt finds its own
  orders in the book; orders without one were placed elsewhere and are adopted as external.
- **Product** is Delivery (CNC) by default, or Intraday.
- Orders go out only during market hours, 9:15 to 15:30 IST on weekdays. FYERS' API refuses
  after-market orders ("AMO order placement is not supported via API"), so outside those hours
  Klynt rejects the order itself and the ticket says the market is closed. Exchange holidays
  aren't modelled yet; FYERS rejects those orders with its own message.
- While any live order is working, Klynt reads the order book and trade book every 5 seconds
  to pick up fills, cancellations and rejections.
- Strategy and agent orders are refused in live mode (clause 6 below) until approvals exist.

FYERS only accepts API orders from the static IP registered on the app (a SEBI rule), so the
server's public IP must be the one saved in the FYERS API dashboard.

## Live prices

FYERS' free plan allows 5,000 market-data requests a day (5 a second, 50 a minute). Streaming
needs FYERS' SDK, whose pinned dependencies clash with Klynt's, so prices are polled instead
and paced to last the day (`backend/brokers/fyers/market.py`):

- Only stocks someone is looking at are polled: open streams, plus anything requested in the
  last three minutes. One request covers up to 50 stocks.
- The time between polls is the time left in the session divided by the requests left, never
  under 3 seconds. A full allowance gives about one update every 6 seconds for up to 50 stocks.
  Outside 09:00 to 15:30 IST, prices refresh every 15 minutes.
- 1,200 requests are kept back for charts and first looks at a stock; polling stops there.
  Klynt never goes past 4,800 in a day.
- Charts come from FYERS' history API, cached for the length of one candle.
- The day's count is stored in the database (`broker_api_usage`), so a redeploy doesn't reset it.

The overview's health line and the Brokers page show how often prices update and how much of
the day's allowance is used.

## Stock list

After each login, and every 6 hours while FYERS is set up, Klynt loads FYERS' public NSE
symbol master (`public.fyers.in/sym_details/NSE_CM.csv`, not an API call) into the instruments
table: EQ and BE series, with their real tick and lot sizes. A file with fewer than 100 stocks
is treated as broken and ignored.

## Setting it up

1. In the [FYERS API dashboard](https://myapi.fyers.in/dashboard), open your app.
2. Set its **Redirect URL** to the one Klynt's Brokers page shows, for example
   `https://klynt.example.com/api/v1/brokers/fyers/callback`. It must match exactly.
3. In Klynt, open **Account menu → Brokers** and paste the app's **App ID** (it ends in `-200`)
   and **Secret Key**. Never paste the Secret Key anywhere else: Klynt stores it encrypted
   with `KLYNT_SECRET_KEY`, and the Brokers page never shows it again.
4. Choose **Log in to FYERS**, sign in on FYERS' own page, and you return to Klynt.

FYERS ends every API login at 06:30 IST, so you log in once each trading day.

## How the login works

FYERS uses the OAuth authorization-code flow:

1. Klynt makes a single-use random `state`, keeps only its hash, and sends you to
   `api-t1.fyers.in/api/v3/generate-authcode` with that state and the redirect URL.
2. FYERS sends your browser back to the callback with an `auth_code` and the same `state`.
   Klynt accepts the code only if the state matches one it issued in the last 10 minutes,
   and each state works once. This stops anyone else from linking *their* FYERS account to
   your Klynt (login CSRF).
3. Klynt exchanges the code at `validate-authcode`, sending `appIdHash`, the SHA-256 of
   `app_id:secret`. The secret itself never leaves the server.
4. The access token is stored encrypted next to the secret and is sent to FYERS as
   `Authorization: <app_id>:<access_token>`.

## Rate limits

FYERS blocks an account from its API for the rest of the day if it exceeds the per-minute
limit more than three times. Klynt stays far below the Standard plan's limits: account reads
make at most 5 requests a second and 120 a minute, and market data at most 4 a second and 40 a
minute. Holdings and positions are reused for 5 seconds and
funds for 30, and the page refreshes every 15.

## Slow answers

FYERS' funds endpoint can take more than 10 seconds to answer (its own SDK sets no timeout).
So funds, holdings and positions each refresh in the background, and the page shows whatever is
ready. Funds gets up to 30 seconds; the other reads get 10 seconds and one retry. Reads are safe
to retry. Orders never will be: a retried order can be placed twice.

## What FYERS' API terms mean for Klynt

- **Clause 6:** no fully automated live trading without regulatory approval. Only orders a
  person places and confirms go live; strategy and agent orders are refused in live mode
  until each can be approved by a person.
- **Clause 11:** FYERS market data may not be used for paper or virtual trading, and may
  only be used for trading through FYERS. So paper trading keeps its simulated prices, and
  Klynt never combines FYERS data with orders at another broker.
- **Clauses 11–12:** the API keys are for your own use. Klynt is single-user per install.
- Orders sent through the API must come from the static IP registered with the app (a SEBI
  rule). Klynt's server IP must be registered on the app before live orders work.
