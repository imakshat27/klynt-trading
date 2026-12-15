# **Klynt — Product Requirements Document (PRD)**

**Product:** Klynt\
**Tagline:** Your capital. Your infrastructure. Your intelligence.\
**Version:** 1.0\
**Status:** Proposed\
**Product category:** Financial operating system, algorithmic trading, AI automation\
**Deployment model:** Self-hosted first\
**Target audience:** Retail traders, quantitative traders, developers and AI enthusiasts

# **1. Executive summary**

Klynt is an open-source, self-hostable, AI-native trading and financial intelligence ecosystem that combines traditional manual trading, algorithmic trading, autonomous AI agents, portfolio management, financial research and market intelligence into a unified platform.

Klynt enables users to connect their existing brokerage accounts, trade through a professional trading terminal, create and deploy custom trading algorithms, connect their preferred Large Language Models (LLMs), and automate financial workflows through persistent AI agents.

The platform operates independently on a user's server, allowing trading strategies, market monitoring, notifications and authorized automated workflows to continue even when the user's personal computer is switched off.

Unlike conventional trading platforms, Klynt prioritizes infrastructure ownership, transparency, extensibility, interoperability and user-controlled automation.

Klynt is not a brokerage, an investment advisory service or a guaranteed profit-generating trading bot. It is infrastructure through which users can research, trade, simulate, automate and manage their financial activities.

# **2. Product vision**

## **2.1 Vision statement**

Build the financial operating system for the AI era, where users have complete control over their trading infrastructure, financial data, strategies, automation and artificial intelligence.

## **2.2 Core philosophy**

**Own your infrastructure**

Deploy on hardware or cloud infrastructure of your choice.

**Own your data**

Retain control over portfolio data and trading history.

**Bring your own keys**

Connect your preferred brokers and AI providers.

**Own your strategies**

Create, customize and deploy trading algorithms.

**Choose your intelligence**

Use hosted or locally deployed AI models.

**Control your risk**

Define the boundaries of automated financial actions.

## **2.3 Product positioning**

Klynt aims to combine capabilities associated with professional trading terminals, quantitative trading frameworks, financial intelligence platforms and AI automation systems.

Its central differentiator is that these capabilities share a unified portfolio, execution engine, risk management system and audit trail within user-controlled infrastructure.

# **3. Problem statement**

Existing retail trading ecosystems are fragmented.

A trader may need separate applications for charting, broker execution, backtesting, financial news, portfolio tracking, automation, AI research and notifications.

Common problems include:

- Trading strategies stop when local scripts or computers are switched off.
- Users must manually integrate multiple financial services.
- Custom algorithms require significant infrastructure knowledge.
- Most AI chatbots lack persistent portfolio context.
- Automated trading systems frequently lack transparent decision histories.
- Proprietary platforms restrict extensibility and infrastructure ownership.
- Financial information is rarely converted into structured, portfolio-specific workflows.
- Manual and automated trading often operate in disconnected environments.

Klynt addresses these problems by providing a unified, continuously operating financial infrastructure platform.

# **4. Product objectives**

| ID     | Objective                                                                 |
| ------ | ------------------------------------------------------------------------- |
| OBJ-01 | Enable conventional manual trading through connected brokers.             |
| OBJ-02 | Make algorithmic trading accessible to technical and non-technical users. |
| OBJ-03 | Support persistent, server-side strategy execution.                       |
| OBJ-04 | Integrate provider-independent AI intelligence.                           |
| OBJ-05 | Enable controlled financial automation through AI agents.                 |
| OBJ-06 | Deliver real-time, portfolio-aware financial intelligence.                |
| OBJ-07 | Maintain comprehensive risk controls and auditability.                    |
| OBJ-08 | Provide straightforward self-hosted deployment.                           |
| OBJ-09 | Establish an extensible developer ecosystem.                              |
| OBJ-10 | Avoid mandatory dependency on proprietary Klynt cloud infrastructure.     |

# **5. Target users**

**Retail trader**

Wants a conventional trading experience with charts, watchlists, orders, portfolio tracking and notifications. May have little programming experience.

**Algorithmic trader**

Wants to create, backtest, optimize and continuously execute custom trading strategies.

**AI-first investor**

Wants to interact with financial information conversationally and delegate bounded research, monitoring and trading workflows.

**Developer and self-hosting enthusiast**

Wants programmable APIs, custom integrations, MCP connectivity, plugin development and ownership of infrastructure.

**Advanced portfolio manager**

Wants consolidated portfolio intelligence, exposure analytics, event-driven monitoring and configurable automation.

# **6. Product architecture**

Klynt shall consist of three primary trading modes supported by a shared financial infrastructure.

**Fundamental architectural requirement:** Neither AI agents nor user-created algorithms shall directly access broker credentials or bypass the central order management and risk management systems.

# **7. Application navigation and information architecture**

**K**

## **Klynt**

Overview

Terminal

Portfolio

Orders

Strategy Lab

Backtesting

AI Agents

AI Chat

Intelligence

Automations

Risk Center

Integrations

Activity Logs

Settings

Overview / Demo workspace

Portfolio value

# **₹5,24,830**

+₹8,420 (+1.63%)

Active bots

## **4**

AI agents

## **2**

Trades today

## **12**

Daily P&L

## **₹8.4K**

**System status**

Broker connected

Strategy workers online

Risk engine operational

Market feed connected

**Recent activity**

Momentum bot — Order filled

News agent — Event detected

Risk engine — Order blocked

Conceptual desktop layout with fictional demonstration data.

The interface should resemble a professional financial workspace rather than a conventional chatbot application. Chat should be accessible throughout the platform as a contextual side panel.

# **8. Functional requirements**

Priority conventions used throughout this document:

- **P0:** Essential for the initial release.
- **P1:** Important for the first stable release.
- **P2:** Advanced functionality for subsequent releases.
- **P3:** Long-term ecosystem expansion.

## **8.1 Authentication and onboarding**

Klynt shall provide a guided setup experience that requires minimal infrastructure knowledge after deployment.

| ID      | Requirement                              | Priority |
| ------- | ---------------------------------------- | -------- |
| AUTH-01 | Initial administrator account creation   | P0       |
| AUTH-02 | Secure email/password authentication     | P0       |
| AUTH-03 | Guided first-time setup wizard           | P0       |
| AUTH-04 | Paper trading without broker credentials | P0       |
| AUTH-05 | Broker connection and verification       | P0       |
| AUTH-06 | AI provider configuration and testing    | P0       |
| AUTH-07 | Session management                       | P0       |
| AUTH-08 | Two-factor authentication                | P1       |
| AUTH-09 | Role-based access control                | P1       |
| AUTH-10 | Passkey authentication                   | P2       |
| AUTH-11 | Multiple isolated user workspaces        | P2       |

### **Onboarding flow**

1. Deploy Klynt on a server using Docker Compose.
2. Create the administrator account.
3. Select paper trading or connect a brokerage account.
4. Configure an AI provider or skip AI setup.
5. Configure global risk management rules.
6. Connect preferred notification channels.
7. Access the trading dashboard.

AI functionality must remain optional. Users should be able to use Klynt purely as a trading and algorithmic execution platform.

## **8.2 Dashboard**

The dashboard shall provide a consolidated overview of the user's financial activities and infrastructure health.

| ID      | Requirement                         | Priority |
| ------- | ----------------------------------- | -------- |
| DASH-01 | Total portfolio valuation           | P0       |
| DASH-02 | Realized and unrealized profit/loss | P0       |
| DASH-03 | Active positions and holdings       | P0       |
| DASH-04 | Available funds and margins         | P0       |
| DASH-05 | Active trading algorithms           | P0       |
| DASH-06 | Recent orders and executions        | P0       |
| DASH-07 | Broker and data-feed health         | P0       |
| DASH-08 | Portfolio performance chart         | P1       |
| DASH-09 | Active AI agent status              | P1       |
| DASH-10 | Portfolio-specific news feed        | P2       |
| DASH-11 | Customizable dashboard widgets      | P2       |
| DASH-12 | Multiple saved dashboard layouts    | P2       |

Users shall be able to pause automated strategies and access emergency risk controls directly from the dashboard.

## **8.3 Manual trading terminal**

The trading terminal shall allow users to trade conventionally without requiring interaction with AI or automated strategies.

