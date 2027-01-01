import { useCallback, useState } from "react";
import { useSearchParams } from "react-router";
import { api } from "../../api/client";
import type { LedgerRow, SearchResult } from "../../api/types";
import { useToday } from "../../app/hooks";
import { Page } from "../../app/Page";
import { useList } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import {
  Button, ComboBox, DataView, DateRangePicker, EmptyState, SelectField, SkeletonList, StatusChip, type ComboOption, type Column,
} from "../../design/components";
import { t, tEnum } from "../../i18n";
import { formatDate, presetRange } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import { costText, productText, refNumber, sourceText } from "./labels";
import s from "../screens.module.css";

const CHANNELS = ["store", "shopify"];
const SOURCES = ["invoice", "import", "return", "history"];
const FLAGS = ["no_invoice", "shopify_tax_given", "refund_not_entered"];

export function Flags({ flags }: { flags: string[] }) {
  if (!flags.length) return null;
  return <div className={s.row}>{flags.map((f) => <StatusChip key={f} tone={f === "refund_not_entered" ? "warning" : "neutral"}>{tEnum("review_flag", f)}</StatusChip>)}</div>;
}

/**
 * Every sale and return row from every channel, newest first (design note S-6). Amounts are before tax. Each
 * shows its cost (product costs note, P-8); profit comes with the profit screens. Owner only.
 */
export default function SalesLedgerScreen() {
  const today = useToday();
  const [params, setParams] = useSearchParams();
  const importId = params.get("import_job_id");
  const [range, setRange] = useState(() => presetRange("this_fy", today));
  const [channel, setChannel] = useState("");
  const [source, setSource] = useState("");
  const [flag, setFlag] = useState("");
  const [cost, setCost] = useState("");
  const [variant, setVariant] = useState<{ id: string; label: string } | null>(null);
  const list = useList<LedgerRow>("/sales-ledger", {
    channel: channel || undefined, source: source || undefined, review_flag: flag || undefined, variant_id: variant?.id,
    without_cost: cost === "without" || undefined,
    import_job_id: importId ?? undefined, from: importId ? undefined : range.from, to: importId ? undefined : range.to,
  });
  const search = useCallback(async (q: string): Promise<ComboOption<{ id: string; label: string }>[]> => {
    const r = await api.get<SearchResult>("/search", { q, types: "variants", limit: 8 });
    return (r.variants ?? []).map((v) => ({ key: v.id, label: `${v.product_name} · ${v.sku}`, value: { id: v.id, label: `${v.product_name} · ${v.sku}` } }));
  }, []);
  const columns: Column<LedgerRow>[] = [
    { key: "date", header: t("ledger.date"), cell: (r) => <span className={s.nowrap}>{formatDate(r.sale_date)}</span> },
    { key: "channel", header: t("ledger.channel"), cell: (r) => tEnum("channel", r.channel), from: "lg" },
    { key: "source", header: t("ledger.source"), cell: (r) => sourceText(r) },
    { key: "ref", header: t("ledger.ref"), cell: (r) => <span className={s.mono}>{refNumber(r)}</span> },
    { key: "product", header: t("ledger.product"), cell: (r) => <>{productText(r)}<Flags flags={r.review_flags} /></> },
    { key: "qty", header: t("ledger.qty"), align: "right", cell: (r) => <span className="num">{formatQty(r.qty)}</span> },
    { key: "amount", header: t("ledger.amount"), align: "right", cell: (r) => <span className="num">{formatPaise(r.sale_taxable_paise)}</span> },
    { key: "cost", header: t("ledger.cost"), align: "right", cell: (r) => <span className={r.cogs_basis === "unknown" ? s.muted : "num"}>{costText(r)}</span> },
  ];
  return (
    <Page title={t("ledger.title")} subtitle={t("ledger.subtitle")}>
      {importId ? (
        <div className={s.spread}>
          <StatusChip tone="info">{t("ledger.one_import")}</StatusChip>
          <Button variant="text" size="sm" onClick={() => setParams({})}>{t("ledger.all_imports")}</Button>
        </div>
      ) : (
        <DateRangePicker label={t("dates.range")} value={range} onChange={setRange} today={today} />
      )}
      <div className={s.filters}>
        <SelectField label={t("ledger.channel")} value={channel} onChange={(e) => setChannel(e.target.value)} placeholder={t("common.all")}
          options={CHANNELS.map((c) => ({ value: c, label: tEnum("channel", c) }))} />
        <SelectField label={t("ledger.source")} value={source} onChange={(e) => setSource(e.target.value)} placeholder={t("common.all")}
          options={SOURCES.map((c) => ({ value: c, label: tEnum("ledger_source", c) }))} />
        <SelectField label={t("ledger.flag")} value={flag} onChange={(e) => setFlag(e.target.value)} placeholder={t("common.all")}
          options={FLAGS.map((c) => ({ value: c, label: tEnum("review_flag", c) }))} />
        <SelectField label={t("ledger.cost")} value={cost} onChange={(e) => setCost(e.target.value)}
          options={[{ value: "", label: t("ledger.cost_all") }, { value: "without", label: t("costs.without_cost") }]} />
        {variant ? (
          <div className={s.stack} style={{ gap: 4 }}>
            <span className={s.muted}>{t("ledger.product")}</span>
            <div className={s.row}><span>{variant.label}</span><Button variant="text" size="sm" onClick={() => setVariant(null)}>{t("ledger.clear")}</Button></div>
          </div>
        ) : (
          <ComboBox label={t("ledger.product")} placeholder={t("invoice.search_placeholder")} search={search} onSelect={setVariant} />
        )}
      </div>
      {list.isPending ? <SkeletonList label={t("common.loading")} /> : list.isError ? <ErrorPanel error={list.error} retry={() => void list.refetch()} /> : list.items.length === 0 ? (
        <EmptyState title={t("ledger.none")}>{t("ledger.none_body")}</EmptyState>
      ) : (
        <DataView label={t("ledger.title")} rows={list.items} rowKey={(r) => r.id} columns={columns} href={(r) => `/sales-ledger/${r.id}`}
          card={(r) => ({ title: productText(r), meta: [formatDate(r.sale_date), sourceText(r), refNumber(r), t("ledger.qty_n", { qty: formatQty(r.qty) }),
            r.cogs_basis === "unknown" ? costText(r) : t("ledger.cost_n", { cost: costText(r) })].join(" · "),
            side: <strong className="num">{formatPaise(r.sale_taxable_paise)}</strong> })}
          hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()} total={list.total} totalCapped={list.totalCapped} />
      )}
    </Page>
  );
}
