import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { api } from "../../api/client";
import type { HeldProduct, HeldRow, SearchResult } from "../../api/types";
import { Page } from "../../app/Page";
import { invalidate, useList } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import {
  AlertCard, Button, ButtonLink, ComboBox, ConfirmDialog, DataView, Dialog, EmptyState, SegmentedControl, SkeletonList, StatusChip,
  type ComboOption, type Column,
} from "../../design/components";
import { t, tEnum, tn } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import s from "../screens.module.css";

const product = (p: HeldProduct) => [p.product_name, p.sku].filter(Boolean).join(" · ");

/**
 * Shopify items waiting for a product match (design note S-3). One match saves the item name and adds every waiting
 * item with that name to sales. Items held for a shipping charge cannot be matched: the order is fixed in Shopify
 * and the next export checks it again (W-6). Owner only.
 */
export default function HeldItemsScreen() {
  const [tab, setTab] = useState<"held" | "released">("held");
  const list = useList<HeldRow>("/held-rows", { status: tab });
  const [matching, setMatching] = useState<{ row: HeldRow; product: HeldProduct } | null>(null);
  const [finding, setFinding] = useState<HeldRow | null>(null);

  const price = (h: HeldRow) => (h.data.price_paise !== undefined ? t("held.qty_price", { qty: formatQty(h.data.qty ?? "1"), price: formatPaise(h.data.price_paise) }) : "—");
  const actions = (h: HeldRow) => {
    if (h.status !== "held") return h.matched ? <span>{product(h.matched)}</span> : null;
    if (h.reason === "shipping_charged") return <ButtonLink to="/shopify-imports" variant="secondary" size="sm">{t("held.check_again")}</ButtonLink>;
    return (
      <div className={s.row}>
        {h.suggested && <Button size="sm" onClick={() => setMatching({ row: h, product: h.suggested! })}>{t("held.match_to", { sku: h.suggested.sku })}</Button>}
        <Button size="sm" variant={h.suggested ? "text" : "secondary"} onClick={() => setFinding(h)}>{t("held.find")}</Button>
      </div>
    );
  };
  const why = (h: HeldRow) => (
    <div className={s.stack} style={{ gap: 4, alignItems: "flex-start" }}>
      <StatusChip tone={h.reason === "shipping_charged" ? "danger" : "warning"}>{tEnum("held_reason", h.reason)}</StatusChip>
      {h.status === "held" && h.reason === "shipping_charged" && <span className={s.muted}>{t("held.shipping_help")}</span>}
      {h.status === "held" && h.reason === "unknown_sku" && h.sku && <span className={s.muted}>{t("held.sku_was", { sku: h.sku })}</span>}
    </div>
  );
  const columns: Column<HeldRow>[] = [
    { key: "name", header: t("held.item_name"), cell: (h) => h.line_name ?? "—" },
    { key: "order", header: t("held.order"), cell: (h) => <span className={s.mono}>{h.data.order_name ?? "—"}</span> },
    { key: "date", header: t("held.shipped"), cell: (h) => formatDate(h.business_date), from: "lg" },
    { key: "price", header: t("held.price"), cell: price, from: "lg" },
    { key: "why", header: tab === "held" ? t("held.why") : t("held.was_held"), cell: why },
    { key: "act", header: tab === "held" ? <span className="visually-hidden">{t("held.match")}</span> : t("held.matched_to"), cell: actions },
  ];
  return (
    <Page title={t("held.title")} subtitle={t("held.subtitle")}>
      <SegmentedControl label={t("held.show")} value={tab} onChange={setTab}
        options={[{ value: "held", label: t("held.tab_waiting") }, { value: "released", label: t("held.tab_done") }]} />
      {list.isPending ? <SkeletonList label={t("common.loading")} /> : list.isError ? <ErrorPanel error={list.error} retry={() => void list.refetch()} /> : list.items.length === 0 ? (
        <EmptyState title={tab === "held" ? t("held.none") : t("held.none_done")}>{tab === "held" ? t("held.none_body") : undefined}</EmptyState>
      ) : (
        <DataView label={t("held.title")} rows={list.items} rowKey={(h) => h.id} columns={columns}
          card={(h) => ({ title: h.line_name ?? "—", meta: <div className={s.stack} style={{ gap: 6 }}>
            <span>{[h.data.order_name, formatDate(h.business_date), price(h)].filter(Boolean).join(" · ")}</span>{why(h)}{actions(h)}</div> })}
          hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()} total={list.total} totalCapped={list.totalCapped} />
      )}
      {finding && <FindProductDialog row={finding} onClose={() => setFinding(null)} onPick={(p) => { setFinding(null); setMatching({ row: finding, product: p }); }} />}
      {matching && <MatchDialog row={matching.row} product={matching.product} onClose={() => setMatching(null)} />}
    </Page>
  );
}

function FindProductDialog({ row, onClose, onPick }: { row: HeldRow; onClose: () => void; onPick: (p: HeldProduct) => void }) {
  const search = useCallback(async (q: string): Promise<ComboOption<HeldProduct>[]> => {
    const r = await api.get<SearchResult>("/search", { q, types: "variants", limit: 8 });
    return (r.variants ?? []).map((v) => ({ key: v.id, label: `${v.product_name} · ${v.sku}`, meta: formatPaise(v.selling_price_paise),
      value: { variant_id: v.id, sku: v.sku, product_name: v.product_name } }));
  }, []);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("held.find_title")} description={t("held.find_body", { name: row.line_name ?? "" })}
      actions={<Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button>}>
      <ComboBox<HeldProduct> label={t("held.find_label")} placeholder={t("invoice.search_placeholder")} search={search} onSelect={onPick} />
    </Dialog>
  );
}

function MatchDialog({ row, product: p, onClose }: { row: HeldRow; product: HeldProduct; onClose: () => void }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState<number | null>(null);
  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<{ rows_written: number }>(`/held-rows/${row.id}/map`, { variant_id: p.variant_id });
      invalidate(qc, "/held-rows", "/sales-ledger", "/imports", "/home");
      setDone(r.rows_written);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  if (done !== null) {
    return (
      <Dialog open onOpenChange={(o) => !o && onClose()} title={t("held.matched_title")} actions={<Button onClick={onClose}>{t("common.close")}</Button>}>
        <AlertCard tone="success" role="status"><p>{tn("held.matched_body", done, { product: product(p) })}</p></AlertCard>
      </Dialog>
    );
  }
  return (
    <ConfirmDialog open onOpenChange={(o) => !o && onClose()} title={t("held.match_title")} busy={busy} confirmLabel={t("held.match")}
      onConfirm={() => void go()} description={t("held.match_body", { name: row.line_name ?? "", product: product(p) })}>
      <div className={s.stack}>
        <AlertCard tone="info"><p>{tn("held.will_add", Math.max(row.same_name_waiting, 1))}</p><p className={s.muted}>{t("held.match_once")}</p></AlertCard>
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      </div>
    </ConfirmDialog>
  );
}
