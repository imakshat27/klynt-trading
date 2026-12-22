/** Shapes returned by the Klynt API (backend/api/schemas.py). Money arrives as strings. */

export type Decimal = string;

export type Side = "BUY" | "SELL";
export type OrderType = "MARKET" | "LIMIT" | "STOP" | "STOP_LIMIT";
export type OrderStatus =
  | "PENDING_RISK"
  | "REJECTED"
  | "SUBMITTING"
  | "UNKNOWN"
  | "OPEN"
  | "PARTIALLY_FILLED"
  | "FILLED"
  | "CANCELLED";
export type Origin = "manual" | "strategy" | "agent" | "external";

export interface Me {
  user_id: string;
  email: string;
  workspace_id: string;
  is_admin: boolean;
}

export interface Instrument {
  id: string;
  symbol: string;
  exchange: string;
  name: string;
  segment: string;
  sector: string | null;
  tick_size: Decimal;
  lot_size: Decimal;
  currency: string;
}

export interface Quote {
  symbol: string;
  last: Decimal;
  bid: Decimal;
  ask: Decimal;
  timestamp: string;
  simulated: boolean;
  prev_close: Decimal | null;
}

export interface Candle {
  start: string;
  open: Decimal;
  high: Decimal;
  low: Decimal;
  close: Decimal;
  volume: Decimal;
}

export interface Watchlist {
  id: string;
  name: string;
  symbols: string[];
}

