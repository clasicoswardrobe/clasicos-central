import { AlertTriangle, Check, FileDown, History, PackagePlus, X } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import type { Category, Page as P, StockRow, StockSummary } from "../../api/types";
import { useAuth } from "../../app/auth";
import { useDebounced, useDeviceLocation, useLocations } from "../../app/hooks";
import { Page } from "../../app/Page";
import { STALE, useItem, useList } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import {
  Button, ButtonLink, DataView, EmptyState, SegmentedControl, SelectField, Skeleton, SkeletonList, StatusChip, TextField, type Column,
} from "../../design/components";
import { t, tEnum, tn } from "../../i18n";
import { formatPaise } from "../../lib/money";
import { compareQty, formatQty } from "../../lib/qty";
import { StatCard, StatRow, apiHref } from "../common/StatCard";
import { Thumb } from "../common/Thumb";
import { AdjustDialog } from "./AdjustDialog";
import st from "../common/list.module.css";

type Level = "all" | "in" | "low" | "out";
const LEGACY: Record<string, Level> = { below_minimum: "low", out_of_stock: "out" };
const NUM = new Intl.NumberFormat("en-IN");

function levelOf(r: StockRow): Exclude<Level, "all"> {
  if (Number(r.qty_on_hand) <= 0) return "out";
  if (r.minimum_level !== null && compareQty(r.qty_on_hand, r.minimum_level) < 0) return "low";
  return "in";
}

/** In stock / Low (4 of 5) / Out of stock: an icon and words, never colour alone. */
function LevelChip({ r }: { r: StockRow }) {
  const lv = levelOf(r);
  if (lv === "out") return <StatusChip tone="danger" icon={<X size={14} aria-hidden="true" />}>{t("stock.out_of_stock")}</StatusChip>;
  if (lv === "low")
    return <StatusChip tone="warning" icon={<AlertTriangle size={14} aria-hidden="true" />}>
      {t("stock.low_of", { qty: formatQty(r.qty_on_hand), min: formatQty(r.minimum_level) })}
    </StatusChip>;
  return <StatusChip tone="success" icon={<Check size={14} aria-hidden="true" />}>{t("stock.in_stock")}</StatusChip>;
}

/** "2026-12" -> "December 2026". */
function formatPeriod(period: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(period);
  return m ? new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, 1))) : period;
}


