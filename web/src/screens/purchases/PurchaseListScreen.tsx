import { useQueryClient } from "@tanstack/react-query";
import { Download, Eye, FileDown, Paperclip, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api } from "../../api/client";
import type { Page as P, Purchase, PurchaseDraft, PurchaseSummary, Supplier } from "../../api/types";
import { useAuth } from "../../app/auth";
import { useDebounced, useToday } from "../../app/hooks";
import { Page } from "../../app/Page";
import { invalidate, useItem, useList } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import {
  Button, ButtonLink, ConfirmDialog, DataView, DateRangePicker, EmptyState, SegmentedControl, SelectField, Skeleton, SkeletonList,
  TextField, formatRange, useToast, type Column,
} from "../../design/components";
import { t, tn } from "../../i18n";
import { formatDate, formatDateTime, presetRange } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import { MarkPaidDialog, PurchaseState } from "./payment";
import p from "./purchases.module.css";
import { StatCard, StatRow, apiHref } from "../common/StatCard";

type Tab = "all" | "unpaid" | "reversed" | "drafts";
const NUM = new Intl.NumberFormat("en-IN");
const PCT = new Intl.NumberFormat("en-IN", { style: "percent", maximumFractionDigits: 1 });

/** Purchases (Phase 2, 5.9): the owner records and pays bills; staff can view (without money). */
export default function PurchaseListScreen() {
  const { isOwner } = useAuth();
  const today = useToday();
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Tab | null) ?? "all";
  const setTab = (next: Tab) => setParams(next === "all" ? {} : { tab: next }, { replace: true });
  const [range, setRange] = useState(() => presetRange("this_month", today));
  const [q, setQ] = useState("");
  // From Suppliers: ?supplier=id shows that supplier's bills.
  const [supplier, setSupplier] = useState(() => params.get("supplier") ?? "");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [paying, setPaying] = useState(false);

  // "Unpaid" shows everything still owed, whatever the dates; the other tabs follow the date range.
  const dates = tab === "unpaid" ? {} : { from: range.from, to: range.to };
  const filters = { ...dates, supplier_id: supplier || undefined, q: q.trim() || undefined,
    status: tab === "reversed" ? "reversed" : undefined, payment: tab === "unpaid" ? "unpaid" : undefined };
  const listParams = useDebounced(filters, 250);
  const list = useList<Purchase>("/purchases", listParams, { enabled: tab !== "drafts" });
  const summary = useItem<PurchaseSummary>("/purchases/summary", { from: range.from, to: range.to, supplier_id: supplier || undefined });
  const drafts = useItem<{ items: PurchaseDraft[] }>(isOwner ? "/purchase-drafts" : null);
  const suppliers = useItem<P<Supplier>>("/suppliers", { limit: 200 });
  const sm = summary.data;
  const draftCount = drafts.data?.items.length ?? 0;
  const chosen = list.items.filter((x) => selected.has(x.id));
  const allUnpaid = chosen.length > 0 && chosen.every((x) => x.status !== "reversed" && x.payment_status === "unpaid");

  const columns: Column<Purchase>[] = [
    { key: "date", header: t("purchase.bill_date"), cell: (r) => (
      <span className={p.stack}>
        <span className={p.strong}>{formatDate(r.bill_date)}</span>
        <span className={p.sub}>{t("purchase.items_n", { qty: formatQty(r.items_qty ?? "0") })} · {tn("purchase.lines_n", r.lines_count ?? 0)}</span>
      </span>
    ) },
    { key: "bill", header: t("purchase.bill_number"), cell: (r) => (
      <span className={p.stack}>
        <span className={`${p.strong} ${p.withIcon}`}>
          {r.bill_number}
          {r.bill_attachment_id && <Paperclip size={14} aria-label={t("purchase.bill_attached")} className={p.clip} />}
        </span>
        {r.location_code && <span className={p.sub}>{t("purchase.at_location", { location: r.location_code })}</span>}
      </span>
    ) },
    { key: "supplier", header: t("purchase.supplier"), cell: (r) => (
      <span className={p.stack}>
        <span className={p.strong}>{r.supplier_name}</span>
        <Tags names={r.categories ?? []} />
      </span>
    ) },
    { key: "payment", header: t("purchase.payment"), cell: (r) => <PurchaseState pu={r} /> },
    ...(isOwner ? ([{ key: "total", header: t("purchase.total"), align: "right",
      cell: (r: Purchase) => <strong className={`num ${p.nowrap}`}>{formatPaise(r.total_paise ?? 0)}</strong> }] as Column<Purchase>[]) : []),
    { key: "actions", header: <span className="visually-hidden">{t("common.actions")}</span>, align: "right", cell: (r) => (
      <span className={p.rowActions}>
        {isOwner && (r.bill_attachment_id ? (
          <a className={p.iconAction} href={`/api/v1/attachments/${r.bill_attachment_id}`} download={r.bill_file_name ?? undefined}
            onClick={(e) => e.stopPropagation()} aria-label={t("purchase.download_bill_named", { bill: r.bill_number })} title={t("purchase.download_bill")}>
            <Download size={18} aria-hidden="true" />
          </a>
        ) : (
          <span className={`${p.iconAction} ${p.iconOff}`} title={t("purchase.no_bill")}>
            <Download size={18} aria-hidden="true" />
            <span className="visually-hidden">{t("purchase.no_bill")}</span>
          </span>
        ))}
        <Link to={`/purchases/${r.id}`} className={p.iconAction} onClick={(e) => e.stopPropagation()}
          aria-label={t("purchase.view_named", { bill: r.bill_number })} title={t("purchase.view")}>
          <Eye size={18} aria-hidden="true" />
        </Link>
      </span>
    ) },
  ];

  const rangeText = formatRange(range);
  const exportHref = apiHref("/exports/purchases", filters as Record<string, string | undefined>);
  return (
    <Page title={t("purchase.list_title")}
      subtitle={sm ? (isOwner
        ? tn("purchase.subtitle_owner", sm.bills, { total: formatPaise(sm.total_paise ?? 0), range: rangeText })
        : tn("purchase.subtitle_staff", sm.bills, { range: rangeText })) : undefined}
      actions={isOwner && (
        <>
          {tab !== "drafts" && (
            <a className={p.exportLink} href={exportHref} download>
              <FileDown size={18} aria-hidden="true" />
              {t("purchase.export_csv")}
            </a>
          )}
          <ButtonLink to="/purchases/new" icon={<Plus size={18} aria-hidden="true" />}>{t("purchase.new")}</ButtonLink>
        </>
      )}>
      {summary.isPending ? <Skeleton height={96} /> : sm && (
        <StatRow>
          {isOwner && <StatCard label={t("purchase.stat_total")} value={formatPaise(sm.total_paise ?? 0)} sub={trend(sm)} />}
          <StatCard label={t("purchase.stat_unpaid")} tone={sm.overdue_count ? "danger" : sm.unpaid_count ? "warning" : undefined}
            value={isOwner ? formatPaise(sm.unpaid_paise ?? 0) : NUM.format(sm.unpaid_count)}
            sub={sm.unpaid_count
              ? [tn("purchase.stat_unpaid_sub", sm.unpaid_count), sm.overdue_count ? tn("purchase.stat_overdue", sm.overdue_count) : ""].filter(Boolean).join(" · ")
              : t("purchase.stat_all_paid")} />
          <StatCard label={t("purchase.stat_top")} value={sm.top_supplier?.name ?? t("purchase.no_top")}
            sub={sm.top_supplier ? (isOwner
              ? tn("purchase.stat_top_sub_owner", sm.top_supplier.bills, { total: formatPaise(sm.top_supplier.total_paise ?? 0) })
              : tn("purchase.stat_top_sub_staff", sm.top_supplier.bills)) : undefined} />
          <StatCard label={t("purchase.stat_bills")} value={NUM.format(sm.bills)}
            sub={[t("purchase.stat_bills_sub", { items: formatQty(sm.items_qty), suppliers: NUM.format(sm.suppliers) }),
              sm.reversed ? tn("purchase.reversed_n", sm.reversed) : ""].filter(Boolean).join(" · ")} />
        </StatRow>
      )}
      {tab !== "drafts" && (
        <div className={p.toolbar}>
          <TextField className={p.search} label={t("purchase.search")} hideLabel type="search" value={q}
            onChange={(e) => setQ(e.target.value)} placeholder={t("purchase.search_placeholder")} />
          {tab !== "unpaid" && <DateRangePicker label={t("dates.range")} value={range} onChange={setRange} today={today} />}
          <SelectField className={p.supplier} label={t("purchase.supplier")} hideLabel value={supplier} onChange={(e) => setSupplier(e.target.value)}
            options={[{ value: "", label: t("purchase.all_suppliers") }, ...(suppliers.data?.items ?? []).map((x) => ({ value: x.id, label: x.name }))]} />
        </div>
      )}
      <SegmentedControl label={t("purchase.view_tabs")} value={tab} onChange={(v) => { setSelected(new Set()); setTab(v); }}
        options={[
          { value: "all", label: t("purchase.tab_all") },
          { value: "unpaid", label: sm?.unpaid_count ? t("purchase.tab_count", { label: t("purchase.tab_unpaid"), count: sm.unpaid_count }) : t("purchase.tab_unpaid") },
          { value: "reversed", label: t("purchase.tab_reversed") },
          ...(isOwner ? [{ value: "drafts" as const, label: draftCount ? t("purchase.tab_count", { label: t("purchase.tab_drafts"), count: draftCount }) : t("purchase.tab_drafts") }] : []),
        ]} />
      {isOwner && selected.size > 0 && tab !== "drafts" && (
        <div className={p.bulkBar} role="region" aria-label={tn("purchase.selected_n", selected.size)}>
          <strong>{tn("purchase.selected_n", selected.size)}</strong>
          <span className={p.bulkActions}>
            <a className={p.exportLink} href={apiHref("/exports/purchases", { ids: [...selected] })} download>
              <FileDown size={18} aria-hidden="true" />
              {t("purchase.export_selected")}
            </a>
            <Button size="sm" onClick={() => setPaying(true)} disabled={!allUnpaid} title={allUnpaid ? undefined : t("purchase.mark_paid_only_unpaid")}>
              {t("purchase.mark_paid")}
            </Button>
            <Button size="sm" variant="text" onClick={() => setSelected(new Set())}>{t("purchase.clear_selection")}</Button>
          </span>
          {!allUnpaid && <span className={p.sub}>{t("purchase.mark_paid_only_unpaid")}</span>}
        </div>
      )}
      {tab === "drafts" ? (
        <DraftList drafts={drafts.data?.items} loading={drafts.isPending} error={drafts.error} retry={() => void drafts.refetch()} />
      ) : list.isPending ? (
        <SkeletonList label={t("common.loading")} />
      ) : list.isError ? (
        <ErrorPanel error={list.error} retry={() => void list.refetch()} />
      ) : list.items.length === 0 ? (
        <EmptyState title={t("purchase.none")} action={isOwner && <ButtonLink to="/purchases/new">{t("purchase.new")}</ButtonLink>} />
      ) : (
        <DataView label={t("purchase.list_title")} rows={list.items} rowKey={(r) => r.id} columns={columns} href={(r) => `/purchases/${r.id}`}
          selection={isOwner ? { selected, onChange: setSelected, rowLabel: (r) => t("purchase.select_bill", { bill: r.bill_number }) } : undefined}
          card={(r) => ({
            title: `${r.supplier_name ?? ""} · ${r.bill_number}`,
            meta: [formatDate(r.bill_date), t("purchase.items_n", { qty: formatQty(r.items_qty ?? "0") }),
              r.bill_attachment_id ? t("purchase.bill_attached") : ""].filter(Boolean).join(" · "),
            side: <>{isOwner && <strong className="num">{formatPaise(r.total_paise ?? 0)}</strong>}<PurchaseState pu={r} /></>,
          })}
          hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()} total={list.total} totalCapped={list.totalCapped} />
      )}
      <MarkPaidDialog open={paying} onOpenChange={setPaying} bills={chosen} onDone={() => setSelected(new Set())} />
    </Page>
  );
}

