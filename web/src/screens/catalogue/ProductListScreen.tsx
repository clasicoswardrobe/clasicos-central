import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Archive, ArchiveRestore, Check, Copy, FileDown, Pencil, Plus, Upload, Warehouse } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api } from "../../api/client";
import type { Category, Page as P, ProductRow, ProductSummary } from "../../api/types";
import { useAuth } from "../../app/auth";
import { useDebounced } from "../../app/hooks";
import { Page } from "../../app/Page";
import { invalidate, useItem, useList } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import {
  AlertCard, Button, ButtonLink, ConfirmDialog, DataView, EmptyState, MenuButton, NumberField, SegmentedControl, SelectField, Skeleton,
  SkeletonList, StatusChip, TextField, useToast, type Column, type MenuItem,
} from "../../design/components";
import { t, tn } from "../../i18n";
import { formatPaise } from "../../lib/money";
import { formatOptionValue } from "../../lib/options";
import { formatQty } from "../../lib/qty";
import { StatCard, StatRow, apiHref } from "../common/StatCard";
import { Thumb } from "../common/Thumb";
import st from "../common/list.module.css";
import pc from "./catalogue.module.css";

type Tab = "all" | "active" | "missing_hsn" | "archived";
const NUM = new Intl.NumberFormat("en-IN");
const MAX_PILLS = 4;

/** "Ethereal Ivory Long Frock - CLS0191" shows as the name, with CLS0191 as its code underneath. */
export function displayName(p: Pick<ProductRow, "name" | "style_code">): string {
  const code = p.style_code;
  if (!code) return p.name;
  const m = new RegExp(`\\s*[-–]\\s*${code.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`, "i").exec(p.name);
  return m ? p.name.slice(0, m.index) : p.name;
}

function PriceRange({ p }: { p: ProductRow }) {
  if (p.price_min_paise === null) return <span className={st.sub}>—</span>;
  return <span className={`num ${pc.nowrap}`}>{p.price_min_paise === p.price_max_paise
    ? formatPaise(p.price_min_paise) : `${formatPaise(p.price_min_paise)} – ${formatPaise(p.price_max_paise)}`}</span>;
}

/** HSN and GST together; a warning when the HSN is missing, so it stands out in any list. */
function Tax({ p }: { p: ProductRow }) {
  if (!p.hsn_code) return <StatusChip tone="warning" icon={<AlertTriangle size={14} aria-hidden="true" />}>{t("product.no_hsn")}</StatusChip>;
  return p.gst_rate
    ? <span className={`num ${pc.nowrap}`}>{t("product.hsn_gst", { hsn: p.hsn_code, rate: String(Number(p.gst_rate)) })}</span>
    : <span className={`num ${pc.nowrap}`} title={t("product.gst_by_price_title")}>{t("product.gst_by_price", { hsn: p.hsn_code })}</span>;
}

/** "4 variants" with the first option's values as pills (sizes in wearing order) and how many colours. */
function Variants({ p }: { p: ProductRow }) {
  if (p.variant_count === 0) return <span className={st.sub}>{t("product.no_variants")}</span>;
  const [first, ...rest] = p.options;
  const colours = rest.find((o) => o.axis === "colour" && o.values.length > 1);
  const shown = first?.values.slice(0, MAX_PILLS) ?? [];
  return (
    <span className={st.stack}>
      <span className={pc.count}>
        {tn("product.variants_n", p.variant_count)}
        {colours && <span className={st.sub}> · {t("product.colours_n", { count: colours.values.length })}</span>}
      </span>
      {shown.length > 0 && (
        <span className={pc.pills}>
          {shown.map((v) => <span key={v} className={pc.pill}>{formatOptionValue(v)}</span>)}
          {first && first.values.length > MAX_PILLS && <span className={pc.pill}>{t("product.more_values", { count: first.values.length - MAX_PILLS })}</span>}
        </span>
      )}
    </span>
  );
}

