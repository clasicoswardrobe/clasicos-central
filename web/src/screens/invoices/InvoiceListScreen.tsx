import { FileDown, Plus, Printer } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router";
import type { Invoice, InvoiceSummary } from "../../api/types";
import { useAuth } from "../../app/auth";
import { useDebounced, useLocations, useToday } from "../../app/hooks";
import { Page } from "../../app/Page";
import { useItem, useList } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import {
  Button, ButtonLink, DataView, DateRangePicker, EmptyState, SegmentedControl, SelectField, Skeleton, SkeletonList, TextField,
  type Column,
} from "../../design/components";
import { t, tn } from "../../i18n";
import { presetRange } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { StatCard, StatRow, apiHref } from "../common/StatCard";
import st from "../common/list.module.css";
import { CustomerCell, formatWhen, InvoiceRowActions, PaymentMode } from "./cells";
import c from "./invoices.module.css";
import { InvoiceStatus } from "./status";

type Tab = "all" | "paid" | "cod_pending" | "cancelled";
const TABS: Tab[] = ["all", "paid", "cod_pending", "cancelled"];
const PAYMENT_TYPES = ["cash", "upi", "card", "cod", "marketplace"] as const;
const NUM = new Intl.NumberFormat("en-IN");
const MAX_PRINT = 100;

