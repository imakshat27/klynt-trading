"use client";

import { usePathname, useRouter } from "next/navigation";

import { PillGroup } from "@/components/ui";

/** Strategies has two halves: the ones running now, and trying ideas on past prices. */
export function StrategyTabs() {
  const router = useRouter();
  return (
    <PillGroup
      label="Section"
      options={[
        { value: "/strategies", label: "On paper" },
        { value: "/backtest", label: "Backtest" },
      ]}
      value={usePathname()}
      onChange={(href) => router.push(href)}
    />
  );
}
