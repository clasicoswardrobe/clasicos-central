import type { ReactNode } from "react";
import { Card } from "../../design/components";
import s from "./stats.module.css";

/** A summary card above a list: label, one big figure, a line of context, and an optional link or chip. */
export function StatCard({ label, value, sub, tone, foot }: { label: string; value: string; sub?: ReactNode; tone?: "warning" | "danger"; foot?: ReactNode }) {
  return (
    <Card className={`${s.stat} ${tone ? s[tone] : ""}`}>
      <span className={s.label}>{label}</span>
      <span className={s.value} title={value}>{value}</span>
      {sub && <span className={s.sub}>{sub}</span>}
      {foot && <span className={s.foot}>{foot}</span>}
    </Card>
  );
}

export function StatRow({ children }: { children: ReactNode }) {
  return <div className={s.stats}>{children}</div>;
}

/** A same-origin API link the browser downloads with the session cookie (GETs need no CSRF header). */
export function apiHref(path: string, params: Record<string, string | string[] | undefined | null>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (Array.isArray(v)) v.forEach((x) => q.append(k, x));
    else if (v) q.set(k, v);
  }
  return `/api/v1${path}${q.size ? `?${q}` : ""}`;
}
