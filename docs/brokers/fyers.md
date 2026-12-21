# FYERS

Klynt connects to a FYERS account to show your real funds, holdings and today's positions.
That view is read-only: orders keep going to paper trading until live trading is built and
deliberately switched on.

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
limit more than three times. Klynt stays far below the Standard plan's limits: at most
5 requests a second and 120 a minute. Holdings and positions are reused for 5 seconds and
funds for 30, and the page refreshes every 15.

## Slow answers

FYERS' funds endpoint can take more than 10 seconds to answer (its own SDK sets no timeout).
So funds, holdings and positions each refresh in the background, and the page shows whatever is
ready. Funds gets up to 30 seconds; the other reads get 10 seconds and one retry. Reads are safe
to retry. Orders never will be: a retried order can be placed twice.

## What FYERS' API terms mean for Klynt

- **Clause 11:** FYERS market data may not be used for paper or virtual trading, and may
  only be used for trading through FYERS. So paper trading keeps its simulated prices, and
  Klynt never combines FYERS data with orders at another broker.
- **Clause 6:** no fully automated live trading without regulatory approval. When live
  orders arrive, strategy and agent orders will need a human to approve them.
- **Clauses 11–12:** the API keys are for your own use. Klynt is single-user per install.
- Orders sent through the API must come from the static IP registered with the app (a SEBI
  rule). That matters once live orders are added, not for this read-only view.
