"use client";

import { useRouter } from "next/navigation";

import { PageHeader } from "@/components/app-shell";
import { Metric, Pnl } from "@/components/market";
import { PositionsTable } from "@/components/tables";
import { Panel, Tag } from "@/components/ui";
import { Api } from "@/lib/api";
import { money, num, time } from "@/lib/format";
import { useTradingPoll } from "@/lib/hooks";

export default function PortfolioPage() {
  const router = useRouter();
  const { data: p } = useTradingPoll(Api.portfolio, 3000);
  const invested = p?.positions.reduce((sum, x) => sum + num(x.average_price) * Math.abs(num(x.quantity)), 0) ?? NaN;
  const dayPct = p && num(p.opening_equity) ? (num(p.day_pnl) / num(p.opening_equity)) * 100 : 0;

  return (
    <>
      <PageHeader title="Portfolio">
        {p ? <span className="text-xs text-faint">Updated {time(p.as_of)} IST</span> : null}
        {p?.mode === "paper" ? <Tag tone="paper">Paper account</Tag> : null}
      </PageHeader>

      <Panel className="mb-[var(--gap)]">
        <div className="grid grid-cols-2 gap-6 md:grid-cols-3 xl:grid-cols-6">
          <Metric label="Account value">{money(p?.equity)}</Metric>
          <Metric label="Today" sub={<span className="text-muted">{dayPct.toFixed(2)}% since open</span>}>
            <Pnl value={p?.day_pnl} />
          </Metric>
          <Metric label="Unrealised P&L">
            <Pnl value={p?.unrealized_pnl} />
          </Metric>
          <Metric label="Realised P&L">
            <Pnl value={p?.realized_pnl} />
          </Metric>
          <Metric label="Invested">{money(invested)}</Metric>
          <Metric label="Available cash" sub={num(p?.blocked_funds) ? <span className="text-muted">{money(p?.blocked_funds)} held for open orders</span> : undefined}>
            {money(p?.available_funds)}
          </Metric>
        </div>
      </Panel>

      <Panel title="Positions">
        <PositionsTable positions={p?.positions} onSelect={(s) => router.push(`/terminal?s=${s}`)} />
      </Panel>
    </>
  );
}
