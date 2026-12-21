import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, TrendingDown, TrendingUp, ClipboardCheck, ClipboardList, FilePlus2, Info, PackagePlus, PackageX, ScanBarcode } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router";
import type { Alert, Home, Invoice } from "../../api/types";
import { useAlerts } from "../../app/alerts";
import { useAuth } from "../../app/auth";
import { Page } from "../../app/Page";
import { STALE, useItem, useList } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import {
  AreaChart, smoothPath, Button, ButtonLink, Card, DataView, EmptyState, SegmentedControl, Skeleton, StatusChip, type ChartPoint, type Column,
} from "../../design/components";
import { t, tEnum, tn } from "../../i18n";
import { formatDate, formatTime } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import { CustomerCell, formatWhen, InvoiceRowActions, PaymentMode } from "../invoices/cells";
import { InvoiceStatus } from "../invoices/status";
import h from "./home.module.css";

const longDate = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const dayLabel = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", timeZone: "UTC" });
const isoToUtc = (iso: string) => new Date(`${iso}T00:00:00Z`);
const hourLabel = (hr: number) => `${hr % 12 === 0 ? 12 : hr % 12} ${hr < 12 ? "am" : "pm"}`;
const rupees = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 });
/** Axis ticks: whole rupees in full under ₹10,000, compact above (₹20K, ₹1.5L). */
const tickRupees = (paise: number) => `₹${paise / 100 < 10000 ? rupees.format(paise / 100) : compact.format(paise / 100)}`;

/** Home (Phase 2, 5.2): today at a glance; the owner sees sales, alerts and COD without opening anything else. */
export default function HomeScreen() {
  const { isOwner, user } = useAuth();
  const qc = useQueryClient();
  const home = useItem<Home>("/home", undefined, { staleTime: STALE.home });
  // Home refreshes on focus, not on a timer (8.7).
  useEffect(() => {
    const on = () => document.visibilityState === "visible" && void qc.invalidateQueries({ queryKey: ["/home"] });
    document.addEventListener("visibilitychange", on);
    return () => document.removeEventListener("visibilitychange", on);
  }, [qc]);
  const d = home.data;
  const first = user?.full_name.replace(/\(.*?\)/g, "").trim().split(" ")[0] ?? "";

  return (
    <Page title={t("home.title", { name: first })}
      subtitle={d ? t("home.subtitle", { date: longDate.format(isoToUtc(d.today.date)) }) : t("home.subtitle_loading")}
      actions={
        <>
          <ButtonLink to="/invoices/new" icon={<FilePlus2 size={20} aria-hidden="true" />}>{t("invoice.new")}</ButtonLink>
          {isOwner && <ButtonLink to="/purchases/new" variant="secondary" icon={<PackagePlus size={20} aria-hidden="true" />}>{t("home.receive_stock")}</ButtonLink>}
          <ButtonLink to="/counts" variant="secondary" icon={<ClipboardList size={20} aria-hidden="true" />}>{t("home.start_count")}</ButtonLink>
        </>
      }>
      {home.isError && <ErrorPanel error={home.error} retry={() => void home.refetch()} />}
      {isOwner ? <OwnerHome d={d} /> : <StaffHome d={d} />}
    </Page>
  );
}

function Kpi({ label, value, children, footer }: { label: string; value: ReactNode; children?: ReactNode; footer?: ReactNode }) {
  return (
    <Card className={h.kpi}>
      <span className={h.kpiLabel}>{label}</span>
      <span className={h.kpiValue}>{value}</span>
      {children}
      {footer && <div className={h.kpiFoot}>{footer}</div>}
    </Card>
  );
}