function DraftList({ drafts, loading, error, retry }: { drafts?: PurchaseDraft[]; loading: boolean; error: unknown; retry: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [removing, setRemoving] = useState<PurchaseDraft | null>(null);
  const [busy, setBusy] = useState(false);
  if (loading) return <SkeletonList label={t("common.loading")} />;
  if (error) return <ErrorPanel error={error} retry={retry} />;
  if (!drafts?.length) return <EmptyState title={t("purchase.drafts_none")} action={<ButtonLink to="/purchases/new">{t("purchase.new")}</ButtonLink>} />;
  const name = (d: PurchaseDraft) => d.bill_number || t("purchase.draft_no_bill");
  const columns: Column<PurchaseDraft>[] = [
    { key: "supplier", header: t("purchase.supplier"), cell: (d) => (
      <span className={p.stack}>
        <span className={p.strong}>{d.supplier_name ?? t("purchase.draft_untitled")}</span>
        {d.location_code && <span className={p.sub}>{t("purchase.at_location", { location: d.location_code })}</span>}
      </span>
    ) },
    { key: "bill", header: t("purchase.bill_number"), cell: (d) => (
      <span className={p.stack}>
        <span className={p.strong}>{name(d)}</span>
        {d.bill_date && <span className={p.sub}>{formatDate(d.bill_date)}</span>}
      </span>
    ) },
    { key: "lines", header: t("purchase.lines"), cell: (d) => tn("purchase.draft_lines", d.lines_count) },
    { key: "total", header: t("purchase.estimated_total"), align: "right", cell: (d) => <strong className="num">{formatPaise(d.total_paise)}</strong> },
    { key: "saved", header: t("purchase.last_saved"), cell: (d) => <span className={p.nowrap}>{formatDateTime(d.updated_at)}</span> },
    { key: "actions", header: <span className="visually-hidden">{t("common.actions")}</span>, align: "right", cell: (d) => (
      <span className={p.rowActions}>
        <button type="button" className={p.iconAction} aria-label={t("purchase.delete_draft_named", { bill: name(d) })} title={t("purchase.delete_draft")}
          onClick={(e) => { e.stopPropagation(); setRemoving(d); }}>
          <Trash2 size={18} aria-hidden="true" />
        </button>
        <ButtonLink to={`/purchases/new?draft=${d.id}`} variant="secondary" size="sm" aria-label={t("purchase.continue_draft_named", { bill: name(d) })}>
          {t("purchase.continue_draft")}
        </ButtonLink>
      </span>
    ) },
  ];
  return (
    <>
      <DataView label={t("purchase.tab_drafts")} rows={drafts} rowKey={(d) => d.id} columns={columns} href={(d) => `/purchases/new?draft=${d.id}`}
        card={(d) => ({ title: `${d.supplier_name ?? t("purchase.draft_untitled")} · ${name(d)}`,
          meta: [tn("purchase.draft_lines", d.lines_count), t("purchase.draft_saved_at", { when: formatDateTime(d.updated_at) })].join(" · "),
          side: <strong className="num">{formatPaise(d.total_paise)}</strong> })} />
      <ConfirmDialog open={removing !== null} onOpenChange={(o) => !o && setRemoving(null)} title={t("purchase.delete_draft_title")}
        description={t("purchase.delete_draft_body")} tone="danger" confirmLabel={t("purchase.delete_draft")} busy={busy}
        onConfirm={async () => {
          if (!removing) return;
          setBusy(true);
          try {
            await api.del(`/purchase-drafts/${removing.id}`);
            invalidate(qc, "/purchase-drafts");
            toast({ message: t("purchase.draft_deleted_toast") });
            setRemoving(null);
          } finally {
            setBusy(false);
          }
        }} />
    </>
  );
}

function trend(sm: PurchaseSummary): string {
  const now = sm.total_paise ?? 0;
  const before = sm.previous_total_paise;
  if (before == null) return "";
  if (before === 0) return now === 0 ? t("purchase.vs_previous_same") : t("purchase.vs_previous_none");
  const change = (now - before) / before;
  if (Math.abs(change) < 0.0005) return t("purchase.vs_previous_same");
  return t(change > 0 ? "purchase.vs_previous_up" : "purchase.vs_previous_down", { pct: PCT.format(Math.abs(change)) });
}

/** Up to two category tags, then "+n". */
function Tags({ names }: { names: string[] }) {
  if (!names.length) return null;
  return (
    <span className={p.tags}>
      {names.slice(0, 2).map((n) => <span key={n} className={p.tag}>{n}</span>)}
      {names.length > 2 && <span className={p.tag}>{t("purchase.more_categories", { n: names.length - 2 })}</span>}
    </span>
  );
}
