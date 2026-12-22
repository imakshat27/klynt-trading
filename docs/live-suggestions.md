# Real orders from strategies

A strategy running on [paper](paper-strategies.md) can also suggest real orders. Klynt never sends
one by itself: you approve each order, and FYERS' API terms (clause 6) require that too.

Open a running strategy, press **Suggest real orders** and set the most it may spend on a purchase.

## How a suggestion works

1. In the evening, once the day's prices are in, the strategy decides. If it wants to trade, a
   suggestion appears under **Waiting for your approval**, and the Strategies tab shows a count.
2. The next trading day, between 9:15 am and 3:30 pm, press **Review**. Klynt gets the current price
   and works out how many shares fit both the budget and your available funds. You can lower that.
3. **Send to Fyers** places a delivery LIMIT order for exactly the shares and price shown. The limit
   is 0.3% past the best price, so it normally fills at once but can't fill at a much worse price.
4. If you do nothing it expires at 3:30 pm. If that day was a holiday, it moves to the next one.

The order goes through the same risk checks as a manual one, and is marked as placed by a strategy.
If it is refused, the suggestion stays open with the reason, and you can try again.

## When it suggests what

Klynt keeps track of the real shares bought through each strategy, separately from its paper
shares and from anything else in your account.

- **Buy** when the strategy is buying and holds no real shares.
- **Sell** when the strategy no longer wants shares and real ones are left. This is suggested again
  each day until they are sold. It never offers more than the strategy bought.
- A purchase you missed isn't suggested again at a later price.
- Nothing is suggested while the strategy is paused or a day's prices are missing.

Your results will differ from the paper run: it trades at the open, and you trade when you approve.

Pausing, ending, turning suggestions off and the emergency stop all withdraw a waiting suggestion.
None of them sells real shares, so after ending a strategy, sell those from the Terminal.

## What prevents a double order

- An order's id is saved before the order is created. A second click, or a retry after a crash,
  finds that id and sends nothing new.
- If FYERS doesn't answer, Klynt looks the order up and never sends it again. Until the outcome is
  known, the suggestion can't be approved again.

Suggestions are created in `backend/strategies/runtime/suggestions.py`, which can't reach a broker.
Approvals are in `backend/execution/approvals.py`, the only code that can send a strategy's order live.
