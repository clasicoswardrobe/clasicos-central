import { useState } from "react";
import type { LedgerRow } from "../../api/types";
import { Page } from "../../app/Page";
import { useList } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import { Button, DataView, EmptyState, SkeletonList, type Column } from "../../design/components";
import { t } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import { productText, refNumber } from "./labels";
import { ShopifyReturnDialog } from "./ShopifyReturnDialog";
import s from "../screens.module.css";

/**
 * Shopify sales whose order now shows a refund, with no return entered yet (design note S-4, Q3). The reminder goes
 * away once a return is saved for the order. Owner only.
 */
export default function RefundRemindersScreen() {
  const list = useList<LedgerRow>("/held-rows", { kind: "refund_not_entered" });
  const [returning, setReturning] = useState<LedgerRow | null>(null);
  const enter = (r: LedgerRow) => <Button size="sm" onClick={() => setReturning(r)}>{t("refund.enter_return")}</Button>;
  const columns: Column<LedgerRow>[] = [
    { key: "order", header: t("ledger.order"), cell: (r) => <span className={s.mono}>{refNumber(r)}</span> },
    { key: "item", header: t("ledger.product"), cell: (r) => productText(r) },
    { key: "date", header: t("ledger.shipped"), cell: (r) => formatDate(r.sale_date), from: "lg" },
    { key: "qty", header: t("ledger.qty"), align: "right", cell: (r) => <span className="num">{formatQty(r.qty)}</span> },
    { key: "amount", header: t("ledger.amount"), align: "right", cell: (r) => <span className="num">{formatPaise(r.sale_taxable_paise)}</span> },
    { key: "act", header: <span className="visually-hidden">{t("refund.enter_return")}</span>, cell: enter },
  ];
  return (
    <Page title={t("refund.title")} subtitle={t("refund.subtitle")}>
      {list.isPending ? <SkeletonList label={t("common.loading")} /> : list.isError ? <ErrorPanel error={list.error} retry={() => void list.refetch()} /> : list.items.length === 0 ? (
        <EmptyState title={t("refund.none")}>{t("refund.none_body")}</EmptyState>
      ) : (
        <DataView label={t("refund.title")} rows={list.items} rowKey={(r) => r.id} columns={columns}
          card={(r) => ({ title: `${refNumber(r)} · ${productText(r)}`, meta: [formatDate(r.sale_date), t("ledger.qty_n", { qty: formatQty(r.qty) }), formatPaise(r.sale_taxable_paise)].join(" · "), side: enter(r) })}
          hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()} total={list.total} totalCapped={list.totalCapped} />
      )}
      {returning && <ShopifyReturnDialog sale={returning} onClose={() => setReturning(null)} />}
    </Page>
  );
}