export interface Order {
  id: string;
  client_order_id: string;
  connection_id: string;
  mode: "paper" | "live";
  origin: Origin;
  origin_ref: string | null;
  symbol: string;
  exchange: string;
  side: Side;
  order_type: OrderType;
  quantity: Decimal;
  limit_price: Decimal | null;
  trigger_price: Decimal | null;
  product: Product | null;
  status: OrderStatus;
  broker_order_id: string | null;
  filled_quantity: Decimal;
  average_price: Decimal | null;
  rejection_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface Execution {
  id: string;
  order_id: string;
  symbol: string;
  side: Side;
  quantity: Decimal;
  price: Decimal;
  executed_at: string;
}

export interface RiskViolation {
  id: string;
  order_id: string;
  rule: string;
  detail: string;
  created_at: string;
}

export interface OrderDetail {
  order: Order;
  executions: Execution[];
  risk_violations: RiskViolation[];
}

export interface Position {
  symbol: string;
  exchange: string;
  quantity: Decimal;
  average_price: Decimal;
  last_price: Decimal | null;
  market_value: Decimal;
  unrealized_pnl: Decimal;
  realized_pnl: Decimal;
}

export interface Portfolio {
  connection_id: string;
  mode: "paper" | "live";
  cash: Decimal;
  available_funds: Decimal;
  blocked_funds: Decimal;
  positions_value: Decimal;
  equity: Decimal;
  unrealized_pnl: Decimal;
  realized_pnl: Decimal;
  opening_equity: Decimal;
  day_pnl: Decimal;
  positions: Position[];
  as_of: string;
}

export interface RiskPolicy {
  max_order_quantity: Decimal;
  max_order_value: Decimal;
  max_position_value: Decimal;
  max_daily_loss: Decimal;
  max_orders_per_day: number;
  max_orders_per_minute: number;
  max_price_deviation_pct: Decimal;
  max_quote_age_seconds: number;
  duplicate_window_seconds: number;
  allowed_symbols: string[];
  blocked_symbols: string[];
  enforce_market_hours: boolean;
  emergency_stop: boolean;
}

export interface AuditEvent {
  seq: number;
  id: string;
  occurred_at: string;
  actor_type: string;
  actor_id: string | null;
  action: string;
  correlation_id: string | null;
  details: Record<string, unknown>;
}

export interface SystemHealth {
  broker: { connection_id: string; broker: string; mode: string; connected: boolean };
  market_feed: {
    simulated: boolean;
    source: "simulated" | "fyers";
    last_tick_age_seconds: number | null;
    fresh: boolean;
    /** Live only: seconds between price updates, paced to last the trading day. */
    poll_seconds?: number | null;
    requests_used_today?: number;
    daily_limit?: number;
    /** Live only: why prices may be stale, in plain words. */
    problem?: string | null;
  };
  risk_engine: { operational: boolean; emergency_stop: boolean };
  market_loop: string;
}

export type Product = "CNC" | "INTRADAY";

export interface OrderInput {
  symbol: string;
  side: Side;
  order_type: OrderType;
  quantity: Decimal;
  limit_price?: Decimal;
  trigger_price?: Decimal;
  client_order_id?: string;
  /** Live orders only: Delivery (CNC) keeps the shares; Intraday must be closed the same day. */
  product?: Product;
}

export type FyersStatus = "not_configured" | "needs_login" | "connected" | "expired";

export interface BrokerConnection {
  id: string;
  broker: string;
  mode: "paper" | "live";
  label: string;
  is_default: boolean;
}

export interface Brokers {
  connections: BrokerConnection[];
  fyers: {
    broker: "fyers";
    status: FyersStatus;
    app_id: string | null;
    connected_as: string | null;
    token_expires_at: string | null;
    /** Register this exact URL as the app's Redirect URL in the FYERS API dashboard. */
    redirect_uri: string;
  };
}

export interface FyersAccount {
  funds: { available: Decimal; utilized: Decimal; total: Decimal; realized_pnl: Decimal } | null;
  holdings: {
    symbol: string;
    exchange: string;
    quantity: Decimal;
    average_price: Decimal;
    last_price: Decimal;
    market_value: Decimal;
    pnl: Decimal;
  }[];
  holdings_value: Decimal;
  holdings_invested: Decimal;
  holdings_pnl: Decimal;
  positions: {
    symbol: string;
    exchange: string;
    product: string | null;
    quantity: Decimal;
    average_price: Decimal;
    last_price: Decimal;
    realized_pnl: Decimal;
    unrealized_pnl: Decimal;
    pnl: Decimal;
  }[];
  positions_pnl: Decimal;
  fetched_at: string;
  /** Parts FYERS couldn't provide this time, with the reason. */
  unavailable: Partial<Record<"funds" | "holdings" | "positions", string>>;
}

export interface HistoryImportJob {
  running: boolean;
  start: string | null;
  end: string | null;
  total: number;
  done: number;
  failed: number;
  current: string | null;
  message: string | null;
  finished_at: string | null;
}

export interface PriceHistory {
  first_date: string | null;
  last_date: string | null;
  trading_days: number;
  failed_days: number;
  stocks: number;
  job: HistoryImportJob;
}

export interface DailyBar {
  date: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: number;
}

export interface StrategyParam {
  key: string;
  label: string;
  default: number;
  min: number;
  max: number;
  help: string;
  unit: string;
  whole: boolean;
}

export interface StrategyTemplate {
  key: string;
  name: string;
  summary: string;
  idea: string;
  weakness: string;
  params: StrategyParam[];
}

export interface BacktestInput {
  strategy: string;
  params: Record<string, number>;
  symbol: string;
  start: string;
  end: string;
  capital: string;
  slippage_pct: string;
}

export interface Backtest {
  id: string;
  created_at: string;
  strategy: string;
  params: Record<string, number>;
  symbol: string;
  start_date: string;
  end_date: string;
  capital: string;
  slippage_pct: string;
  summary: {
    final: string;
    benchmark_final: string;
    total_costs: string;
    trades: number;
    open_trade: boolean;
    return_pct: number;
    benchmark_return_pct: number;
    annual_return_pct: number | null;
    max_drawdown_pct: number;
    benchmark_max_drawdown_pct: number;
    win_rate_pct: number | null;
    profit_factor: number | null;
    sharpe: number | null;
    time_invested_pct: number;
  };
}

export interface BacktestTrade {
  entry_date: string;
  entry_price: string;
  quantity: number;
  exit_date: string | null;
  exit_price: string | null;
  costs: string;
  pnl: string;
  return_pct: number;
  days: number;
}

export interface BacktestDetail extends Backtest {
  /** [date, strategy value, buy-and-hold value, % below the highest value so far] */
  curve: [string, number, number, number][];
  trades: BacktestTrade[];
  adjustments: { date: string; ratio: string }[];
  warnings: string[];
}

export interface StrategyRunInput {
  strategy: string;
  params: Record<string, number>;
  symbol: string;
  capital: string;
  slippage_pct: string;
}

export type Signal = "BUY" | "SELL" | "HOLD";

export interface StrategyRun {
  id: string;
  created_at: string;
  strategy: string;
  params: Record<string, number>;
  symbol: string;
  capital: string;
  status: "running" | "paused" | "stopping" | "stopped";
  begins: string;
  last_day: string;
  last_price_day: string;
  last_close: string;
  equity: string;
  benchmark: string;
  cash: string;
  position: { quantity: number; entry_date: string; entry_price: string; pnl: string } | null;
  next_order: Signal;
  problem: string | null;
  live_budget: string | null;
}

export interface StrategyRunDay {
  trading_date: string;
  close: string;
  equity: string;
  benchmark: string;
  drawdown_pct: number;
  signal: Signal;
  note: string;
  active: boolean;
}

export interface StrategyRunEvent {
  id: number;
  trading_date: string;
  created_at: string;
  kind: string;
  quantity: number | null;
  price: string | null;
  charges: string | null;
  pnl: string | null;
  detail: string;
}

export interface StrategyRunDetail extends StrategyRun {
  live_shares: number;
  days: StrategyRunDay[];
  events: StrategyRunEvent[];
}

export interface OrderSuggestion {
  id: string;
  run_id: string;
  strategy: string;
  symbol: string;
  side: Side;
  created_at: string;
  signal_date: string;
  close: string;
  note: string;
  expires_at: string;
  state: "open" | "sending" | "sent" | "dismissed" | "withdrawn" | "expired";
  order_id: string | null;
  order_status: OrderStatus | null;
  filled_quantity: string | null;
  average_price: string | null;
  problem: string | null;
}

export interface SuggestionPreview {
  side: Side;
  blocked: string | null;
  quantity: number;
  limit_price: string | null;
  last_price: string | null;
  value: string | null;
  charges: string | null;
  warnings: string[];
}

export interface SuggestionResult {
  order_id: string;
  status: OrderStatus;
  rejection_reason: string | null;
}