/** Invoices (Phase 2, 5.4). Staff see their own, with counts but no totals in the cards; the default range is this month. */
export default function InvoiceListScreen() {
  const { isOwner } = useAuth();
  const today = useToday();
  const [params, setParams] = useSearchParams();
  // ?payment_status=cod_pending (from Home) is the COD tab; any date then, since old COD orders still need collecting
  const legacyCod = params.get("payment_status") === "cod_pending";
  const rawTab = params.get("tab") ?? (legacyCod ? "cod_pending" : "all");
  const tab: Tab = TABS.includes(rawTab as Tab) ? (rawTab as Tab) : "all";
  const [range, setRange] = useState(() => ({
    from: params.get("from") ?? (legacyCod ? "" : presetRange("this_month", today).from),
    to: params.get("to") ?? (legacyCod ? "" : today),
  }));
  const [q, setQ] = useState(params.get("q") ?? "");
  const [location, setLocation] = useState(params.get("location_id") ?? "");
  const [payment, setPayment] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const locs = useLocations();
  const setTab = (v: Tab) => {
    setSelected(new Set());
    const next = new URLSearchParams(params);
    next.delete("payment_status");
    if (v === "all") next.delete("tab");
    else next.set("tab", v);
    setParams(next, { replace: true });
  };

  const scope = {
    from: range.from || undefined, to: range.to || undefined, q: q.trim() || undefined,
    location_id: location || undefined, payment_type: payment || undefined, customer_id: params.get("customer_id") ?? undefined,
  };
  const filters = { ...scope, state: tab === "all" ? undefined : tab };
  const list = useList<Invoice>("/invoices", useDebounced(filters, 250));
  const summary = useItem<InvoiceSummary>("/invoices/summary", useDebounced(scope, 250));
  const sm = summary.data;
  const chosen = list.items.filter((i) => selected.has(i.id));
  const printHref = (rows: Invoice[], download = false) =>
    apiHref("/invoices/print", { ids: rows.slice(0, MAX_PRINT).map((i) => i.id), download: download ? "true" : undefined });


  const columns: Column<Invoice>[] = [
    { key: "number", header: t("invoice.number_date"), cell: (i) => (
      <span className={c.stack}>
        <span className={c.invNo}>{i.invoice_number}</span>
        <span className={st.meta}>
          <span className={`${c.when} ${c.sub}`}>{formatWhen(i.created_at)}</span>
          <span className={st.tag}>{i.location_code}</span>
        </span>
      </span>
    ) },
    { key: "customer", header: t("invoice.customer"), cell: (i) => <CustomerCell name={i.customer_name} /> },
    { key: "payment", header: t("invoice.payment"), cell: (i) => <PaymentMode type={i.payment_type} />, from: "lg" },
    { key: "status", header: t("invoice.status"), cell: (i) => <InvoiceStatus inv={i} /> },
    { key: "total", header: t("invoice.total"), align: "right", cell: (i) => <span className={`num ${c.total}`}>{formatPaise(i.total_paise)}</span> },
    { key: "actions", header: <span className="visually-hidden">{t("common.actions")}</span>, align: "right",
      cell: (i) => <InvoiceRowActions inv={i} isOwner={isOwner} /> },
  ];

  const count = (n: number | undefined) => NUM.format(n ?? 0);
  const tabs: { value: Tab; label: string }[] = [
    { value: "all", label: t("invoice.tab_all", { count: count(sm?.all) }) },
    { value: "paid", label: t("invoice.tab_paid", { count: count(sm?.paid) }) },
    { value: "cod_pending", label: t("invoice.tab_cod", { count: count(sm?.cod_pending) }) },
    { value: "cancelled", label: t("invoice.tab_cancelled", { count: count(sm?.cancelled) }) },
  ];
  const pct = sm?.total_paise ? Math.round(((sm.collected_paise ?? 0) / sm.total_paise) * 1000) / 10 : 0;

  return (
    <Page title={isOwner ? t("invoice.list_title") : t("invoice.my_list_title")}
      subtitle={sm && (sm.total_paise !== undefined
        ? t("invoice.subtitle_total", { count: tn("invoice.subtitle", sm.issued), total: formatPaise(sm.total_paise) })
        : tn("invoice.subtitle", sm.issued))}
      actions={
        <>
          {isOwner && (
            <a className={`${st.linkButton} ${st.collapse}`} href={apiHref("/exports/invoice-list", { ...scope, state: filters.state })} download title={t("invoice.export_csv")}>
              <FileDown size={18} aria-hidden="true" />
              <span className={st.linkText}>{t("invoice.export_csv")}</span>
            </a>
          )}
          <ButtonLink to="/invoices/new" icon={<Plus size={18} aria-hidden="true" />}>{t("invoice.new")}</ButtonLink>
        </>
      }>
      {summary.isPending ? <Skeleton height={96} /> : sm && (
        <StatRow>
          {sm.total_paise !== undefined
            ? <StatCard label={t("invoice.stat_total")} value={formatPaise(sm.total_paise)} sub={tn("invoice.stat_total_sub", sm.issued)} />
            : <StatCard label={t("invoice.stat_invoices")} value={count(sm.issued)} />}
          {sm.collected_paise !== undefined
            ? <StatCard label={t("invoice.stat_collected")} value={formatPaise(sm.collected_paise)}
                sub={t("invoice.stat_collected_sub", { count: count(sm.paid), pct: String(pct) })} />
            : <StatCard label={t("invoice.stat_paid")} value={count(sm.paid)} />}
          <StatCard label={t("invoice.stat_cod")} tone={sm.cod_pending ? "warning" : undefined}
            value={sm.cod_pending_paise !== undefined ? formatPaise(sm.cod_pending_paise) : count(sm.cod_pending)}
            sub={sm.cod_pending ? tn("invoice.stat_cod_sub", sm.cod_pending) : t("invoice.stat_cod_none")}
            foot={sm.cod_pending > 0 && tab !== "cod_pending" && <Button variant="text" size="sm" onClick={() => setTab("cod_pending")}>{t("invoice.see_cod")}</Button>} />
          <StatCard label={t("invoice.stat_cancelled")} tone={sm.cancelled ? "danger" : undefined}
            value={sm.cancelled_paise !== undefined ? formatPaise(sm.cancelled_paise) : count(sm.cancelled)}
            sub={tn("invoice.stat_cancelled_sub", sm.cancelled)} />
        </StatRow>
      )}
      <div className={st.toolbar}>
        <TextField className={st.search} label={t("invoice.search")} hideLabel type="search" value={q} onChange={(e) => setQ(e.target.value)}
          placeholder={t("invoice.search_list_placeholder")} />
        <DateRangePicker label={t("dates.range")} value={range} onChange={(r) => { setSelected(new Set()); setRange(r); }} today={today} />
        <SelectField className={st.select} label={t("invoice.location")} hideLabel value={location} onChange={(e) => { setSelected(new Set()); setLocation(e.target.value); }}
          options={[{ value: "", label: t("invoice.all_locations") },
            ...(locs.data?.items ?? []).filter((l) => l.type === "store" || l.type === "godown").map((l) => ({ value: l.id, label: `${l.name} (${l.code})` }))]} />
        <SelectField className={st.select} label={t("invoice.payment")} hideLabel value={payment} onChange={(e) => { setSelected(new Set()); setPayment(e.target.value); }}
          options={[{ value: "", label: t("invoice.all_payments") }, ...PAYMENT_TYPES.map((p) => ({ value: p, label: t(`enums.payment_type.${p}`) }))]} />
      </div>
      <SegmentedControl<Tab> label={t("invoice.tabs")} value={tab} onChange={setTab} options={tabs} />
      {chosen.length > 0 && (
        <div className={st.bulkBar} role="region" aria-label={tn("invoice.selected_n", chosen.length)}>
          <strong>{tn("invoice.selected_n", chosen.length)}</strong>
          <span className={st.bulkActions}>
            <a className={st.linkButton} href={printHref(chosen)} target="_blank" rel="noopener" title={chosen.length > MAX_PRINT ? t("invoice.print_limit") : undefined}>
              <Printer size={18} aria-hidden="true" />
              {t("invoice.print_selected")}
            </a>
            <a className={st.linkButton} href={printHref(chosen, true)} download>
              <FileDown size={18} aria-hidden="true" />
              {t("invoice.download_selected")}
            </a>
            {isOwner && (
              <a className={st.linkButton} href={apiHref("/exports/invoice-list", { ids: chosen.map((i) => i.id) })} download>
                <FileDown size={18} aria-hidden="true" />
                {t("invoice.export_selected")}
              </a>
            )}
            <Button size="sm" variant="text" onClick={() => setSelected(new Set())}>{t("invoice.clear_selection")}</Button>
          </span>
        </div>
      )}
      {list.isPending ? (
        <SkeletonList label={t("common.loading")} />
      ) : list.isError ? (
        <ErrorPanel error={list.error} retry={() => void list.refetch()} />
      ) : list.items.length === 0 ? (
        <EmptyState title={t("invoice.none_title")} action={<ButtonLink to="/invoices/new">{t("invoice.new")}</ButtonLink>}>
          {t("invoice.none_body")}
        </EmptyState>
      ) : (
        <DataView
          label={t("invoice.list_title")}
          rows={list.items}
          rowKey={(i) => i.id}
          columns={columns}
          href={(i) => `/invoices/${i.id}`}
          selection={{ selected, onChange: setSelected, rowLabel: (i) => t("invoice.select_row", { number: i.invoice_number }) }}
          card={(i) => ({
            title: i.invoice_number,
            meta: [i.customer_name ?? t("invoice.walk_in"), formatWhen(i.created_at)].join(" · "),
            side: (
              <>
                <strong className="num">{formatPaise(i.total_paise)}</strong>
                <InvoiceStatus inv={i} />
              </>
            ),
          })}
          hasMore={list.hasNextPage}
          loadingMore={list.isFetchingNextPage}
          onLoadMore={() => void list.fetchNextPage()}
          total={list.total}
          totalCapped={list.totalCapped}
        />
      )}
    </Page>
  );
}