function OwnerHome({ d }: { d: Home | undefined }) {
  const o = d?.owner_only;
  if (!d || !o)
    return (
      <div className={h.kpis}>
        {[0, 1, 2, 3].map((i) => <Card key={i}><Skeleton height={120} /></Card>)}
      </div>
    );
  const todo = o.pending_write_offs + o.open_counts.length;
  return (
    <>
      <div className={h.kpis}>
        <Kpi label={t("home.sales_today")} value={formatPaise(d.today.sales_paise ?? 0)}
          footer={<Link to={`/invoices?from=${d.today.date}&to=${d.today.date}`}>{t("home.view_todays_invoices")}</Link>}>
          <VsYesterday today={d.today.sales_paise ?? 0} yesterday={o.yesterday_sales_paise} />
          <div className={h.salesMeta}>
            <span className={h.stack}>
              <span>{tn("home.invoices_n", d.today.invoices_created)} · {t("home.items_sent_n", { n: formatQty(d.today.items_sent) })}</span>
              {d.today.invoices_created > 0 && (
                <span className={h.kpiSub}>{t("home.avg_order", { amount: formatPaise(Math.round((d.today.sales_paise ?? 0) / d.today.invoices_created)) })}</span>
              )}
            </span>
            <Sparkline values={o.sales_by_day.slice(-7).map((x) => x.sales_paise)} />
          </div>
        </Kpi>
        <Kpi label={t("home.cod_pending")} value={formatPaise(o.cod_pending_paise)}
          footer={<ButtonLink to="/invoices?payment_status=cod_pending" variant="secondary" size="sm" block>{t("home.view_details")}</ButtonLink>}>
          {o.cod_pending_count > 0
            ? <span><StatusChip tone="warning">{tn("home.cod_awaiting", o.cod_pending_count)}</StatusChip></span>
            : <span className={h.kpiSub}>{t("home.cod_none")}</span>}
          {o.cod_orders.length > 0 && (
            <ul className={h.codList}>
              {o.cod_orders.map((c) => (
                <li key={c.id}>
                  <Link to={`/invoices/${c.id}`} className={h.codNo}>{c.invoice_number}</Link>
                  <span className={h.kpiSub}>
                    {t("home.cod_due_from", { name: c.customer_name ?? t("invoice.walk_in") })}
                    {" · "}
                    {c.dispatched_at ? t("home.cod_dispatched") : t("home.cod_not_dispatched")}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Kpi>
        <Kpi label={t("home.to_do")} value={todo ? tn("home.pending_actions", todo) : t("home.all_done")}>
          <ul className={h.todo}>
            <TodoRow tone="warning" icon={<ClipboardCheck size={20} aria-hidden="true" />}
              title={t("home.pending_write_offs")}
              sub={o.pending_write_offs ? tn("home.todo_write_offs_sub", o.pending_write_offs) : t("home.todo_nothing_waiting")}
              to="/write-offs?status=pending"
              action={o.pending_write_offs ? t("home.todo_review_n", { count: o.pending_write_offs }) : t("home.todo_view")}
              actionLabel={o.pending_write_offs ? t("home.todo_review_aria", { count: o.pending_write_offs }) : t("home.todo_view_aria")}
              urgent={o.pending_write_offs > 0} />
            {o.open_counts.map((c) => (
              <TodoRow key={c.id} tone="info" icon={<ScanBarcode size={20} aria-hidden="true" />}
                title={t("home.todo_count_title", { location: c.location_code })}
                sub={t("home.todo_count_sub", { period: formatPeriod(c.period) })}
                to={`/counts/${c.id}`}
                action={t("home.open_count_link")}
                actionLabel={t("home.todo_open_count_aria", { location: c.location_code, period: formatPeriod(c.period) })} />
            ))}
            {o.open_counts.length === 0 && <li className={h.todoEmpty}>{t("home.no_open_counts")}</li>}
          </ul>
        </Kpi>
        <Kpi label={t("home.expenses_today")} value={formatPaise(o.expenses_today_paise)}
          footer={<Link to="/expenses">{t("home.view_expenses")}</Link>}>
          <span className={h.kpiSub}>
            {tn("home.entries", o.expenses_today_count)}
            {o.expense_categories_today.length > 0 && t("home.expense_for", { names: o.expense_categories_today.map((x) => x.name).join(t("common.list_sep")) })}
          </span>
          {o.daily_expense_budget_paise !== null && <Budget spent={o.expenses_today_paise} budget={o.daily_expense_budget_paise} />}
        </Kpi>
      </div>
      <div className={h.columns}>
        <SalesCard o={o} />
        <HomeAlerts />
      </div>
      <div className={`${h.columns} ${h.wideLeft}`}>
        <RecentInvoices />
        <TopItems items={o.top_items_today} />
      </div>
    </>
  );
}

type Range = "today" | "week" | "month";

function SalesCard({ o }: { o: NonNullable<Home["owner_only"]> }) {
  const [range, setRange] = useState<Range>("today");
  const points: ChartPoint[] = useMemo(() => {
    if (range !== "today")
      return o.sales_by_day.slice(range === "week" ? -7 : -30).map((x) => ({ label: dayLabel.format(isoToUtc(x.date)), value: x.sales_paise }));
    const sold = o.sales_by_hour.filter((x) => x.sales_paise > 0).map((x) => x.hour);
    const from = Math.min(9, ...sold);
    const to = Math.max(21, ...sold);
    return o.sales_by_hour.filter((x) => x.hour >= from && x.hour <= to).map((x) => ({ label: hourLabel(x.hour), value: x.sales_paise }));
  }, [o, range]);
  const peakIndex = points.reduce((best, p, i) => (p.value > 0 && (best < 0 || p.value > points[best]!.value) ? i : best), -1);
  const peak = peakIndex >= 0 ? points[peakIndex]! : null;
  const title = t(`home.sales_chart_${range}`);
  const both = o.store_sales_paise + o.online_sales_paise;
  const storePct = both ? Math.round((o.store_sales_paise / both) * 100) : 0;
  return (
    <Card>
      <div className={h.cardHead}>
        <div>
          <h2>{title}</h2>
          <p className={h.muted}>
            {peak ? t(range === "today" ? "home.peak_hour" : "home.best_day", { when: peak.label, amount: formatPaise(peak.value) }) : t("home.no_sales_yet")}
          </p>
        </div>
        <SegmentedControl label={t("home.sales_range")} value={range} onChange={setRange}
          options={[{ value: "today", label: t("dates.today") }, { value: "week", label: t("home.last_7_days") }, { value: "month", label: t("home.last_30_days") }]} />
      </div>
      <AreaChart label={title} points={points} format={(v) => formatPaise(v)} tick={tickRupees}
        xEvery={range === "today" ? 3 : range === "week" ? 1 : 5}
        callout={peak ? { index: peakIndex, text: t(range === "today" ? "home.peak_callout" : "home.best_callout", { when: peak.label, amount: formatPaise(peak.value) }) } : undefined} />
      {range === "today" && both > 0 && (
        <p className={h.channelSplit}>
          <span className={h.splitStore} aria-hidden="true" />{t("home.store_share", { pct: String(storePct) })}
          <span className={h.splitOnline} aria-hidden="true" />{t("home.online_share", { pct: String(100 - storePct) })}
        </p>
      )}
    </Card>
  );
}

/** "+18.4% vs yesterday (₹21,320.00)", or a plain note when there were no sales yesterday. Arrow and sign, never colour alone. */
function VsYesterday({ today, yesterday }: { today: number; yesterday: number }) {
  if (!yesterday) return <span className={h.kpiSub}>{t("home.no_sales_yesterday")}</span>;
  const pct = Math.round(((today - yesterday) / yesterday) * 1000) / 10;
  const up = pct >= 0;
  return (
    <span className={h.vs}>
      <StatusChip tone={up ? "success" : "danger"} icon={up ? <TrendingUp size={14} aria-hidden="true" /> : <TrendingDown size={14} aria-hidden="true" />}>
        {t(up ? "home.change_up" : "home.change_down", { pct: String(Math.abs(pct)) })}
      </StatusChip>
      <span className={h.kpiSub}>{t("home.vs_yesterday", { amount: formatPaise(yesterday) })}</span>
    </span>
  );
}

/** The last 7 days' sales as a small line; decoration only (the chart's "Last 7 days" has the figures). */
function Sparkline({ values }: { values: number[] }) {
  const w = 96;
  const ht = 32;
  const max = Math.max(1, ...values);
  const xs = values.map((_, i) => (values.length < 2 ? w / 2 : (i * (w - 4)) / (values.length - 1) + 2));
  const ys = values.map((v) => ht - 3 - (v / max) * (ht - 6));
  const line = smoothPath(xs, ys);
  return (
    <svg width={w} height={ht} viewBox={`0 0 ${w} ${ht}`} aria-hidden="true" className={h.spark}>
      <path d={`${line}L${xs[xs.length - 1]},${ht}L${xs[0]},${ht}Z`} className={h.sparkArea} />
      <path d={line} className={h.sparkLine} />
    </svg>
  );
}

/** Today's spending against the daily budget: a bar with the share in words. */
function Budget({ spent, budget }: { spent: number; budget: number }) {
  const pct = Math.round((spent / budget) * 100);
  const over = spent > budget;
  return (
    <div className={h.budget}>
      <div className={h.budgetTrack} role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(pct, 100)}
        aria-label={t("home.budget_label")}>
        <span className={`${h.budgetFill} ${over ? h.budgetOver : ""}`} style={{ width: `${Math.min(pct, 100)}%` }} />
      </div>
      <span className={h.kpiSub}>
        {over ? t("home.budget_over", { amount: formatPaise(spent - budget) }) : t("home.budget_used", { pct: String(pct), budget: formatPaise(budget) })}
      </span>
    </div>
  );
}

/** What sold most today, by pieces. */
function TopItems({ items }: { items: NonNullable<Home["owner_only"]>["top_items_today"] }) {
  return (
    <Card>
      <div className={h.cardHead}>
        <h2>{t("home.top_items")}</h2>
        <Link to="/stock">{t("home.see_stock")}</Link>
      </div>
      {items.length === 0 ? <EmptyState title={t("home.no_sales_yet")} /> : (
        <ol className={h.topList}>
          {items.map((x, i) => (
            <li key={x.variant_id}>
              <span className={h.topRank} aria-hidden="true">{i + 1}</span>
              <Link to={`/catalogue/variants/${x.variant_id}`} className={h.topName}>
                <span>{x.product_name}</span>
                <span className={h.sub}>{x.sku}</span>
              </Link>
              <span className={h.topFigures}>
                <strong className="num">{t("home.top_qty", { qty: formatQty(x.qty) })}</strong>
                <span className={`num ${h.sub}`}>{formatPaise(x.sales_paise)}</span>
              </span>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

function RecentInvoices() {
  const { isOwner } = useAuth();
  const list = useList<Invoice>("/invoices", { limit: 5 }, { staleTime: STALE.home });
  const columns: Column<Invoice>[] = [
    { key: "no", header: t("invoice.number_date"), cell: (i) => (
      <span className={h.stack}>
        <span className={h.invNo}>{i.invoice_number}</span>
        <span className={h.sub}>{formatWhen(i.created_at)} · {i.location_code}</span>
      </span>
    ) },
    { key: "customer", header: t("invoice.customer"), cell: (i) => <CustomerCell name={i.customer_name} /> },
    { key: "payment", header: t("home.payment"), cell: (i) => <PaymentMode type={i.payment_type} />, from: "lg" },
    { key: "status", header: t("invoice.status"), cell: (i) => <InvoiceStatus inv={i} /> },
    { key: "total", header: t("invoice.total"), align: "right", cell: (i) => <strong className="num">{formatPaise(i.total_paise)}</strong> },
    { key: "actions", header: <span className="visually-hidden">{t("home.actions")}</span>, align: "right", cell: (i) => <InvoiceRowActions inv={i} isOwner={isOwner} /> },
  ];
  return (
    <Card>
      <div className={h.cardHead}>
        <div>
          <h2>{isOwner ? t("home.recent_invoices") : t("home.my_recent_invoices")}</h2>
          {list.total !== undefined && list.items.length > 0 && (
            <p className={h.muted}>{t("home.showing_of", { shown: String(Math.min(5, list.items.length)), total: String(list.total) })}</p>
          )}
        </div>
        <Link to="/invoices">{t("home.view_all_invoices")}</Link>
      </div>
      {list.isPending ? <Skeleton height={160} /> : list.isError ? <ErrorPanel error={list.error} retry={() => void list.refetch()} /> :
        list.items.length === 0 ? <EmptyState title={t("invoice.none_title")} /> : (
          <DataView label={t("home.recent_invoices")} rows={list.items.slice(0, 5)} rowKey={(i) => i.id} columns={columns} href={(i) => `/invoices/${i.id}`}
            card={(i) => ({ title: i.invoice_number,
              meta: [i.customer_name, tEnum("payment_type", i.payment_type), formatWhen(i.created_at)].filter(Boolean).join(" · "),
              side: <><strong className="num">{formatPaise(i.total_paise)}</strong><InvoiceStatus inv={i} /></> })} />
        )}
    </Card>
  );
}

type AlertTab = "all" | "stock" | "orders";
const ALERT_STYLE: Record<string, { tone: "warning" | "danger" | "info"; Icon: typeof Info }> = {
  low_stock: { tone: "warning", Icon: AlertTriangle },
  out_of_stock: { tone: "danger", Icon: PackageX },
  system_check: { tone: "danger", Icon: AlertTriangle },
  new_order: { tone: "info", Icon: Info },
};

function HomeAlerts() {
  const { open, loaded, markSeen } = useAlerts();
  const [tab, setTab] = useState<AlertTab>("all");
  const shown = open.filter((a: Alert) =>
    tab === "all" ? true : tab === "stock" ? a.alert_type === "low_stock" || a.alert_type === "out_of_stock" : a.alert_type === "new_order");
  const first = shown.slice(0, 3);
  const stockN = open.filter((a) => a.alert_type === "low_stock" || a.alert_type === "out_of_stock").length;
  const ordersN = open.filter((a) => a.alert_type === "new_order").length;
  return (
    <Card className={h.alerts}>
      <div className={h.cardHead}>
        <h2>{t("home.alerts", { count: open.length })}</h2>
        <Link to="/alerts">{t("home.view_all_n", { n: open.length })}</Link>
      </div>
      <SegmentedControl label={t("alerts.view")} value={tab} onChange={setTab}
        options={[{ value: "all", label: t("home.alerts_all_n", { count: String(open.length) }) },
          { value: "stock", label: t("home.alerts_stock_n", { count: String(stockN) }) },
          { value: "orders", label: t("home.alerts_orders_n", { count: String(ordersN) }) }]} />
      {!loaded ? (
        <Skeleton height={160} />
      ) : first.length === 0 ? (
        <EmptyState title={t("alerts.none_open")} />
      ) : (
        <ul className={h.alertList}>
          {first.map((a) => {
            const st = ALERT_STYLE[a.alert_type] ?? ALERT_STYLE.new_order!;
            return (
              <li key={a.id} className={`${h.alert} ${h[st.tone]}`}>
                <st.Icon size={20} aria-hidden="true" className={h.alertIcon} />
                <div className={h.alertBody}>
                  <span className={h.alertHead}>
                    <strong>{t(`enums.alert_type.${a.alert_type}`)}</strong>
                    <span className={h.muted}>{formatTime(a.updated_at)}</span>
                  </span>
                  <p>{a.message}</p>
                  <div className={h.alertFoot}>
                    <AlertAction a={a} />
                    <Button variant="secondary" size="sm" onClick={() => void markSeen(a.id)}>{t("alerts.mark_seen")}</Button>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {shown.length > first.length && (
        <Link to="/alerts" className={h.moreLink}>{tn("home.more_alerts", shown.length - first.length)}<ArrowRight size={16} aria-hidden="true" /></Link>
      )}
    </Card>
  );
}

/** The next step for an alert: reorder a low item, or open the new order. */
function AlertAction({ a }: { a: Alert }) {
  const { isOwner } = useAuth();
  if ((a.alert_type === "low_stock" || a.alert_type === "out_of_stock") && a.variant_id && isOwner)
    return <ButtonLink to={`/purchases/new?reorder=${a.variant_id}${a.location_id ? `&location=${a.location_id}` : ""}`} variant="secondary" size="sm">{t("home.alert_reorder")}</ButtonLink>;
  const inv = typeof a.payload.invoice_id === "string" ? a.payload.invoice_id : null;
  if (a.alert_type === "new_order" && inv)
    return <ButtonLink to={`/invoices/${inv}`} variant="secondary" size="sm">{t("home.alert_view_order")}</ButtonLink>;
  return null;
}

function StaffHome({ d }: { d: Home | undefined }) {
  return (
    <>
      <div className={h.kpis}>
        <Kpi label={t("home.my_invoices")} value={d ? d.today.invoices_created : <Skeleton width={60} height={32} />}
          footer={d && <span>{formatDate(d.today.date)}</span>} />
        <Kpi label={t("home.my_items")} value={d ? formatQty(d.today.items_sent) : <Skeleton width={60} height={32} />}
          footer={<Link to="/me/today">{t("home.see_my_day")}</Link>} />
      </div>
      <RecentInvoices />
    </>
  );
}

/** "2026-12" -> "December 2026"; anything else is shown as it came. */
function formatPeriod(period: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(period);
  if (!m) return period;
  return new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, 1)));
}

/** One to-do: icon, what it is, a line of context, and one clear action button. */
function TodoRow({ tone, icon, title, sub, to, action, actionLabel, urgent }: {
  tone: "warning" | "info"; icon: ReactNode; title: string; sub: string; to: string; action: string; actionLabel: string; urgent?: boolean;
}) {
  return (
    <li className={h.todoRow}>
      <span className={`${h.todoIcon} ${h[tone]}`}>{icon}</span>
      <span className={h.todoText}>
        <span className={h.todoTitle}>{title}</span>
        <span className={h.todoSub}>{sub}</span>
      </span>
      <ButtonLink to={to} variant="secondary" size="sm" className={`${h.todoAction} ${urgent ? h.todoUrgent : ""}`}
        aria-label={actionLabel}>
        {action}
        <ArrowRight size={16} aria-hidden="true" />
      </ButtonLink>
    </li>
  );
}



