import { Undo2 } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";
import type { LedgerRowDetail } from "../../api/types";
import { Page } from "../../app/Page";
import { useItem } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import { AlertCard, Button, Card, DataView, DefinitionList, SkeletonList, type Column } from "../../design/components";
import { t, tEnum } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import { stateName } from "../../lib/states";
import { costMethodText, costText, isShopifySale, productText, refNumber, sourceText } from "./labels";
import { Flags } from "./SalesLedgerScreen";
import { ShopifyReturnDialog } from "./ShopifyReturnDialog";

/** One sales ledger row: its details, where it came from, and its returns (design note S-6). Owner only. */
export default function LedgerRowScreen() {
  const { id } = useParams();
  const q = useItem<LedgerRowDetail>(`/sales-ledger/${id}`);
  const [returning, setReturning] = useState(false);
  if (q.isPending) return <Page title={t("ledger.row_title")} back="/sales-ledger"><SkeletonList label={t("common.loading")} /></Page>;
  if (q.isError) return <Page title={t("ledger.row_title")} back="/sales-ledger"><ErrorPanel error={q.error} retry={() => void q.refetch()} /></Page>;
  const r = q.data;
  const from = r.invoice_id ? (
    <Link to={`/invoices/${r.invoice_id}`}>{t("ledger.open_invoice", { number: refNumber(r) })}</Link>
  ) : r.import_job_id ? (
    <Link to={`/shopify-imports/${r.import_job_id}`}>{t("ledger.open_import")}</Link>
  ) : r.reverses ? (
    <Link to={`/sales-ledger/${r.reverses.id}`}>{t("ledger.open_sale", { order: refNumber(r.reverses) })}</Link>
  ) : "—";
  const shopify = isShopifySale(r);
  const returnCost = (x: LedgerRowDetail["returns"][number]) => (x.returns_cost_paise ? t("ledger.lost", { amount: formatPaise(x.returns_cost_paise) }) : costText(x));
  const returnCols: Column<LedgerRowDetail["returns"][number]>[] = [
    { key: "date", header: t("ledger.date"), cell: (x) => formatDate(x.sale_date) },
    { key: "qty", header: t("ledger.qty"), align: "right", cell: (x) => <span className="num">{formatQty(x.qty)}</span> },
    { key: "reason", header: t("return.reason"), cell: (x) => tEnum("credit_reason", x.return_reason_code) },
    { key: "resellable", header: t("return.resellable"), cell: (x) => (x.resellable ? t("common.yes") : t("common.no")) },
    { key: "amount", header: t("ledger.amount"), align: "right", cell: (x) => <span className="num">{formatPaise(x.sale_taxable_paise)}</span> },
    { key: "cost", header: t("ledger.cost"), align: "right", cell: (x) => <span className="num">{returnCost(x)}</span> },
  ];
  return (
    <Page title={`${sourceText(r)} · ${refNumber(r)}`} back="/sales-ledger" subtitle={productText(r)}
      actions={shopify ? <Button icon={<Undo2 size={18} aria-hidden="true" />} onClick={() => setReturning(true)}>{t("refund.enter_return")}</Button> : undefined}>
      <Card>
        <DefinitionList items={[
          [r.channel === "shopify" ? t("ledger.shipped") : t("ledger.date"), formatDate(r.sale_date)],
          ...(r.order_date ? [[t("ledger.ordered"), formatDate(r.order_date)] as [string, string]] : []),
          [t("ledger.channel"), tEnum("channel", r.channel)],
          [t("ledger.product"), productText(r)],
          ...(r.item_name ? [[t("ledger.shopify_name"), r.item_name] as [string, string]] : []),
          [t("ledger.qty"), formatQty(r.qty)],
          [t("ledger.amount"), formatPaise(r.sale_taxable_paise)],
          [t("ledger.cost"), r.product_id && r.cogs_basis === "unknown" ? <>{costText(r)} · <Link to={`/product-costs/${r.product_id}`}>{t("costs.title")}</Link></> : costText(r)],
          ...(r.returns_cost_paise ? [[t("ledger.cost_loss"), formatPaise(r.returns_cost_paise)] as [string, string]] : []),
          ...(r.cogs_basis !== "unknown" ? [[t("ledger.cost_method"), costMethodText(r)] as [string, string]] : []),
          [t("ledger.delivered_to"), [r.delivery_city, r.delivery_state_code ? stateName(r.delivery_state_code) : null].filter(Boolean).join(", ") || "—"],
          ...(r.source === "return" ? [[t("return.reason"), tEnum("credit_reason", r.return_reason_code)] as [string, string],
            [t("return.resellable"), r.resellable ? t("common.yes") : t("common.no")] as [string, string]] : []),
          [t("ledger.came_from"), from],
          [t("ledger.flags"), r.review_flags.length ? <Flags flags={r.review_flags} /> : "—"],
        ]} />
      </Card>
      {r.source === "invoice" && Number(r.qty) > 0 && (
        <AlertCard tone="info"><p>{t("ledger.store_return_hint")}</p></AlertCard>
      )}
      {r.returns.length > 0 && (
        <Card title={t("ledger.returns")}>
          <DataView label={t("ledger.returns")} rows={r.returns} rowKey={(x) => x.id} columns={returnCols} href={(x) => `/sales-ledger/${x.id}`}
            card={(x) => ({ title: formatDate(x.sale_date), meta: [t("ledger.qty_n", { qty: formatQty(x.qty) }), tEnum("credit_reason", x.return_reason_code), x.cogs_basis === "unknown" || x.returns_cost_paise ? returnCost(x) : t("ledger.cost_n", { cost: costText(x) })].join(" · "),
              side: <strong className="num">{formatPaise(x.sale_taxable_paise)}</strong> })} />
        </Card>
      )}
      {returning && <ShopifyReturnDialog sale={r} onClose={() => setReturning(false)} />}
    </Page>
  );
}