/** Stock (Phase 2, 5.10): quantities for everyone; value, export, adjustments and reorders for the owner. Never cached. */
export default function StockScreen() {
  const { isOwner } = useAuth();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [deviceLoc] = useDeviceLocation();
  const locs = useLocations();
  const cats = useItem<P<Category>>("/categories", { limit: 200 });
  const [loc, setLoc] = useState<string | null>(null);
  const [category, setCategory] = useState("");
  const raw = params.get("filter") ?? "all";
  const level: Level = LEGACY[raw] ?? (["all", "in", "low", "out"].includes(raw) ? (raw as Level) : "all");
  const setLevel = (v: Level) => { setSelected(new Set()); setParams(v === "all" ? {} : { filter: v }, { replace: true }); };
  const [q, setQ] = useState(() => params.get("q") ?? "");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [adjusting, setAdjusting] = useState<StockRow | null>(null);
  const location = loc ?? deviceLoc ?? "";
  const scope = { location_id: location || undefined, category_id: category || undefined };
  const filters = { ...scope, q: q.trim() || undefined, level: level === "all" ? undefined : level };
  const query = useDebounced(filters, 250);
  const ready = !!location || loc === "";
  const list = useList<StockRow>("/stock", query, { staleTime: STALE.stock, enabled: ready });
  const summary = useItem<StockSummary>("/stock/summary", scope, { staleTime: STALE.stock, enabled: ready });
  const sm = summary.data;
  const where = (locs.data?.items ?? []).find((l) => l.id === location);
  const rowKey = (r: StockRow) => `${r.variant_id}:${r.location_id}`;
  const chosen = list.items.filter((r) => selected.has(rowKey(r)));
  const reorderHref = (rows: StockRow[]) =>
    `/purchases/new?reorder=${[...new Set(rows.map((r) => r.variant_id))].join(",")}${location ? `&location=${location}` : ""}`;

  const columns: Column<StockRow>[] = [
    { key: "product", header: t("stock.product"), cell: (r) => (
      <span className={st.product}>
        <Thumb name={r.product_name} attachmentId={r.image_attachment_id} />
        <span className={st.stack}>
          <span className={st.name}>{r.product_name}</span>
          <span className={st.meta}>
            <span className={st.sku}>{r.sku}</span>
            {r.category_name && <span className={st.tag}>{r.category_name}</span>}
          </span>
        </span>
      </span>
    ) },
    ...(location ? [] : ([{ key: "loc", header: t("stock.location"), cell: (r: StockRow) => r.location_code }] as Column<StockRow>[])),
    { key: "min", header: t("stock.minimum"), align: "right", cell: (r) => r.minimum_level === null
      ? <span className={st.sub}>{t("stock.not_set")}</span> : <span className="num">{formatQty(r.minimum_level)}</span> },
    { key: "qty", header: t("stock.on_hand"), align: "right", cell: (r) => {
      const lv = levelOf(r);
      return <strong className={`num ${lv === "low" ? st.lowQty : lv === "out" ? st.outQty : ""}`}>{formatQty(r.qty_on_hand)}</strong>;
    } },
    { key: "status", header: t("stock.status"), cell: (r) => <LevelChip r={r} /> },
    ...(isOwner ? ([{ key: "value", header: t("stock.value"), align: "right",
      cell: (r: StockRow) => <span className={`num ${st.sub}`}>{formatPaise(r.stock_value_paise)}</span> }] as Column<StockRow>[]) : []),
    { key: "actions", header: <span className="visually-hidden">{t("common.actions")}</span>, align: "right", cell: (r) => (
      <span className={st.rowActions} onClick={(e) => e.stopPropagation()}>
        {isOwner && levelOf(r) !== "in" && (
          <ButtonLink to={reorderHref([r])} variant="secondary" size="sm" aria-label={t("stock.reorder_named", { sku: r.sku })}>{t("stock.reorder")}</ButtonLink>
        )}
        {isOwner && (
          <Button variant="secondary" size="sm" onClick={() => setAdjusting(r)} aria-label={t("stock.adjust_named", { sku: r.sku })}>{t("stock.adjust")}</Button>
        )}
        <Link className={st.iconAction} to={`/stock/movements?variant_id=${r.variant_id}`} aria-label={t("stock.history_named", { sku: r.sku })} title={t("stock.movements")}>
          <History size={18} aria-hidden="true" />
        </Link>
      </span>
    ) },
  ];

  const tabs: { value: Level; label: string }[] = [
    { value: "all", label: sm ? t("stock.tab_all", { count: NUM.format(sm.skus) }) : t("stock.filter_all") },
    { value: "in", label: sm ? t("stock.tab_in", { count: NUM.format(sm.in) }) : t("stock.in_stock") },
    { value: "low", label: sm ? t("stock.tab_low", { count: NUM.format(sm.low) }) : t("stock.filter_low") },
    { value: "out", label: sm ? t("stock.tab_out", { count: NUM.format(sm.out) }) : t("stock.filter_out") },
  ];

  return (
    <Page title={t("stock.title")}
      subtitle={sm ? t("stock.subtitle", { where: where ? `${where.name} (${where.code})` : t("stock.everywhere"), units: formatQty(sm.units) }) : undefined}
      actions={isOwner && (
        <>
          <a className={`${st.linkButton} ${st.collapse}`} href={apiHref("/exports/stock", filters)} download title={t("stock.export_csv")}>
            <FileDown size={18} aria-hidden="true" />
            <span className={st.linkText}>{t("stock.export_csv")}</span>
          </a>
          <ButtonLink to={`/purchases/new${location ? `?location=${location}` : ""}`} icon={<PackagePlus size={18} aria-hidden="true" />}>{t("stock.receive")}</ButtonLink>
        </>
      )}>
      {summary.isPending && ready ? <Skeleton height={96} /> : sm && (
        <StatRow>
          {isOwner
            ? <StatCard label={t("stock.stat_value")} value={formatPaise(sm.stock_value_paise ?? 0)}
                sub={t("stock.stat_value_sub", { units: formatQty(sm.units), skus: NUM.format(sm.skus) })} />
            : <StatCard label={t("stock.stat_units")} value={formatQty(sm.units)} sub={t("stock.stat_skus_sub", { skus: NUM.format(sm.skus) })} />}
          <StatCard label={t("stock.stat_low")} value={NUM.format(sm.low)} tone={sm.low ? "warning" : undefined}
            sub={sm.low ? tn("stock.stat_low_some", sm.low) : t("stock.stat_low_none")}
            foot={sm.low > 0 && level !== "low" && <Button variant="text" size="sm" onClick={() => setLevel("low")}>{t("stock.see_low")}</Button>} />
          <StatCard label={t("stock.stat_out")} value={NUM.format(sm.out)} tone={sm.out ? "danger" : undefined}
            sub={sm.out ? t("stock.stat_out_some") : <StatusChip tone="success" icon={<Check size={14} aria-hidden="true" />}>{t("stock.stat_out_none")}</StatusChip>}
            foot={sm.out > 0 && level !== "out" && <Button variant="text" size="sm" onClick={() => setLevel("out")}>{t("stock.see_out")}</Button>} />
          <StatCard label={t("stock.stat_activity")} value={NUM.format(sm.movements_today)}
            sub={sm.last_count
              ? t("stock.last_count", { period: formatPeriod(sm.last_count.period), location: sm.last_count.location_code,
                  status: tEnum("count_status", sm.last_count.status) })
              : t("stock.no_counts")}
            foot={<Link className={st.footLink} to={`/stock/movements${location ? `?location_id=${location}` : ""}`}>{t("stock.see_movements")}</Link>} />
        </StatRow>
      )}
      <div className={st.toolbar}>
        <TextField className={st.search} label={t("stock.search")} hideLabel type="search" value={q} onChange={(e) => setQ(e.target.value)}
          placeholder={t("stock.search_placeholder")} />
        <SelectField className={st.select} label={t("stock.location")} hideLabel value={location} onChange={(e) => { setSelected(new Set()); setLoc(e.target.value); }}
          options={[{ value: "", label: t("stock.all_locations") }, ...(locs.data?.items ?? []).map((l) => ({ value: l.id, label: `${l.name} (${l.code})` }))]} />
        <SelectField className={st.select} label={t("stock.category")} hideLabel value={category} onChange={(e) => setCategory(e.target.value)}
          options={[{ value: "", label: t("stock.all_categories") }, ...(cats.data?.items ?? []).map((c) => ({ value: c.id, label: c.name }))]} />
      </div>
      <SegmentedControl<Level> label={t("stock.filter")} value={level} onChange={setLevel} options={tabs} />
      {isOwner && chosen.length > 0 && (
        <div className={st.bulkBar} role="region" aria-label={tn("stock.selected_n", chosen.length)}>
          <strong>{tn("stock.selected_n", chosen.length)}</strong>
          <span className={st.bulkActions}>
            <a className={st.linkButton} href={apiHref("/exports/stock", { location_id: location || undefined, variant_ids: [...new Set(chosen.map((r) => r.variant_id))] })} download>
              <FileDown size={18} aria-hidden="true" />
              {t("stock.export_selected")}
            </a>
            <Button size="sm" onClick={() => navigate(reorderHref(chosen))}>{t("stock.reorder_selected")}</Button>
            <Button size="sm" variant="text" onClick={() => setSelected(new Set())}>{t("stock.clear_selection")}</Button>
          </span>
        </div>
      )}
      {list.isPending ? (
        <SkeletonList label={t("common.loading")} />
      ) : list.isError ? (
        <ErrorPanel error={list.error} retry={() => void list.refetch()} />
      ) : list.items.length === 0 ? (
        <EmptyState title={t("stock.none_title")} />
      ) : (
        <DataView label={t("stock.title")} rows={list.items} rowKey={rowKey} columns={columns}
          href={(r) => `/catalogue/variants/${r.variant_id}`}
          selection={isOwner ? { selected, onChange: setSelected, rowLabel: (r) => t("stock.select_row", { sku: r.sku }) } : undefined}
          card={(r) => ({
            leading: <Thumb name={r.product_name} attachmentId={r.image_attachment_id} />,
            title: r.product_name,
            meta: <>{r.sku}{!location && ` · ${r.location_code}`} <LevelChip r={r} /></>,
            side: <strong className={`num ${levelOf(r) === "low" ? st.lowQty : levelOf(r) === "out" ? st.outQty : ""}`}>{formatQty(r.qty_on_hand)}</strong>,
          })}
          hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()}
          total={list.total} totalCapped={list.totalCapped} />
      )}
      <AdjustDialog key={adjusting ? rowKey(adjusting) : "none"} row={adjusting} onClose={() => setAdjusting(null)} />
    </Page>
  );
}