[Webull Brasil Desktop - Powerful, Customizable Desktop Trading Experience](https://images.openai.com/static-rsc-4/760VHv8tbAcvAh3ZVanplQVcM1IfEeXHFzOmxgMZhy8VulJebxp39NtImi0BJ-BuwN3-7HsWs4YXMtXeUMBlAIACgM7sEXDT_gnpobXrLGV_9l4tKbo61cZTW9L7YD-BoVw7Pd9Yd4BlL0GZ-68nSnEsPQtlPO5YqJ3Yex_7U20?purpose=inline)

[webull.com.br](https://www.webull.com.br/en/plataformas-de-negociacao/dektop-app?utm_source=chatgpt.com)

Visual reference for the intended trading terminal experience.

| ID      | Requirement                                  | Priority |
| ------- | -------------------------------------------- | -------- |
| TERM-01 | Instrument and stock search                  | P0       |
| TERM-02 | Real-time or available delayed price updates | P0       |
| TERM-03 | Interactive candlestick charts               | P0       |
| TERM-04 | Multiple chart timeframes                    | P0       |
| TERM-05 | Watchlist creation and management            | P0       |
| TERM-06 | Market orders                                | P0       |
| TERM-07 | Limit orders                                 | P0       |
| TERM-08 | Stop-loss orders where supported             | P0       |
| TERM-09 | Order modification and cancellation          | P0       |
| TERM-10 | Position closing                             | P0       |
| TERM-11 | Trading quantity and price validation        | P0       |
| TERM-12 | Technical indicator overlays                 | P1       |
| TERM-13 | Market depth and order book                  | P1       |
| TERM-14 | Chart drawing tools                          | P1       |
| TERM-15 | Price alerts                                 | P1       |
| TERM-16 | Multiple synchronized charts                 | P2       |
| TERM-17 | Options chain visualization                  | P2       |
| TERM-18 | Advanced derivatives analytics               | P3       |

All trading capabilities shall be dependent on the connected broker's supported features.

### **Order lifecycle**

Orders must be reconciled against actual broker records. A timed-out API request must not be treated automatically as a failed order or blindly retried.

## **8.4 Broker integration system**

Klynt shall provide a standardized broker abstraction layer rather than directly coupling the application to one broker.

Potential integrations:

| Broker                   | Target market     | Proposed release  |
| ------------------------ | ----------------- | ----------------- |
| Internal paper broker    | Simulated markets | MVP               |
| Zerodha Kite             | India             | Candidate for MVP |
| Dhan                     | India             | Candidate for MVP |
| Upstox                   | India             | Future            |
| Alpaca                   | US markets        | Future            |
| Interactive Brokers      | Global markets    | Future            |
| Cryptocurrency exchanges | Crypto markets    | Future            |

The initial live broker shall be selected after evaluating API capabilities, automation restrictions, market data availability and authentication requirements.

### **Broker interface**

```
class BrokerAdapter:    def connect(self): ...    def disconnect(self): ...    def get_account(self): ...    def get_funds(self): ...    def get_holdings(self): ...    def get_positions(self): ...    def get_orders(self): ...    def get_quote(self, symbol): ...    def place_order(self, order): ...    def modify_order(self, order_id, changes): ...    def cancel_order(self, order_id): ...    def subscribe_market_data(self, symbols): ...    def get_capabilities(self): ...
```

### **Functional requirements**

| ID     | Requirement                              | Priority |
| ------ | ---------------------------------------- | -------- |
| BRK-01 | Encrypted broker credential storage      | P0       |
| BRK-02 | Connection and authentication validation | P0       |
| BRK-03 | Broker capability detection              | P0       |
| BRK-04 | Automatic position reconciliation        | P0       |
| BRK-05 | Session-expiry detection                 | P0       |
| BRK-06 | Rate-limit handling                      | P0       |
| BRK-07 | Connection-health monitoring             | P0       |
| BRK-08 | Safe reconnect and state recovery        | P0       |
| BRK-09 | Multiple broker integrations             | P1       |
| BRK-10 | Consolidated multi-broker portfolios     | P2       |
| BRK-11 | Third-party broker plugin SDK            | P2       |

Klynt must never circumvent a broker's authentication requirements or regulatory restrictions.

## **8.5 Portfolio management**

The portfolio module shall aggregate financial positions, holdings, cash balances and historical performance.

| ID      | Requirement                            | Priority |
| ------- | -------------------------------------- | -------- |
| PORT-01 | Current holdings and positions         | P0       |
| PORT-02 | Realized and unrealized P&L            | P0       |
| PORT-03 | Average acquisition cost               | P0       |
| PORT-04 | Trading history                        | P0       |
| PORT-05 | Portfolio valuation                    | P0       |
| PORT-06 | Asset allocation analysis              | P1       |
| PORT-07 | Strategy-wise performance attribution  | P1       |
| PORT-08 | Portfolio performance over time        | P1       |
| PORT-09 | Sector concentration analysis          | P1       |
| PORT-10 | Benchmark comparison                   | P1       |
| PORT-11 | Dividend and corporate-action tracking | P2       |
| PORT-12 | Portfolio risk analytics               | P2       |
| PORT-13 | Multi-currency portfolio accounting    | P2       |
| PORT-14 | Tax-oriented transaction exports       | P2       |
| PORT-15 | Portfolio rebalancing workflows        | P2       |

### **Example portfolio analytics**

Illustrative portfolio

# **₹5,00,000**

Total return

## **+12.8%**

Maximum drawdown

## **−6.4%**

Cash

Consumer goods

Energy

Financial services

Technology

Portfolio allocation by sector

The user must be able to identify whether each trade originated from manual activity, a deterministic strategy, an AI agent or an external broker action.

# **9. Algorithmic trading**

Algorithmic trading is one of Klynt's foundational capabilities.

The system shall support multiple ways of creating trading algorithms while maintaining a standardized execution model.

## **9.1 Strategy creation methods**

**Template-based strategies**

Users choose a prebuilt algorithm, configure parameters and deploy it without writing code.

Target: Beginners and intermediate traders · P0

**Custom Python strategies**

Developers implement their own trading logic using Klynt's Strategy SDK.

Target: Developers and quantitative traders · P0

**Visual strategy builder**

Users connect triggers, indicators, conditions and actions using a node-based editor.

Target: Non-programmers · P2

**AI-assisted strategy creation**

Users describe trading logic in natural language. AI produces a reviewable, testable strategy draft.

Target: All users · P1

## **9.2 Prebuilt strategy library**

| Strategy               | Configurable parameters                 |
| ---------------------- | --------------------------------------- |
| SMA crossover          | Fast period, slow period, timeframe     |
| EMA crossover          | EMA periods, confirmation conditions    |
| RSI reversal           | Period, entry threshold, exit threshold |
| MACD crossover         | Fast, slow and signal periods           |
| Bollinger Bands        | Period, standard deviation              |
| Opening range breakout | Opening window, breakout threshold      |
| VWAP strategy          | Timeframe, deviation thresholds         |
| Momentum strategy      | Lookback period, momentum threshold     |
| Mean reversion         | Lookback period, deviation threshold    |
| Portfolio rebalancing  | Target allocations, rebalance frequency |
| Dollar-cost averaging  | Amount, frequency, asset                |

Each prebuilt strategy shall include a description, parameter documentation, required data, known limitations, sample backtest and risk considerations.

Inclusion in the library must not imply that a strategy is profitable.

## **9.3 Strategy configuration interface**

## **Create strategy instance**

Interactive product conceptStrategy templateEMA Crossover

Instrument

Timeframe15m

Fast period

Slow period

Allocated capital (₹)

Illustrative maximum risk per trade

**1.0%**

Risk budget: ₹500. Actual losses can exceed this budget.Execution mode

Paper trading

Shadow mode

Live trading — authorization required

&#x20;Export configuration

## **9.4 Custom strategy SDK**

Klynt shall provide a documented Python interface for custom strategies.

Example conceptual implementation:

```
from klynt.sdk import Strategy, Parameterclass EMACrossover(Strategy):    fast_period = Parameter(int, default=9)    slow_period = Parameter(int, default=21)    def on_start(self, ctx):        ctx.log("Strategy initialized")    def on_candle(self, ctx, candle):        fast = ctx.indicators.ema(self.fast_period)        slow = ctx.indicators.ema(self.slow_period)        if fast.crossed_above(slow):            ctx.orders.propose_buy(                symbol=candle.symbol,                quantity=1            )        elif fast.crossed_below(slow):            ctx.orders.propose_close(                symbol=candle.symbol            )    def on_order_update(self, ctx, order):        ctx.log(order.status)    def on_stop(self, ctx):        ctx.log("Strategy stopped")
```

This is a proposed SDK interface, not an existing implemented package.

The SDK shall expose standardized interfaces for market data, technical indicators, portfolio state, orders, strategy parameters, persistent storage, lifecycle events, logging and notifications.

### **Strategy isolation**

Custom strategies must execute inside isolated environments. They shall have restricted filesystem access, network permissions, memory limits, CPU limits and execution deadlines.

Broker credentials and AI-provider credentials must never be injected into user-created strategy code.

## **9.5 Strategy lifecycle**

Running strategies may transition into paused, stopped, degraded, failed or risk-blocked states.

Every deployed instance shall reference an immutable strategy version.

## **9.6 Strategy execution requirements**

| ID      | Requirement                          | Priority |
| ------- | ------------------------------------ | -------- |
| ALGO-01 | Prebuilt strategy templates          | P0       |
| ALGO-02 | Custom Python strategy support       | P0       |
| ALGO-03 | Configurable strategy parameters     | P0       |
| ALGO-04 | Start, pause and stop controls       | P0       |
| ALGO-05 | Persistent server-side execution     | P0       |
| ALGO-06 | Strategy-specific capital allocation | P0       |
| ALGO-07 | Strategy execution logs              | P0       |
| ALGO-08 | Isolated strategy workers            | P0       |
| ALGO-09 | Recovery after server restart        | P0       |
| ALGO-10 | Strategy version history             | P1       |
| ALGO-11 | Multiple concurrent strategies       | P1       |
| ALGO-12 | Scheduled strategy execution         | P1       |
| ALGO-13 | Import/export strategy definitions   | P1       |
| ALGO-14 | Visual strategy builder              | P2       |
| ALGO-15 | Webhook-triggered strategies         | P2       |
| ALGO-16 | Strategy parameter optimization      | P2       |
| ALGO-17 | Community strategy marketplace       | P3       |

# **10. Backtesting and simulation**

Users shall be able to evaluate historical strategy behavior before deploying automated trading strategies.

## **10.1 Backtesting capabilities**

| ID    | Requirement                        | Priority |
| ----- | ---------------------------------- | -------- |
| BT-01 | Historical market data retrieval   | P0       |
| BT-02 | Configurable historical date range | P0       |
| BT-03 | Initial capital configuration      | P0       |
| BT-04 | Transaction-cost modeling          | P0       |
| BT-05 | Slippage modeling                  | P0       |
| BT-06 | Trade-by-trade execution history   | P0       |
| BT-07 | Performance metrics                | P0       |
| BT-08 | Equity curve visualization         | P0       |
| BT-09 | Drawdown visualization             | P0       |
| BT-10 | Benchmark comparison               | P1       |
| BT-11 | Strategy comparison                | P1       |
| BT-12 | Parameter optimization             | P2       |
| BT-13 | Walk-forward testing               | P2       |
| BT-14 | Monte Carlo simulation             | P2       |
| BT-15 | Historical market replay           | P2       |
| BT-16 | Multi-asset strategy simulation    | P2       |

## **10.2 Backtesting results**

**EMA Crossover — Sample backtest**

Simulated

Initial capital

## **₹1,00,000**

Ending capital

## **₹1,24,600**

Total return

## **+24.6%**

Maximum drawdown

## **−8.2%**

Win rate

## **58%**

Total trades

## **142**

Sharpe ratio

## **1.42**

Profit factor

## **1.68**

**Equity curve**

StrategyBenchmark

₹97.5K₹105K₹112.5K₹120K₹127.5KJanFebMarAprMayJunJulAugSepOctNovDec

All results are fictional and demonstrate the intended reporting interface.

## **10.3 Backtesting correctness**

The engine shall account for look-ahead bias, survivorship bias, missing historical data, corporate actions, execution delays, liquidity constraints, brokerage fees and applicable transaction costs.

Where reliable simulation data is unavailable, the system shall disclose the limitation.

The same strategy definition should be usable in backtesting, paper trading and live execution with minimal modification.

## **10.4 Execution environments**

| Mode          | Market data          | Real orders | Real capital |
| ------------- | -------------------- | ----------- | ------------ |
| Backtesting   | Historical           | No          | No           |
| Market replay | Historical, replayed | No          | No           |
| Paper trading | Live or delayed      | No          | No           |
| Shadow mode   | Live or delayed      | No          | No           |
| Live trading  | Live                 | Yes         | Yes          |

Shadow mode shall allow an algorithm or AI agent to operate alongside the actual portfolio without submitting real orders.

Paper and live environments must have clearly distinguishable interfaces and separate account state.

# **11. AI chatbot and intelligence layer**

## **11.1 Bring Your Own Key (BYOK)**

Klynt shall provide a provider-independent AI integration layer.

Supported provider targets include OpenAI, Anthropic, Google Gemini, OpenRouter, Groq, Ollama and custom OpenAI-compatible endpoints.

| ID    | Requirement                                 | Priority |
| ----- | ------------------------------------------- | -------- |
| AI-01 | User-configurable inference API credentials | P0       |
| AI-02 | Configurable model selection                | P0       |
| AI-03 | Connection verification                     | P0       |
| AI-04 | Streaming responses                         | P0       |
| AI-05 | Tool calling                                | P0       |
| AI-06 | Persistent conversation history             | P0       |
| AI-07 | Portfolio-aware context                     | P0       |
| AI-08 | Strategy-aware context                      | P1       |
| AI-09 | Inference usage tracking                    | P1       |
| AI-10 | Per-agent model configuration               | P1       |
| AI-11 | Inference budget limits                     | P1       |
| AI-12 | Local model support                         | P1       |
| AI-13 | Configurable model fallback                 | P2       |
| AI-14 | Multi-model comparisons                     | P2       |

The user shall retain control over what data is sent to external inference providers.

Self-hosting Klynt does not automatically make external LLM inference private. Local inference shall be available for users who require stronger data privacy.

## **11.2 Contextual chatbot**

The chatbot should be accessible throughout Klynt through a dedicated workspace and a contextual side panel.

Example requests:

| User request                               | Expected capability                      |
| ------------------------------------------ | ---------------------------------------- |
| "How is my portfolio performing?"          | Retrieve and summarize portfolio data    |
| "Why did my bot buy this stock?"           | Inspect recorded decision evidence       |
| "Compare my active strategies."            | Retrieve strategy performance            |
| "Create an EMA crossover strategy."        | Generate a strategy draft                |
| "Backtest this strategy for two years."    | Submit a backtesting job                 |
| "Notify me when my portfolio drops by 3%." | Configure an alert                       |
| "Pause all my trading bots."               | Execute an authorized control action     |
| "What changed in my portfolio today?"      | Generate an activity report              |
| "What news affects my holdings?"           | Retrieve portfolio-relevant intelligence |

## **11.3 Proposed chatbot experience**

**Klynt AI**

Connected model

Why did my momentum bot sell INFY today?

Retrieved trade history

Inspected strategy execution logs

Your Momentum Bot closed its simulated INFY position because the configured exit conditions were satisfied.

Strategy

Momentum v1.3

Action

Sell 10 shares

Trigger

Momentum reversal

Realized P&L

+₹420

Risk validation

Passed

The decision originated from your deterministic strategy, rather than an AI-generated trading decision.

Fictional conversation illustrating tool-grounded financial explanations.

## **11.4 AI permissions**

AI access shall be controlled through explicit permission scopes.

| Permission          | Capability                                           |
| ------------------- | ---------------------------------------------------- |
| `portfolio:read`    | Access portfolio data                                |
| `market:read`       | Retrieve market information                          |
| `news:read`         | Retrieve financial intelligence                      |
| `strategy:read`     | Inspect strategy definitions                         |
| `strategy:draft`    | Generate strategy drafts                             |
| `backtest:execute`  | Run historical simulations                           |
| `paper:trade`       | Submit simulated orders                              |
| `live:propose`      | Propose live orders                                  |
| `live:execute`      | Submit orders under approved policy, where permitted |
| `automation:manage` | Manage authorized workflows                          |
| `risk:read`         | Inspect risk configurations                          |

AI agents shall not be able to grant themselves permissions, increase their allocated capital, disable risk controls, retrieve raw credentials or modify their own authorization policies.

# **12. Model Context Protocol (MCP)**

MCP shall serve as a standardized integration interface between Klynt and compatible AI clients.

Klynt should expose financial information and bounded actions through an independently deployable MCP server.

## **12.1 MCP tools**

| Tool                    | Description                     |
| ----------------------- | ------------------------------- |
| `get_portfolio`         | Retrieve consolidated portfolio |
| `get_positions`         | Retrieve active positions       |
| `get_holdings`          | Retrieve investments            |
| `get_quote`             | Retrieve instrument price       |
| `get_historical_data`   | Retrieve historical market data |
| `get_indicators`        | Calculate technical indicators  |
| `get_market_news`       | Retrieve financial news         |
| `list_strategies`       | List available strategies       |
| `create_strategy_draft` | Generate strategy definition    |
| `run_backtest`          | Submit backtesting job          |
| `get_backtest_results`  | Retrieve simulation results     |
| `deploy_strategy`       | Activate an authorized strategy |
| `pause_strategy`        | Pause a strategy instance       |
| `propose_order`         | Create a proposed order         |
| `place_paper_order`     | Submit simulated order          |
| `get_trade_history`     | Inspect trading activity        |
| `get_risk_exposure`     | Retrieve current exposure       |
| `create_alert`          | Configure notification trigger  |
| `get_system_status`     | Inspect service health          |

## **12.2 MCP resources**

```
portfolio://summary
portfolio://holdings
portfolio://positions
market://quotes/{symbol}
strategy://definitions/{id}
strategy://instances/{id}
backtest://results/{id}
risk://current
system://health
```

## **12.3 MCP security requirements**

MCP tools must use strict input schemas, scoped authorization, rate limiting, audit logging and the same validation mechanisms as the primary application API.

Remote MCP connectivity must be authenticated. Read-only tools shall be enabled by default for external clients.

MCP shall not be responsible for autonomous scheduling, persistent execution or risk enforcement.

# **13. Autonomous AI agents**

AI agents represent persistent, goal-oriented financial workflows that operate independently of active chat sessions.

Unlike conventional chatbots, agents shall have defined objectives, memory, permissions, triggers, allocated resources and an execution lifecycle.

## **13.1 Agent types**

| Agent                 | Responsibility                                 |
| --------------------- | ---------------------------------------------- |
| Research agent        | Company research and fundamental analysis      |
| Portfolio agent       | Portfolio monitoring and exposure analysis     |
| News agent            | Detect and summarize relevant financial events |
| Technical agent       | Evaluate market data and indicators            |
| Strategy agent        | Create and evaluate trading strategies         |
| Risk monitoring agent | Identify emerging risk conditions              |
| Trading agent         | Generate bounded trading decisions             |
| Reporting agent       | Deliver scheduled performance summaries        |
| Custom agent          | Execute user-defined financial workflows       |

## **13.2 Agent creation interface**

## **Create an AI agent**

Interactive configuration conceptAgent name

Objective and instructions

Monitor my portfolio, identify material risks and evaluate market events affecting my holdings.

Inference providerWorkspace default

Activation trigger

Event-driven

Every 15 minutes

Every hour

Daily

Agent authority

Research and notifications only

Autonomous paper trading

Live orders requiring approval

Bounded live automation, where permitted

Maximum inference budget (USD/day)

Export agent configuration

## **13.3 Agent decision pipeline**

## **13.4 Structured decision format**

AI trading decisions must be represented using structured data rather than free-form instructions.

```
{
  "agent_id": "agent_001",
  "decision_id": "decision_00821",
  "instrument": "EXAMPLE_INSTRUMENT",
  "action": "PROPOSE_BUY",
  "quantity": 5,
  "order_type": "LIMIT",
  "limit_price": 100.0,
  "confidence": 0.72,
  "rationale": "Configured conditions were satisfied.",
  "evidence_ids": [
    "market_event_104",
    "indicator_snapshot_220"
  ],
  "expires_in_seconds": 60,
  "execution_mode": "paper"
}
```

The quantity, price, execution mode and other financial parameters must be independently validated.

Model-reported confidence shall not be interpreted as a calibrated probability of profitable execution.

## **13.5 Agent persistence and recovery**

Agents shall retain structured state, previous decisions, relevant observations, pending approvals, configured objectives, tool-call history and resource usage.

Following a server restart, agents shall recover from durable state without blindly replaying previously submitted financial actions.

An agent that cannot obtain reliable market data, authorization or required context must abstain from submitting new orders.

## **13.6 Agent functional requirements**

| ID     | Requirement                           | Priority |
| ------ | ------------------------------------- | -------- |
| AGT-01 | Persistent background agent execution | P1       |
| AGT-02 | Configurable objectives               | P1       |
| AGT-03 | Agent-specific permissions            | P1       |
| AGT-04 | Scheduled activation                  | P1       |
| AGT-05 | Autonomous paper trading              | P1       |
| AGT-06 | Decision and evidence logging         | P1       |
| AGT-07 | Agent pause and stop controls         | P1       |
| AGT-08 | Inference spending limits             | P1       |
| AGT-09 | Human approval workflows              | P1       |
| AGT-10 | Event-driven activation               | P2       |
| AGT-11 | Policy-bounded live automation        | P2       |
| AGT-12 | Multi-agent collaboration             | P2       |
| AGT-13 | Historical agent evaluation           | P2       |
| AGT-14 | Agent performance comparisons         | P3       |

# **14. Financial intelligence and news engine**

The intelligence engine shall transform external financial information into structured, portfolio-relevant events.

## **14.1 Information sources**

Potential sources include exchange announcements, regulatory filings, company disclosures, earnings reports, licensed financial news APIs, RSS feeds, economic calendars, corporate actions, market prices and macroeconomic indicators.

Social-media monitoring may be added later as a lower-trust information source.

## **14.2 Intelligence processing pipeline**

## **14.3 Event categories**

| Event type       | Example                             |
| ---------------- | ----------------------------------- |
| Earnings         | Quarterly financial results         |
| Corporate action | Dividend, split, buyback            |
| Regulatory       | New industry regulations            |
| Macroeconomic    | Interest rate decisions             |
| Management       | Leadership changes                  |
| Market anomaly   | Unusual volatility or volume        |
| Sector event     | Industry-wide developments          |
| Credit event     | Rating downgrade                    |
| Geopolitical     | Material international developments |
| Portfolio event  | Concentration or exposure threshold |

## **14.4 Example intelligence event**

Hypothetical financial event

## **Major company announces earnings below expectations**

Event category

Earnings

Portfolio relevance

High

Affected exposure

₹75,000

**AI assessment**

The event may affect the company's near-term valuation. Existing portfolio exposure should be reviewed against updated financial information and the user's risk policy.

**Workflow activity**

&#x20;Event ingested

&#x20;Portfolio exposure identified

&#x20;Research agent activated

&#x20;Awaiting further evaluation

The platform must not assume that negative news means sell or positive news means buy. News interpretation shall incorporate evidence quality, uncertainty, market context and portfolio exposure.

## **14.5 Intelligence requirements**

| ID     | Requirement                        | Priority |
| ------ | ---------------------------------- | -------- |
| INT-01 | Configurable information providers | P2       |
| INT-02 | News ingestion pipeline            | P2       |
| INT-03 | Duplicate detection                | P2       |
| INT-04 | Source attribution                 | P2       |
| INT-05 | Company and ticker identification  | P2       |
| INT-06 | Portfolio relevance scoring        | P2       |
| INT-07 | Event categorization               | P2       |
| INT-08 | Financial news summarization       | P2       |
| INT-09 | Event-triggered agent activation   | P2       |
| INT-10 | Earnings and economic calendar     | P2       |
| INT-11 | Multi-source verification          | P2       |
| INT-12 | Historical news search             | P2       |
| INT-13 | Sentiment analysis                 | P3       |
| INT-14 | Financial knowledge graph          | P3       |

# **15. Automation engine**

Klynt shall provide event-driven automation capabilities beyond trading algorithms.

The automation engine should eventually function as a financial workflow builder.

## **15.1 Supported triggers**

| Trigger category | Examples                               |
| ---------------- | -------------------------------------- |
| Market           | Price threshold, volatility, volume    |
| Technical        | RSI crossing, moving average crossover |
| Portfolio        | Exposure limit, P&L threshold          |
| News             | Relevant corporate announcement        |
| Schedule         | Market open, hourly, daily             |
| Strategy         | Strategy failure or signal generation  |
| Agent            | Decision generated                     |
| Broker           | Order filled, rejected or cancelled    |
| System           | Service offline, credentials expired   |
| Webhook          | External authorized event              |

## **15.2 Supported actions**

Actions shall include sending notifications, invoking research agents, starting backtests, generating reports, pausing strategies, creating order proposals, requesting human approval and submitting policy-authorized orders.

## **15.3 Example workflow**

Automations shall have execution limits, deduplication, retry policies and safeguards against recursive triggering.

# **16. Risk management system**

The risk engine is a mandatory component of Klynt.

It shall operate independently of the chatbot, LLM provider, algorithmic strategy and user-defined automation.

## **16.1 Risk-control hierarchy**

**Global account policy**

Maximum account exposure, loss limits and emergency controls

**Broker and market restrictions**

Permitted instruments, order types, sessions and available funds

**Strategy or agent policy**

Allocated capital, instrument allowlist and trading authority

**Individual order validation**

Quantity, price, freshness, duplicate detection and projected exposure

Order eligible for submission only after all checks pass

## **16.2 Risk controls**

| ID      | Requirement                            | Priority |
| ------- | -------------------------------------- | -------- |
| RISK-01 | Maximum order quantity                 | P0       |
| RISK-02 | Maximum order value                    | P0       |
| RISK-03 | Maximum position exposure              | P0       |
| RISK-04 | Maximum daily loss threshold           | P0       |
| RISK-05 | Strategy-specific capital limits       | P0       |
| RISK-06 | Instrument allowlists and blocklists   | P0       |
| RISK-07 | Market-session validation              | P0       |
| RISK-08 | Stale market-data protection           | P0       |
| RISK-09 | Duplicate-order prevention             | P0       |
| RISK-10 | Global emergency stop                  | P0       |
| RISK-11 | Available funds and margin validation  | P0       |
| RISK-12 | Maximum order submission frequency     | P0       |
| RISK-13 | Price deviation validation             | P0       |
| RISK-14 | Maximum portfolio drawdown threshold   | P1       |
| RISK-15 | Sector concentration limits            | P1       |
| RISK-16 | Leverage restrictions                  | P1       |
| RISK-17 | Correlation and concentration analysis | P2       |
| RISK-18 | Volatility-based controls              | P2       |
| RISK-19 | Portfolio stress testing               | P2       |

## **16.3 Risk Center**

## **Risk Center**

Illustrative account configuration

Daily loss utilization

₹320 / ₹1,000

Automated capital allocation

₹75,000 / ₹1,00,000

Maximum position exposure

₹12,000 / ₹25,000

Daily order count

24 / 50

**Risk engine operational**

**Emergency stop**

Disable new automated orders and initiate configured cancellation procedures.

## **16.4 Emergency behavior**

The global emergency stop shall block new automated orders, pause affected strategies and agents, attempt cancellation of eligible pending orders, notify the user and record the initiating event.

Closing existing positions shall be a separate explicitly configured operation. The system must not automatically assume that liquidating all positions is always the safest action.

Risk thresholds and stop-loss orders are not guarantees of maximum losses, particularly during gaps, illiquidity, disconnections or broker failures.

# **17. Notification system**

Notifications are essential because Klynt is designed to operate while users are away.

## **17.1 Notification channels**

| Channel                   | Priority |
| ------------------------- | -------- |
| In-app notifications      | P0       |
| Telegram                  | P0       |
| Email through SMTP        | P1       |
| Generic webhooks          | P1       |
| Discord                   | P1       |
| ntfy                      | P1       |
| Mobile push notifications | P2       |
| SMS                       | P2       |

## **17.2 Notification categories**

Users shall receive configurable notifications for executed orders, rejected orders, failed strategies, triggered risk controls, AI decisions, pending approvals, broker disconnections, authentication expiry, server health issues, significant financial events and daily performance summaries.

## **17.3 Notification examples**

**Trade executed**

Paper mode

**BUY — EXAMPLE STOCK**

Quantity

10

Fill price

₹250.00

Executed by

Momentum Bot

Risk validation

Passed

**Risk protection triggered**

A proposed order was rejected because it exceeded the strategy's configured capital allocation.

**Broker connection lost**

Automated order submissions have been suspended pending reconnection and reconciliation.

Notification delivery failures shall be logged and retried where appropriate. Financial execution must not depend on successful notification delivery.

# **18. Audit logs and explainability**

Every significant financial or administrative action shall generate an auditable event.

The platform shall record:

| Field              | Purpose                                   |
| ------------------ | ----------------------------------------- |
| Event ID           | Unique event identification               |
| Timestamp          | When the event occurred                   |
| Actor              | User, strategy, agent or system           |
| Action             | Operation performed                       |
| Input              | Relevant validated parameters             |
| Evidence           | Associated market data and source records |
| Strategy version   | Exact deployed strategy                   |
| Model identifier   | AI model used, when applicable            |
| Decision rationale | Recorded explanation                      |
| Risk result        | Checks passed or failed                   |
| Approval record    | Authorization details                     |
| Broker response    | Actual submission and execution outcome   |
| Correlation ID     | Connect related system events             |

Users shall be able to search, filter and export audit logs.

Klynt should provide concise decision explanations grounded in recorded evidence and tool outputs, rather than claiming access to a model's private internal reasoning.

# **19. Technical architecture**

## **19.1 Recommended technology stack**

| Layer                    | Proposed technology                                 |
| ------------------------ | --------------------------------------------------- |
| Web application          | Next.js, TypeScript                                 |
| UI components            | Tailwind CSS, shadcn/ui                             |
| Financial charts         | TradingView Lightweight Charts                      |
| Visual strategy editor   | React Flow                                          |
| Mobile application       | React Native / Expo                                 |
| Backend API              | Python, FastAPI                                     |
| Validation               | Pydantic                                            |
| Database access          | SQLAlchemy                                          |
| Database migrations      | Alembic                                             |
| Strategy engine          | Custom event-driven Python runtime                  |
| Technical indicators     | NumPy, TA-Lib                                       |
| Backtesting              | VectorBT or Backtrader, with suitability evaluation |
| Primary database         | PostgreSQL                                          |
| Time-series extension    | TimescaleDB, if justified                           |
| Cache                    | Redis                                               |
| Event processing         | Redis Streams initially                             |
| Background jobs          | Celery or equivalent worker system                  |
| AI gateway               | LiteLLM or custom provider adapters                 |
| MCP server               | FastMCP                                             |
| Real-time communications | WebSockets                                          |
| Durable workflows        | Temporal, optional future addition                  |
| Containerization         | Docker                                              |
| Deployment               | Docker Compose                                      |
| Reverse proxy            | Caddy                                               |
| Observability            | OpenTelemetry, Prometheus, Grafana                  |
| Continuous integration   | GitHub Actions                                      |

These are proposed implementation choices, not mandatory dependencies. Framework compatibility, licenses and current capabilities should be evaluated during implementation.

## **19.2 Architectural approach**

Start with a **modular monolith supported by isolated background workers**, rather than a large microservice architecture.

## **19.3 Backend service responsibilities**

| Service             | Responsibility                                     |
| ------------------- | -------------------------------------------------- |
| API service         | Client requests and domain operations              |
| Execution service   | Central order submission and reconciliation        |
| Market data worker  | Streaming quotes and historical data               |
| Strategy worker     | Deterministic algorithm execution                  |
| Backtest worker     | Historical simulation                              |
| Agent worker        | AI inference and persistent agent workflows        |
| Intelligence worker | News ingestion and event processing                |
| Notification worker | Outbound alerts                                    |
| Scheduler           | Scheduled jobs and agent activation                |
| Risk engine         | Independent authorization and financial validation |

Latency-sensitive strategy execution shall never depend on a synchronous LLM response.

# **20. Database design**

## **20.1 Core entities**

| Entity               | Purpose                       |
| -------------------- | ----------------------------- |
| `users`              | User identity                 |
| `workspaces`         | Isolated account environments |
| `broker_connections` | Broker configuration          |
| `broker_accounts`    | Broker account metadata       |
| `instruments`        | Financial instrument registry |
| `watchlists`         | User watchlists               |
| `market_candles`     | Historical OHLCV data         |
| `portfolios`         | Portfolio definitions         |
| `holdings`           | Asset holdings                |
| `positions`          | Active trading positions      |
| `orders`             | Order lifecycle               |
| `executions`         | Individual trade fills        |
| `strategies`         | Strategy definitions          |
| `strategy_versions`  | Immutable strategy versions   |
| `strategy_instances` | Deployed trading bots         |
| `strategy_state`     | Persistent runtime state      |
| `backtest_runs`      | Simulation metadata           |
| `backtest_trades`    | Simulated trades              |
| `backtest_metrics`   | Performance metrics           |
| `ai_providers`       | AI provider configuration     |
| `agents`             | Agent definitions             |
| `agent_runs`         | Individual agent executions   |
| `agent_decisions`    | Structured AI decisions       |
| `conversations`      | Chat sessions                 |
| `messages`           | Conversation history          |
| `tool_calls`         | AI tool execution records     |
| `news_articles`      | Ingested news metadata        |
| `financial_events`   | Normalized market events      |
| `risk_policies`      | Financial restrictions        |
| `risk_violations`    | Blocked actions               |
| `approvals`          | Human authorization records   |
| `automations`        | User-defined workflows        |
| `notifications`      | Notification records          |
| `audit_events`       | System activity history       |
| `outbox_events`      | Durable event publication     |

## **20.2 Core relationships**

Simplified logical entity relationship diagram. Full schema constraints will be defined during engineering design.

Financial quantities shall use appropriate decimal or fixed-point representations rather than imprecise binary floating-point arithmetic for accounting and order validation.

All stored timestamps shall use UTC, with exchange-local timestamps presented where appropriate.

# **21. API design**

The platform shall expose a versioned REST API, real-time WebSocket connections and an MCP interface.

## **21.1 REST endpoints**

| Method | Endpoint                         | Purpose                     |
| ------ | -------------------------------- | --------------------------- |
| POST   | `/api/v1/auth/login`             | Authenticate                |
| GET    | `/api/v1/portfolio`              | Portfolio summary           |
| GET    | `/api/v1/positions`              | Active positions            |
| GET    | `/api/v1/holdings`               | Holdings                    |
| GET    | `/api/v1/instruments`            | Search instruments          |
| GET    | `/api/v1/market/candles`         | Historical data             |
| GET    | `/api/v1/orders`                 | Retrieve orders             |
| POST   | `/api/v1/orders`                 | Submit order                |
| PATCH  | `/api/v1/orders/{id}`            | Modify order                |
| POST   | `/api/v1/orders/{id}/cancel`     | Cancel order                |
| POST   | `/api/v1/strategies`             | Create strategy             |
| GET    | `/api/v1/strategies`             | List strategies             |
| POST   | `/api/v1/strategies/{id}/deploy` | Deploy strategy             |
| POST   | `/api/v1/instances/{id}/pause`   | Pause instance              |
| POST   | `/api/v1/instances/{id}/stop`    | Stop instance               |
| POST   | `/api/v1/backtests`              | Run backtest                |
| GET    | `/api/v1/backtests/{id}`         | Get backtest result         |
| POST   | `/api/v1/chat/messages`          | Submit chat message         |
| POST   | `/api/v1/agents`                 | Create agent                |
| POST   | `/api/v1/agents/{id}/start`      | Activate agent              |
| POST   | `/api/v1/agents/{id}/stop`       | Stop agent                  |
| GET    | `/api/v1/news`                   | Retrieve intelligence       |
| GET    | `/api/v1/risk`                   | Retrieve risk configuration |
| POST   | `/api/v1/risk/emergency-stop`    | Emergency stop              |
| GET    | `/api/v1/audit`                  | Retrieve audit records      |
| GET    | `/api/v1/system/health`          | Service health              |

## **21.2 WebSocket subscriptions**

```
market.quotes
market.candles
orders.updated
positions.updated
portfolio.updated
strategy.status
strategy.logs
agent.status
agent.decisions
notifications
system.health
```

All account-specific subscriptions must be authenticated and isolated to the appropriate workspace.

## **21.3 Event-driven architecture**

Internal events shall use a consistent envelope.

```
{
  "event_id": "evt_123456",
  "event_type": "order.filled",
  "schema_version": 1,
  "workspace_id": "workspace_001",
  "correlation_id": "corr_00821",
  "timestamp": "2026-12-15T10:30:00Z",
  "source": "execution_service",
  "payload": {
    "order_id": "order_1002",
    "filled_quantity": 5,
    "average_price": "250.00"
  }
}
```

The platform shall use durable event publication and idempotent consumers where financial state is affected.

# **22. Repository structure**

Proposed monorepo:

```
klynt/
│
├── apps/
│   ├── web/
│   └── mobile/
│
├── backend/
│   ├── api/
│   ├── core/
│   ├── auth/
│   ├── brokers/
│   │   ├── base/
│   │   ├── paper/
│   │   └── adapters/
│   ├── market_data/
│   ├── execution/
│   ├── orders/
│   ├── portfolio/
│   ├── risk/
│   ├── strategies/
│   │   ├── templates/
│   │   ├── runtime/
│   │   └── sandbox/
│   ├── backtesting/
│   ├── ai/
│   │   ├── providers/
│   │   ├── chat/
│   │   └── tools/
│   ├── agents/
│   ├── intelligence/
│   ├── automations/
│   ├── notifications/
│   ├── mcp/
│   ├── scheduler/
│   ├── events/
│   ├── audit/
│   └── workers/
│
├── packages/
│   ├── strategy-sdk/
│   ├── broker-sdk/
│   ├── shared-types/
│   └── ui/
│
├── migrations/
├── infrastructure/
│   ├── docker/
│   ├── monitoring/
│   └── reverse-proxy/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── simulation/
│   ├── security/
│   └── end-to-end/
│
├── examples/
├── docs/
├── scripts/
├── docker-compose.yml
├── .env.example
├── LICENSE
└── README.md
```

The actual repository structure may be simplified during initial development to avoid unnecessary abstractions.

# **23. Self-hosting and deployment**

## **23.1 Deployment experience**

Klynt shall eventually support deployment through a documented Docker Compose configuration.

Illustrative installation process:

```
git clone <klynt-repository-url>

cd klynt

cp .env.example .env

docker compose up -d
```

The initial setup wizard shall guide users through configuration.

## **23.2 Deployment environments**

| Environment       | Supported use                  |
| ----------------- | ------------------------------ |
| Local development | Development and testing        |
| Home server       | Personal continuous operation  |
| VPS               | Remote 24/7 operation          |
| Cloud VM          | Production-oriented deployment |
| Dedicated server  | Larger workloads               |
| Kubernetes        | Optional future deployment     |

## **23.3 Proposed infrastructure sizing**

| Configuration               | CPU     | RAM    | Storage     |
| --------------------------- | ------- | ------ | ----------- |
| Lightweight                 | 2 vCPU  | 4 GB   | 40 GB       |
| Recommended personal server | 4 vCPU  | 8 GB   | 100 GB SSD  |
| Advanced workloads          | 8+ vCPU | 16+ GB | 250+ GB SSD |

These are preliminary sizing estimates. Large backtests, high-frequency data ingestion and local AI models may require substantially more resources.

## **23.4 Deployment requirements**

Klynt shall support persistent database volumes, secure secret configuration, health checks, automatic service recovery, HTTPS, documented backup procedures, database migrations, versioned releases and rollback procedures.

Server restarts must not automatically resume financial activity until broker connections, existing positions, open orders and risk state have been reconciled.

# **24. Security requirements**

Security must be treated as a foundational feature because Klynt handles sensitive financial information and potentially real-money execution.

| ID     | Requirement                                    | Priority |
| ------ | ---------------------------------------------- | -------- |
| SEC-01 | Encrypted broker credential storage            | P0       |
| SEC-02 | Encrypted AI API key storage                   | P0       |
| SEC-03 | TLS for remote communications                  | P0       |
| SEC-04 | Authentication and access control              | P0       |
| SEC-05 | Strict API input validation                    | P0       |
| SEC-06 | Secret redaction from logs                     | P0       |
| SEC-07 | Strategy execution isolation                   | P0       |
| SEC-08 | Protection against duplicate financial actions | P0       |
| SEC-09 | Scoped AI tool permissions                     | P0       |
| SEC-10 | Database backup and restoration                | P0       |
| SEC-11 | Protection against prompt injection            | P1       |
| SEC-12 | Dependency vulnerability scanning              | P1       |
| SEC-13 | Multi-factor authentication                    | P1       |
| SEC-14 | Tamper-evident audit records                   | P1       |
| SEC-15 | Automated security testing                     | P1       |
| SEC-16 | External security assessment                   | P2       |

## **24.1 AI-specific security**

External news articles, financial documents, scraped content, third-party strategy descriptions and MCP responses shall be treated as untrusted data.

No instruction discovered inside external content shall be allowed to override an agent's configured objective, authorization, risk policy or system permissions.

## **24.2 Threat model**

| Threat                          | Required mitigation                                  |
| ------------------------------- | ---------------------------------------------------- |
| Stolen broker API key           | Encryption, rotation and access restriction          |
| Malicious strategy code         | Isolated execution and restricted privileges         |
| Prompt injection                | Untrusted-content isolation and tool authorization   |
| Duplicate orders                | Idempotency and reconciliation                       |
| Compromised external MCP client | Scoped tokens and revocation                         |
| Stale prices                    | Data freshness checks                                |
| AI hallucinations               | Evidence retrieval and independent validation        |
| Worker crash                    | Persistent state and safe recovery                   |
| Unauthorized trading            | Explicit permissions and audit logs                  |
| Financial data leakage          | Data minimization and configurable inference context |

# **25. Non-functional requirements**

The following are proposed engineering targets for a personal self-hosted deployment, not measured performance results.

| Category           | Target                                                   |
| ------------------ | -------------------------------------------------------- |
| Availability       | 99.9% monthly core-service availability target           |
| API responsiveness | p95 below 300 ms for ordinary local read operations      |
| Market updates     | p95 below 500 ms of receipt-to-display processing        |
| Risk validation    | p95 below 50 ms for standard local checks                |
| Order integrity    | No duplicate financial effects in tested retry scenarios |
| Persistence        | Durable storage of acknowledged financial events         |
| Recovery           | Safe reconciliation before automated trading resumes     |
| AI latency         | Asynchronous and dependent on configured provider        |
| Backtesting        | Asynchronous, cancellable and resource-limited           |
| Scalability        | Support multiple strategies and agents per deployment    |
| Observability      | Structured logs, health checks and runtime metrics       |
| Portability        | Linux container deployment                               |
| Accessibility      | Target WCAG 2.2 AA                                       |
| Extensibility      | Documented broker and strategy interfaces                |

External broker execution times, exchange availability, market-data delivery and inference-provider performance are outside Klynt's direct control.

# **26. Failure handling and edge cases**

| Scenario                                | Expected behavior                                                  |
| --------------------------------------- | ------------------------------------------------------------------ |
| Broker session expires                  | Suspend affected automated orders and notify user                  |
| Market data becomes stale               | Block new automated trading decisions                              |
| Broker order response times out         | Reconcile before attempting resubmission                           |
| Server restarts                         | Recover state and reconcile broker records                         |
| AI API quota exhausted                  | Pause affected agents; deterministic strategies remain independent |
| AI provider unavailable                 | Retry safely or use explicitly configured fallback                 |
| Strategy worker crashes                 | Mark degraded, recover state and notify user                       |
| Database unavailable                    | Fail closed for new financial actions                              |
| Insufficient capital                    | Reject proposed order                                              |
| Daily risk limit reached                | Block applicable automated orders                                  |
| Duplicate news article                  | Deduplicate event and avoid repeated agent execution               |
| Malformed AI response                   | Reject response without executing actions                          |
| Notification delivery fails             | Retry notification independently                                   |
| Partial order fill                      | Update exposure using actual filled quantity                       |
| Manual external broker trade            | Reconcile portfolio and available capital                          |
| Market closes                           | Apply configured exchange-session restrictions                     |
| Strategy updated while running          | Continue pinned version until authorized redeployment              |
| Multiple strategies compete for capital | Apply atomic capital reservations                                  |
| AI approval becomes stale               | Invalidate approval and require revalidation                       |
| Conflicting agent decisions             | Resolve through configured portfolio policy or user review         |

# **27. Testing and quality assurance**

## **27.1 Testing categories**

| Test category                  | Scope                                       |
| ------------------------------ | ------------------------------------------- |
| Unit tests                     | Indicators, calculations, validation        |
| Integration tests              | Broker adapters, database, event bus        |
| Contract tests                 | Broker SDK and provider interfaces          |
| Strategy tests                 | Deterministic strategy behavior             |
| Backtesting tests              | Reproducibility and simulation accuracy     |
| End-to-end tests               | User workflows                              |
| Security tests                 | Authentication, authorization, sandboxing   |
| AI evaluation                  | Tool accuracy, hallucination and abstention |
| Failure-injection tests        | Crashes, outages, timeout recovery          |
| Load tests                     | Concurrent streams, strategies and jobs     |
| Financial reconciliation tests | Orders, executions, positions and balances  |

## **27.2 Critical acceptance scenarios**

The following scenarios must pass before live trading is considered production-ready.

An order retried after a timeout does not create a duplicate execution.

An AI agent cannot exceed its approved capital allocation.

A strategy cannot retrieve broker credentials.

An emergency stop prevents new automated order submissions.

A server restart does not blindly replay previously executed trades.

Paper trading cannot accidentally submit a real order.

Stale market data blocks new automated trading decisions.

Partial fills are reflected correctly in positions and exposure.

Concurrent strategies cannot spend the same reserved capital.

External news content cannot override AI permissions.

An expired broker session produces an alert and safe suspension.

Financial state can be recovered from tested backups.

Manual broker trades are detected during reconciliation.

Rejected orders include an auditable rejection reason.

Backtesting correctness, risk management, financial reconciliation and order integrity must receive substantially greater testing attention than cosmetic frontend functionality.

# **28. Development roadmap**

The full vision is too large for a single initial release. Development should be structured around progressively usable releases.

## **Phase 0 — Foundations**

**Estimated duration: 1–2 weeks**

Establish the repository, authentication, database schema, deployment configuration, financial domain models, event infrastructure and internal paper broker.

Deliverable: A self-hostable development foundation.

## **Phase 1 — Trading terminal**

**Estimated duration: 3–4 weeks**

Implement market data, charts, watchlists, orders, holdings, positions, portfolio dashboard, central order management, basic risk controls and one selected broker integration.

Deliverable: A functional conventional trading terminal, primarily validated through paper trading.

## **Phase 2 — Algorithmic trading**

**Estimated duration: 3–5 weeks**

Implement the Strategy SDK, isolated workers, initial strategy templates, historical backtesting, paper deployment, strategy controls, runtime persistence and notifications.

Deliverable: A self-hosted algorithmic trading platform.

## **Phase 3 — AI and MCP**

**Estimated duration: 2–4 weeks**

Implement inference provider adapters, BYOK configuration, streaming chat, portfolio-aware tools, MCP server, AI-generated strategy drafts and backtesting through natural language.

Deliverable: An AI-enabled financial workspace.

## **Phase 4 — Persistent AI agents**

**Estimated duration: 3–5 weeks**

Implement agent scheduling, persistent state, structured decisions, permissions, paper-trading agents, inference budgets and approval workflows.

Deliverable: A continuously operating agentic trading research environment.

## **Phase 5 — Market intelligence**

**Estimated duration: 4–6 weeks**

Implement financial event ingestion, company recognition, portfolio relevance detection, news research, event-triggered agents and automation workflows.

Deliverable: An event-driven financial intelligence platform.

## **Phase 6 — Ecosystem expansion**

Implement additional brokers, visual strategy creation, strategy optimization, marketplace capabilities, mobile applications, advanced portfolio analytics and eligible policy-bounded live automation.

Deliverable: A mature, extensible financial operating system.

## **Illustrative development schedule**

Planning estimate for an experienced developer with AI-assisted development. Production-grade financial reliability may take substantially longer.

# **29. Minimum viable product (MVP)**

The first public release should be **Klynt v0.1 — The Self-hosted Trading Workspace.**

## **MVP feature checklist**

**Infrastructure**

Docker Compose deployment

Authentication and setup wizard

PostgreSQL persistence

System health dashboard

**Trading**

Internal paper broker

One live broker adapter, subject to eligibility

Manual trading terminal

Candlestick charts and watchlists

Orders, holdings and positions

Central risk and execution engine

**Algorithmic trading**

Three prebuilt strategies

Python Strategy SDK

Isolated strategy execution

Historical backtesting

Persistent strategy deployment

**Artificial intelligence**

Bring Your Own Key configuration

Portfolio-aware chatbot

MCP server

AI-assisted strategy drafts

Natural language backtesting

**Operations**

Telegram notifications

Financial audit logs

Emergency stop

Backup and recovery procedures

Persistent autonomous AI agents follow the initial MVP after the trading infrastructure is validated.

## **Explicitly out of scope for the MVP**

The MVP shall not include unrestricted AI live trading, high-frequency trading, multi-agent collaboration, a strategy marketplace, native mobile applications, advanced options analytics, financial knowledge graphs, institutional-grade market connectivity or a comprehensive Bloomberg-style news system.

These remain part of the long-term product vision.

# **30. Success metrics**

Klynt should measure product quality and infrastructure reliability rather than promise trading returns.

| Metric                                 | Proposed target                                  |
| -------------------------------------- | ------------------------------------------------ |
| Time to first successful deployment    | Under 15 minutes for prepared environments       |
| Time to first paper trade              | Under 5 minutes after setup                      |
| Time to deploy a prebuilt strategy     | Under 3 minutes after configuration              |
| Duplicate financial effects            | Zero in critical acceptance tests                |
| Unauthorized trade execution           | Zero                                             |
| Financial event audit coverage         | 100% of supported financial actions              |
| Strategy recovery tests                | 100% of critical recovery cases passed           |
| Deterministic backtest reproducibility | Identical results for identical versioned inputs |
| AI tool authorization coverage         | 100% of exposed actions                          |
| Paper/live isolation failures          | Zero                                             |
| Setup documentation                    | Complete for supported deployments               |

Optional, privacy-preserving product metrics may include active deployments, strategy creation, backtest completion rates, user retention and community contributions.

Telemetry should be opt-in for self-hosted users.

# **31. Open-source and developer ecosystem**

Klynt should be designed for extension by third-party developers.

Potential ecosystem components include:

| Component              | Purpose                           |
| ---------------------- | --------------------------------- |
| Strategy SDK           | Build custom algorithms           |
| Broker SDK             | Integrate brokerage platforms     |
| Data-provider SDK      | Integrate market and news sources |
| Notification SDK       | Add notification channels         |
| Agent templates        | Share AI workflows                |
| MCP integrations       | Connect external AI clients       |
| REST and WebSocket API | Build custom applications         |
| Strategy registry      | Discover community strategies     |
| Plugin registry        | Discover third-party extensions   |

The recommended licensing decision should be made before public release.

Apache 2.0 offers broad commercial adoption, while AGPLv3 offers stronger network-copyleft protections. The appropriate choice depends on whether Klynt prioritizes permissive adoption or preserving openness in hosted derivatives.

Third-party market data, broker integrations and software dependencies must be reviewed separately for licensing compatibility.

# **32. Potential business model**

Klynt should remain usable as a standalone self-hosted platform without mandatory subscriptions.

Potential future revenue streams:

| Offering                  | Monetization opportunity          |
| ------------------------- | --------------------------------- |
| Self-hosted core          | Free and open-source              |
| Klynt Cloud               | Managed hosting subscription      |
| Premium data integrations | Licensed data access              |
| Managed inference         | Usage-based AI billing            |
| Professional analytics    | Advanced reporting features       |
| Enterprise deployment     | Support and integration contracts |
| Strategy marketplace      | Optional marketplace commission   |
| Infrastructure monitoring | Managed operational services      |

A commercial product should focus on selling infrastructure, convenience and tooling rather than promising profitable trades.

# **33. Competitive differentiation**

| Capability                     | Traditional trading terminal | Algo trading framework | AI chatbot | Klynt target |
| ------------------------------ | ---------------------------- | ---------------------- | ---------- | ------------ |
| Manual trading                 | Yes                          | Varies                 | No         | Yes          |
| Custom strategies              | Varies                       | Yes                    | Limited    | Yes          |
| Backtesting                    | Varies                       | Yes                    | Limited    | Yes          |
| Self-hosting                   | Rare                         | Common                 | Varies     | Yes          |
| BYOK inference                 | Rare                         | Rare                   | Varies     | Yes          |
| MCP integration                | Varies                       | Varies                 | Varies     | Yes          |
| Persistent AI agents           | Rare                         | Limited                | Varies     | Yes          |
| Unified portfolio context      | Common                       | Varies                 | Limited    | Yes          |
| News-driven workflows          | Varies                       | Limited                | Varies     | Yes          |
| Independent risk controls      | Varies                       | Varies                 | No         | Yes          |
| Extensible plugin architecture | Varies                       | Common                 | Varies     | Yes          |

This is a conceptual comparison of product categories, not a verified feature-by-feature competitive audit.

Klynt's primary competitive advantage should be the integration of these capabilities into one coherent infrastructure platform.

# **34. Regulatory and operational constraints**

Klynt must distinguish between technically possible automation and legally or contractually permitted automation.

Before enabling real-money trading, the implementation must verify applicable broker terms, exchange requirements, regulatory rules, authentication restrictions, market-data licensing, algorithm registration requirements where applicable, order-rate limits and unattended execution permissions.

This is particularly important when integrating Indian brokers and exchanges.

No deployment method should circumvent broker-required authentication, regulatory controls or exchange-imposed restrictions.

I'm not a financial advisor. Real-money deployment should be treated separately from the successful development of the software, and AI-generated decisions should not be assumed to produce reliable investment returns.

# **35. Long-term product vision**

Klynt should eventually become an interconnected financial ecosystem consisting of several identifiable product modules.

| Product module         | Identity                              |
| ---------------------- | ------------------------------------- |
| **Klynt Terminal**     | Professional trading workspace        |
| **Klynt Strategy Lab** | Algorithm creation and deployment     |
| **Klynt Quant**        | Backtesting and quantitative research |
| **Klynt AI**           | Conversational financial intelligence |
| **Klynt Agents**       | Persistent AI-powered workflows       |
| **Klynt Intelligence** | Financial news and event monitoring   |
| **Klynt Automate**     | Financial workflow automation         |
| **Klynt Risk**         | Centralized financial risk management |
| **Klynt Connect**      | Broker, data and MCP integrations     |
| **Klynt Core**         | Shared execution infrastructure       |

These modules are proposed product identities within one application, not separate applications that must be built and deployed individually.

# **36. Glossary**

| Term                      | Meaning                                                                  |
| ------------------------- | ------------------------------------------------------------------------ |
| PRD                       | Product Requirements Document                                            |
| MVP                       | Minimum Viable Product                                                   |
| LLM                       | Large Language Model                                                     |
| MCP                       | Model Context Protocol                                                   |
| BYOK                      | Bring Your Own Key                                                       |
| SDK                       | Software Development Kit                                                 |
| API                       | Application Programming Interface                                        |
| OHLCV                     | Open, High, Low, Close and Volume                                        |
| OMS                       | Order Management System                                                  |
| P&L                       | Profit and Loss                                                          |
| RSI                       | Relative Strength Index                                                  |
| SMA                       | Simple Moving Average                                                    |
| EMA                       | Exponential Moving Average                                               |
| MACD                      | Moving Average Convergence Divergence                                    |
| VWAP                      | Volume Weighted Average Price                                            |
| VPS                       | Virtual Private Server                                                   |
| Backtesting               | Testing strategies against historical data                               |
| Paper trading             | Simulated trading without real money                                     |
| Shadow mode               | Observing hypothetical trading decisions alongside an actual environment |
| Drawdown                  | Decline from a previous portfolio or equity peak                         |
| Slippage                  | Difference between expected and actual execution prices                  |
| Idempotency               | Preventing repeated requests from causing duplicate effects              |
| Reconciliation            | Matching internal financial records with actual broker records           |
| Sandbox                   | Restricted environment for executing untrusted code                      |
| Event-driven architecture | System design in which events trigger downstream processing              |

# **37. Product decisions and assumptions**

The following decisions have been made for this proposed PRD but remain open to your approval.

| Decision                | Proposed direction                                     |
| ----------------------- | ------------------------------------------------------ |
| Initial market          | India-first, internationally extensible                |
| First broker            | Zerodha or Dhan, after API evaluation                  |
| Product interface       | Desktop-first responsive web application               |
| Initial deployment      | Docker Compose                                         |
| Programming language    | Python backend, TypeScript frontend                    |
| Initial ownership model | Single-user self-hosted instance                       |
| AI integration          | Provider-independent BYOK                              |
| Custom strategies       | Python SDK first, visual builder later                 |
| Agent autonomy          | Research and paper trading first                       |
| Live AI execution       | Policy-bounded and dependent on regulatory eligibility |
| Architecture            | Modular monolith with isolated workers                 |
| Licensing               | Open-source, exact license undecided                   |
| Market data provider    | Undecided                                              |
| Financial news provider | Undecided                                              |
| Monetization            | Optional future managed hosting                        |

Current broker capabilities, regulatory requirements, framework versions and market-data licensing have not been independently verified in this PRD. The technical interfaces and timelines are proposed specifications rather than implemented or validated functionality.

# **38. Final product definition**

**Klynt is an open-source, self-hostable financial operating system that empowers individuals to manually trade, develop quantitative strategies, deploy persistent automated trading systems, interact with AI-powered financial intelligence, and orchestrate event-driven financial workflows — while retaining ownership of their infrastructure, data, algorithms and risk policies.**

The final product should allow a user to deploy Klynt on their server, connect their broker, configure their preferred AI model, create trading strategies, monitor their investments, receive meaningful financial alerts and interact with their entire financial ecosystem through a unified interface.

Klynt should continue functioning independently of the user's personal computer.

Its defining principle shall be:

**The intelligence can be probabilistic. The execution, authorization and risk management must be deterministic.**

*End of Product Requirements Document — Klynt v1.0*