"use client";

import { useState } from "react";

import { PageHeader } from "@/components/app-shell";
import { OriginTag, SideTag, StatusTag } from "@/components/market";
import { isWorking, OrdersTable } from "@/components/tables";
import { Button, Empty, Panel, PillGroup } from "@/components/ui";
import { Api } from "@/lib/api";
import { dateTime, fmtPrice, fmtQty, ORDER_TYPE_LABEL, time } from "@/lib/format";
import { usePoll, useTradingPoll } from "@/lib/hooks";
import type { Order } from "@/lib/types";

type Filter = "open" | "done" | "rejected" | "all";

export default function OrdersPage() {
  const [filter, setFilter] = useState<Filter>("open");
  const [selected, setSelected] = useState<Order | null>(null);
  const orders = useTradingPoll(() => Api.orders(undefined, 500), 3000);

  const all = orders.data;
  const rows = all?.filter((o) =>
    filter === "open" ? isWorking(o) : filter === "done" ? o.status === "FILLED" || o.status === "CANCELLED" : filter === "rejected" ? o.status === "REJECTED" : true,
  );
  const count = (f: Filter) => (all ? ` ${all.filter((o) => (f === "open" ? isWorking(o) : f === "rejected" ? o.status === "REJECTED" : false)).length || ""}` : "");

  return (
    <>
      <PageHeader title="Orders">
        <PillGroup
          label="Show orders"
          value={filter}
          onChange={setFilter}
          options={[
            { value: "open", label: `Open${count("open")}` },
            { value: "done", label: "Completed" },
            { value: "rejected", label: `Rejected${count("rejected")}` },
            { value: "all", label: "All" },
          ]}
        />
      </PageHeader>
      <div className={selected ? "grid gap-[var(--gap)] xl:grid-cols-[minmax(0,1fr)_24rem]" : undefined}>
        <Panel>
          <OrdersTable
            orders={rows}
            onSelect={setSelected}
            emptyTitle={filter === "open" ? "No open orders" : "Nothing here yet"}
            emptyBody={filter === "open" ? "Limit and stop orders wait here until the price reaches them." : "Orders you place from the Terminal are listed here."}
          />
        </Panel>
        {selected ? <OrderDetail order={selected} onClose={() => setSelected(null)} /> : null}
      </div>
    </>
  );
}

function OrderDetail({ order, onClose }: { order: Order; onClose: () => void }) {
  const detail = usePoll(() => Api.order(order.id), 3000, [order.id]);
  const o = detail.data?.order ?? order;
  const rows: [string, React.ReactNode][] = [
    ["Status", <StatusTag key="s" status={o.status} />],
    ["Side", <SideTag key="d" side={o.side} />],
    ["Type", ORDER_TYPE_LABEL[o.order_type]],
    ["Quantity", `${fmtQty(o.filled_quantity)} of ${fmtQty(o.quantity)} filled`],
    ["Limit price", o.limit_price ? fmtPrice(o.limit_price) : "—"],
    ["Trigger price", o.trigger_price ? fmtPrice(o.trigger_price) : "—"],
    ["Average fill", o.average_price ? fmtPrice(o.average_price) : "—"],
    ["Placed by", <OriginTag key="o" origin={o.origin} />],
    ["Placed", dateTime(o.created_at)],
    ["Mode", o.mode === "paper" ? "Paper" : "Live"],
  ];
  return (
    <Panel
      title={`${o.symbol} order`}
      actions={
        <Button size="sm" tone="ghost" onClick={onClose}>
          Close
        </Button>
      }
      className="xl:sticky xl:top-[5.25rem] xl:self-start"
    >
      {o.rejection_reason ? (
        <p className="mb-4 rounded-2xl bg-danger/12 px-4 py-3 text-sm text-danger">{o.rejection_reason}</p>
      ) : null}
      <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2.5 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted">{k}</dt>
            <dd className="text-right">{v}</dd>
          </div>
        ))}
      </dl>

      <h3 className="mt-6 mb-2 text-sm font-semibold">Fills</h3>
      {detail.data?.executions.length ? (
        <ul className="flex flex-col gap-1.5 text-sm">
          {detail.data.executions.map((e) => (
            <li key={e.id} className="flex justify-between rounded-full bg-sunken px-3.5 py-1.5">
              <span className="text-muted">{time(e.executed_at)}</span>
              <span>
                {fmtQty(e.quantity)} at {fmtPrice(e.price)}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <Empty title="No fills yet" />
      )}

      {detail.data?.risk_violations.length ? (
        <>
          <h3 className="mt-6 mb-2 text-sm font-semibold">Risk checks that failed</h3>
          <ul className="flex flex-col gap-2 text-sm">
            {detail.data.risk_violations.map((v) => (
              <li key={v.id} className="rounded-2xl bg-down-soft px-3.5 py-2">
                <span className="font-semibold text-down">{v.rule.replaceAll("_", " ")}</span>
                <p className="text-muted">{v.detail}</p>
              </li>
            ))}
          </ul>
        </>
      ) : null}

      <p className="mt-6 text-xs break-all text-faint">
        Order {o.id}
        <br />
        Client ID {o.client_order_id}
        {o.broker_order_id ? (
          <>
            <br />
            Broker ID {o.broker_order_id}
          </>
        ) : null}
      </p>
    </Panel>
  );
}