/** Products (Phase 2, 5.6): photo, price range, sizes, tax and stock per product; tabs, bulk tax and status changes for the owner. */
export default function ProductListScreen() {
  const { isOwner } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const raw = params.get("tab") ?? "active";
  const tab: Tab = (["all", "active", "missing_hsn", "archived"] as const).includes(raw as Tab) ? (raw as Tab) : "active";
  const setTab = (v: Tab) => { setSelected(new Set()); setParams(v === "active" ? {} : { tab: v }, { replace: true }); };
  const [q, setQ] = useState("");
  const [category, setCategory] = useState(() => params.get("category") ?? "");
  const [hsn, setHsn] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [bulk, setBulk] = useState<null | "tax" | "archive" | "restore">(null);
  const [archiving, setArchiving] = useState<ProductRow | null>(null);
  const cats = useItem<P<Category>>("/categories", { limit: 200 });
  const summary = useItem<ProductSummary>("/products/summary", { category: category || undefined });
  const sm = summary.data;
  const filters = {
    q: q.trim() || undefined, category: category || undefined, hsn: hsn || undefined,
    status: tab === "all" ? undefined : tab === "archived" ? "archived" : "active",
    without_hsn: tab === "missing_hsn" ? "true" : undefined,
  };
  const list = useList<ProductRow>("/products", useDebounced(filters, 250));
  const chosen = list.items.filter((p) => selected.has(p.id));

  const setStatus = async (ids: string[], status: "active" | "archived") => {
    const r = await api.post<{ updated: number }>("/products/bulk", { ids, status });
    invalidate(qc, "/products", "/variants", "/stock");
    toast({ message: tn("product.updated_toast", r.updated) });
  };

  const menu = (p: ProductRow): MenuItem[] => [
    { label: t("product.view_stock"), icon: <Warehouse size={16} aria-hidden="true" />, to: `/stock?q=${encodeURIComponent(p.style_code ?? p.name)}` },
    ...(isOwner ? [p.status === "active"
      ? { label: t("product.archive"), icon: <Archive size={16} aria-hidden="true" />, tone: "danger" as const, onSelect: () => setArchiving(p) }
      : { label: t("product.restore"), icon: <ArchiveRestore size={16} aria-hidden="true" />,
          onSelect: () => void setStatus([p.id], "active").catch((e: unknown) => toast({ message: saveErrorMessage(e), tone: "danger" })) }] : []),
  ];

  const columns: Column<ProductRow>[] = [
    { key: "product", header: t("product.product"), cell: (p) => (
      <span className={`${st.product} ${pc.product}`}>
        <Thumb name={p.name} attachmentId={p.image_attachment_id} />
        <span className={st.stack}>
          <span className={st.name}>{displayName(p)}</span>
          <span className={st.meta}>
            {p.style_code && <span className={st.sku}>{p.style_code}</span>}
            <span className={st.tag}>{p.category_name}</span>
            {p.status === "archived" && <StatusChip icon={<Archive size={14} aria-hidden="true" />}>{t("enums.status.archived")}</StatusChip>}
          </span>
        </span>
      </span>
    ) },
    { key: "variants", header: t("product.variants"), cell: (p) => <Variants p={p} /> },
    { key: "price", header: t("product.price"), align: "right", cell: (p) => <PriceRange p={p} /> },
    { key: "tax", header: t("product.hsn_tax"), cell: (p) => <Tax p={p} /> },
    { key: "stock", header: t("product.stock"), align: "right", cell: (p) => (
      <span className={`num ${pc.nowrap} ${Number(p.stock_qty) <= 0 ? st.outQty : ""}`}>{tn("product.units", Number(p.stock_qty), { count: formatQty(p.stock_qty) })}</span>
    ) },
    { key: "actions", header: <span className="visually-hidden">{t("common.actions")}</span>, align: "right", cell: (p) => (
      <span className={st.rowActions} onClick={(e) => e.stopPropagation()}>
        {isOwner && (
          <>
            <Link className={st.iconAction} to={`/catalogue/products/${p.id}?edit=1`} aria-label={t("product.edit_named", { name: p.name })} title={t("common.edit")}>
              <Pencil size={18} aria-hidden="true" />
            </Link>
            <Link className={st.iconAction} to={`/catalogue/products/new?copy=${p.id}`} aria-label={t("product.duplicate_named", { name: p.name })} title={t("product.duplicate")}>
              <Copy size={18} aria-hidden="true" />
            </Link>
          </>
        )}
        <MenuButton label={t("product.more_named", { name: p.name })} items={menu(p)} />
      </span>
    ) },
  ];

  const tabs: { value: Tab; label: string }[] = [
    { value: "all", label: sm ? t("product.tab_all", { count: NUM.format(sm.total) }) : t("stock.filter_all") },
    { value: "active", label: sm ? t("product.tab_active", { count: NUM.format(sm.active) }) : t("enums.status.active") },
    { value: "missing_hsn", label: sm ? t("product.tab_missing_hsn", { count: NUM.format(sm.missing_hsn) }) : t("product.no_hsn") },
    { value: "archived", label: sm ? t("product.tab_archived", { count: NUM.format(sm.archived) }) : t("enums.status.archived") },
  ];

  return (
    <Page title={t("product.list_title")}
      subtitle={sm ? t("product.subtitle", { products: NUM.format(sm.active), variants: NUM.format(sm.active_variants) }) : undefined}
      actions={isOwner && (
        <>
          <a className={`${st.linkButton} ${st.collapse}`} href={apiHref("/exports/products", filters)} download title={t("product.export_csv")}>
            <FileDown size={18} aria-hidden="true" />
            <span className={st.linkText}>{t("product.export_csv")}</span>
          </a>
          <Link className={`${st.linkButton} ${st.collapse}`} to="/catalogue/import" title={t("product.import")}>
            <Upload size={18} aria-hidden="true" />
            <span className={st.linkText}>{t("product.import")}</span>
          </Link>
          <ButtonLink to="/catalogue/products/new" icon={<Plus size={18} aria-hidden="true" />}>{t("product.new")}</ButtonLink>
        </>
      )}>
      {summary.isPending ? <Skeleton height={96} /> : sm && (
        <StatRow>
          <StatCard label={t("product.stat_total")} value={NUM.format(sm.total)} sub={t("product.stat_total_sub", { count: NUM.format(sm.active_variants) })} />
          <StatCard label={t("product.stat_active")} value={NUM.format(sm.active)} sub={t("product.stat_active_sub", { count: NUM.format(sm.archived) })} />
          <StatCard label={t("product.stat_missing")} value={NUM.format(sm.missing_hsn)} tone={sm.missing_hsn ? "warning" : undefined}
            sub={sm.missing_hsn ? tn("product.stat_missing_some", sm.missing_hsn)
              : <StatusChip tone="success" icon={<Check size={14} aria-hidden="true" />}>{t("product.stat_missing_none")}</StatusChip>}
            foot={sm.missing_hsn > 0 && tab !== "missing_hsn" && <Button variant="text" size="sm" onClick={() => setTab("missing_hsn")}>{t("product.stat_missing_fix")}</Button>} />
          <StatCard label={t("product.stat_avg_price")} value={sm.avg_price_paise === null ? "—" : formatPaise(sm.avg_price_paise)} sub={t("product.stat_avg_price_sub")} />
        </StatRow>
      )}
      <div className={st.toolbar}>
        <TextField className={st.search} label={t("product.search")} hideLabel type="search" value={q} onChange={(e) => setQ(e.target.value)}
          placeholder={t("product.search_placeholder")} />
        <SelectField className={st.select} label={t("product.category")} hideLabel value={category} onChange={(e) => { setSelected(new Set()); setCategory(e.target.value); }}
          options={[{ value: "", label: t("product.all_categories") }, ...(cats.data?.items ?? []).map((c) => ({ value: c.id, label: c.name }))]} />
        <SelectField className={st.select} label={t("product.hsn")} hideLabel value={hsn} onChange={(e) => setHsn(e.target.value)}
          options={[{ value: "", label: t("product.all_hsn") }, ...(sm?.hsn_codes ?? []).map((h) => ({ value: h.hsn_code, label: t("product.hsn_option", { hsn: h.hsn_code, count: NUM.format(h.count) }) }))]} />
      </div>
      <SegmentedControl<Tab> label={t("product.tabs")} value={tab} onChange={setTab} options={tabs} />
      {isOwner && chosen.length > 0 && (
        <div className={st.bulkBar} role="region" aria-label={tn("product.selected_n", chosen.length)}>
          <strong>{tn("product.selected_n", chosen.length)}</strong>
          <span className={st.bulkActions}>
            <a className={st.linkButton} href={apiHref("/exports/products", { ids: chosen.map((p) => p.id) })} download>
              <FileDown size={18} aria-hidden="true" />
              {t("product.export_selected")}
            </a>
            <Button size="sm" variant="secondary" onClick={() => setBulk("tax")}>{t("product.set_tax")}</Button>
            {chosen.some((p) => p.status === "active") && <Button size="sm" variant="secondary" onClick={() => setBulk("archive")}>{t("product.archive_selected")}</Button>}
            {chosen.some((p) => p.status === "archived") && <Button size="sm" variant="secondary" onClick={() => setBulk("restore")}>{t("product.restore_selected")}</Button>}
            <Button size="sm" variant="text" onClick={() => setSelected(new Set())}>{t("product.clear_selection")}</Button>
          </span>
        </div>
      )}
      {list.isPending ? (
        <SkeletonList label={t("common.loading")} />
      ) : list.isError ? (
        <ErrorPanel error={list.error} retry={() => void list.refetch()} />
      ) : list.items.length === 0 ? (
        <EmptyState title={t("product.none_title")} action={isOwner && tab !== "archived" && <ButtonLink to="/catalogue/products/new">{t("product.new")}</ButtonLink>} />
      ) : (
        <DataView label={t("product.list_title")} rows={list.items} rowKey={(p) => p.id} columns={columns} href={(p) => `/catalogue/products/${p.id}`}
          selection={isOwner ? { selected, onChange: setSelected, rowLabel: (p) => t("product.select_row", { name: p.name }) } : undefined}
          card={(p) => ({
            leading: <Thumb name={p.name} attachmentId={p.image_attachment_id} />,
            title: displayName(p),
            meta: <>{p.style_code ?? p.category_name} · {tn("product.variants_n", p.variant_count)} · <PriceRange p={p} /></>,
            side: p.hsn_code ? <span className={`num ${Number(p.stock_qty) <= 0 ? st.outQty : ""}`}>{formatQty(p.stock_qty)}</span> : <Tax p={p} />,
          })}
          hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()}
          total={list.total} totalCapped={list.totalCapped} />
      )}
      {bulk === "tax" && <BulkTaxDialog ids={chosen.map((p) => p.id)} onClose={(done) => { setBulk(null); if (done) setSelected(new Set()); }} />}
      {(bulk === "archive" || bulk === "restore") && (
        <BulkStatusDialog mode={bulk} ids={chosen.filter((p) => p.status === (bulk === "archive" ? "active" : "archived")).map((p) => p.id)}
          onDone={(ids, status) => setStatus(ids, status).then(() => setSelected(new Set()))} onClose={() => setBulk(null)} />
      )}
      {archiving && (
        <BulkStatusDialog mode="archive" ids={[archiving.id]} title={t("product.archive_title", { name: archiving.name })}
          onDone={(ids, status) => setStatus(ids, status)} onClose={() => setArchiving(null)} />
      )}
    </Page>
  );
}

function BulkStatusDialog({ mode, ids, title, onDone, onClose }: {
  mode: "archive" | "restore"; ids: string[]; title?: string;
  onDone: (ids: string[], status: "active" | "archived") => Promise<void>; onClose: () => void;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  return (
    <ConfirmDialog open onOpenChange={(o) => !o && onClose()} busy={busy} tone={mode === "archive" ? "danger" : "primary"}
      title={title ?? tn(mode === "archive" ? "product.bulk_archive_title" : "product.bulk_restore_title", ids.length)}
      description={t(mode === "archive" ? "product.bulk_archive_body" : "product.bulk_restore_body")}
      confirmLabel={t(mode === "archive" ? "product.archive" : "product.restore")}
      onConfirm={async () => {
        setBusy(true);
        try {
          await onDone(ids, mode === "archive" ? "archived" : "active");
          onClose();
        } catch (e) {
          toast({ message: saveErrorMessage(e), tone: "danger" });
        } finally {
          setBusy(false);
        }
      }} />
  );
}

/** Batch-fix tax details: blank fields are left as they are on each product. */
function BulkTaxDialog({ ids, onClose }: { ids: string[]; onClose: (done: boolean) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [hsn, setHsn] = useState("");
  const [gst, setGst] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const hsnBad = hsn !== "" && !/^(\d{4}|\d{6}|\d{8})$/.test(hsn);
  return (
    <ConfirmDialog open onOpenChange={(o) => !o && onClose(false)} busy={busy} title={tn("product.bulk_tax_title", ids.length)}
      description={t("product.bulk_tax_body")} confirmLabel={t("product.bulk_tax_save")} confirmDisabled={(hsn === "" && gst === "") || hsnBad}
      onConfirm={async () => {
        setBusy(true);
        setError(null);
        try {
          const r = await api.post<{ updated: number }>("/products/bulk", { ids, ...(hsn ? { hsn_code: hsn } : {}), ...(gst ? { gst_rate: gst } : {}) });
          invalidate(qc, "/products", "/variants");
          toast({ message: tn("product.updated_toast", r.updated) });
          onClose(true);
        } catch (e) {
          setError(e);
        } finally {
          setBusy(false);
        }
      }}>
      <TextField label={t("product.hsn")} inputMode="numeric" value={hsn} onChange={(e) => setHsn(e.target.value.replace(/\D/g, "").slice(0, 8))}
        error={hsnBad ? t("product.hsn_invalid") : undefined} />
      <NumberField label={t("product.gst_rate")} unit="%" decimals={2} value={gst} onChange={setGst} />
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
    </ConfirmDialog>
  );
}
