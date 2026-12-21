import { useQueryClient } from "@tanstack/react-query";
import { Ban, IndianRupee, RotateCcw, Share2, Truck } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { api, sharePdf } from "../../api/client";
import type { CreditReason, Customer, Invoice, InvoiceLine } from "../../api/types";
import { useAuth } from "../../app/auth";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import { PageSkeleton } from "../../app/Layout";
import {
  AlertCard,
  Button,
  Card,
  ConfirmDialog,
  DataView,
  DefinitionList,
  StatusChip,
  TextArea,
  useToast,
  type Column,
} from "../../design/components";
import { t } from "../../i18n";
import { formatDate, formatDateTime } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import { formatPhone, stateName } from "../../lib/states";
import { InvoiceStatus } from "./status";
import { ReturnDialog } from "./ReturnDialog";
import s from "../screens.module.css";

/** Invoice detail (Phase 2, 5.4): GST per line; cost and margin, Cancel and Return for the owner only. */
export default function InvoiceDetailScreen() {
  const { id = "" } = useParams();
  const { isOwner } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const inv = useItem<Invoice>(`/invoices/${id}`);
  const cust = useItem<Customer>(inv.data?.customer_id ? `/customers/${inv.data.customer_id}` : null);
  const [dialog, setDialog] = useState<null | "cancel" | "dispatch" | "paid" | "return">(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [sharing, setSharing] = useState(false);
  const [params, setParams] = useSearchParams();

  // The list's "•••" menu links here with ?action=cancel|paid|return; open that dialog if it's allowed.
  useEffect(() => {
    const action = params.get("action");
    const i = inv.data;
    if (!action || !i) return;
    const live = i.status !== "cancelled";
    const allowed = isOwner && live && (
      action === "return" || (action === "paid" && i.payment_status === "cod_pending") || (action === "cancel" && !(i.credit_notes?.length)));
    if (allowed) setDialog(action as "cancel" | "paid" | "return");
    setParams({}, { replace: true });
  }, [inv.data, params, isOwner, setParams]);

  if (inv.isPending) return <PageSkeleton />;
  if (inv.isError) return <ErrorPanel error={inv.error} retry={() => void inv.refetch()} />;
  const i = inv.data;
  const cancelled = i.status === "cancelled";
  const intra = i.place_of_supply_state === i.location_state;
  const hasCn = (i.credit_notes?.length ?? 0) > 0;

  const act = async (path: string, body: unknown, done: string) => {
    setBusy(true);
    setError(null);
    try {
      await api.post(path, body);
      invalidate(qc, `/invoices`, "/home", "/stock", "/credit-notes");
      setDialog(null);
      setReason("");
      toast({ message: done });
    } catch (e) {
      setError(e);
      invalidate(qc, `/invoices/${id}`); // conflict: reload the item (8.8)
    } finally {
      setBusy(false);
    }
  };

  const columns: Column<InvoiceLine>[] = [
    { key: "item", header: t("invoice.item"), cell: (l) => (<><div>{l.product_name_snapshot}</div><span className={s.muted}>{l.sku_snapshot} · {t("invoice.hsn", { hsn: l.hsn_code ?? "—" })}</span></>) },
    { key: "qty", header: t("invoice.qty"), align: "right", cell: (l) => formatQty(l.qty) },
    { key: "price", header: t("invoice.price"), align: "right", cell: (l) => formatPaise(l.unit_price_paise) },
    { key: "disc", header: t("invoice.discount"), align: "right", cell: (l) => formatPaise(l.line_discount_paise + l.invoice_discount_share_paise), from: "lg" },
    { key: "taxable", header: t("invoice.taxable"), align: "right", cell: (l) => formatPaise(l.taxable_paise), from: "lg" },
    { key: "gst", header: t("invoice.gst"), align: "right", cell: (l) => `${formatQty(l.gst_rate)}% · ${formatPaise(l.cgst_paise + l.sgst_paise + l.igst_paise)}` },
    ...(isOwner
      ? ([
          { key: "cost", header: t("invoice.cost"), align: "right", cell: (l) => formatPaise(l.cost_paise), from: "lg" },
          { key: "margin", header: t("invoice.margin"), align: "right", cell: (l) => formatPaise(l.margin_paise), from: "lg" },
        ] as Column<InvoiceLine>[])
      : []),
    { key: "total", header: t("invoice.total"), align: "right", cell: (l) => formatPaise(l.line_total_paise) },
  ];

  const actions = (
    <div className={s.actions}>
      <Button variant="secondary" icon={<Share2 size={18} aria-hidden="true" />} loading={sharing} loadingLabel={t("common.loading")}
        onClick={async () => {
          setSharing(true);
          try {
            await sharePdf(`/invoices/${i.id}/pdf`, `${i.invoice_number}.pdf`);
          } catch (e) {
            toast({ message: saveErrorMessage(e), tone: "danger" });
          } finally {
            setSharing(false);
          }
        }}>
        {t("invoice.pdf")}
      </Button>
      {!cancelled && !i.dispatched_at && (i.channel !== "store" || i.payment_type === "cod") && (
        <Button variant="secondary" icon={<Truck size={18} aria-hidden="true" />} onClick={() => setDialog("dispatch")}>{t("invoice.dispatch")}</Button>
      )}
      {isOwner && !cancelled && i.payment_status === "cod_pending" && (
        <Button variant="secondary" icon={<IndianRupee size={18} aria-hidden="true" />} onClick={() => setDialog("paid")}>{t("invoice.record_cod")}</Button>
      )}
      {isOwner && !cancelled && (
        <Button variant="secondary" icon={<RotateCcw size={18} aria-hidden="true" />} onClick={() => setDialog("return")}>{t("invoice.return")}</Button>
      )}
      {isOwner && !cancelled && !hasCn && (
        <Button variant="danger" icon={<Ban size={18} aria-hidden="true" />} onClick={() => setDialog("cancel")}>{t("invoice.cancel")}</Button>
      )}
    </div>
  );

  return (
    <Page title={i.invoice_number} back="/invoices" meta={<InvoiceStatus inv={i} />}>
      {error !== null && dialog === null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      {cancelled && (
        <AlertCard tone="danger" title={t("invoice.cancelled_on", { date: formatDateTime(i.cancelled_at) })}>
          <p>{i.cancel_reason}</p>
        </AlertCard>
      )}
      {actions}
      <div className={s.split}>
        <div className={s.stack}>
          <Card title={t("invoice.items")}>
            <DataView label={t("invoice.items")} rows={i.lines ?? []} rowKey={(l) => l.id} columns={columns}
              card={(l) => ({
                title: `${l.product_name_snapshot} × ${formatQty(l.qty)}`,
                meta: `${l.sku_snapshot} · ${t("invoice.gst_rate", { rate: formatQty(l.gst_rate) })} ${formatPaise(l.cgst_paise + l.sgst_paise + l.igst_paise)}${isOwner && l.margin_paise !== undefined ? ` · ${t("invoice.margin")} ${formatPaise(l.margin_paise)}` : ""}`,
                side: <strong className="num">{formatPaise(l.line_total_paise)}</strong>,
              })} />
          </Card>
          {hasCn && (
            <Card title={t("invoice.credit_notes")}>
              {i.credit_notes!.map((c) => (
                <div key={c.id} className={s.spread}>
                  <span><span className={s.mono}>{c.credit_note_number}</span> · {formatDate(c.credit_note_date)} · {t(`enums.credit_reason.${c.reason_code as CreditReason}`)}</span>
                  <strong className="num">{formatPaise(-c.total_paise)}</strong>
                </div>
              ))}
            </Card>
          )}
        </div>
        <div className={s.stack}>
          <Card title={t("invoice.totals")}>
            <dl className={s.totals}>
              <dt>{t("invoice.subtotal")}</dt><dd>{formatPaise(i.subtotal_paise)}</dd>
              {i.discount_paise > 0 && (<><dt>{t("invoice.discount")}</dt><dd>{formatPaise(-i.discount_paise)}</dd></>)}
              <dt>{t("invoice.taxable")}</dt><dd>{formatPaise(i.taxable_paise)}</dd>
              {intra ? (
                <><dt>{t("invoice.cgst")}</dt><dd>{formatPaise(i.cgst_paise)}</dd><dt>{t("invoice.sgst")}</dt><dd>{formatPaise(i.sgst_paise)}</dd></>
              ) : (
                <><dt>{t("invoice.igst")}</dt><dd>{formatPaise(i.igst_paise)}</dd></>
              )}
              <dt className={s.grand}>{t("invoice.total")}</dt><dd className={s.grand}>{formatPaise(i.total_paise)}</dd>
              {(i.credited_paise ?? 0) > 0 && (<><dt>{t("invoice.credited")}</dt><dd>{formatPaise(-(i.credited_paise ?? 0))}</dd></>)}
              {(i.amount_due_paise ?? 0) > 0 && (<><dt>{t("invoice.amount_due")}</dt><dd>{formatPaise(i.amount_due_paise)}</dd></>)}
              {isOwner && i.margin_paise !== undefined && (<><dt>{t("invoice.margin")}</dt><dd>{formatPaise(i.margin_paise)}</dd></>)}
            </dl>
          </Card>
          <Card title={t("invoice.details")}>
            <DefinitionList items={[
              [t("invoice.date"), formatDate(i.invoice_date)],
              [t("invoice.location"), i.location_code ?? "—"],
              [t("invoice.place_of_supply"), stateName(i.place_of_supply_state)],
              [t("invoice.payment"), `${t(`enums.payment_type.${i.payment_type}`)} · ${t(`enums.payment_status.${i.payment_status}`)}`],
              [t("invoice.channel"), `${t(`enums.channel.${i.channel}`)}${i.channel_order_ref ? ` · ${i.channel_order_ref}` : ""}`],
              ...(i.coupon_code ? ([[t("invoice.coupon"), i.coupon_code]] as [string, string][]) : []),
              [t("invoice.dispatched"), i.dispatched_at ? formatDateTime(i.dispatched_at) : t("common.no")],
              [t("invoice.seller_gstin"), <span className={s.mono} key="g">{i.seller_gstin}</span>],
            ]} />
          </Card>
          <Card title={t("invoice.customer")}>
            {!i.customer_id ? (
              <p>{t("invoice.walk_in")}</p>
            ) : cust.data ? (
              <div className={s.stack}>
                <Link to={`/customers/${cust.data.id}`}><strong>{cust.data.name}</strong></Link>
                <span>{cust.data.phone ? formatPhone(cust.data.phone) : cust.data.phone_masked}</span>
                {cust.data.address && <span className={s.muted}>{cust.data.address}</span>}
                {cust.data.contact_masked && <span className={s.muted}>{t("customer.contact_hidden")}</span>}
              </div>
            ) : (
              <p>{i.customer_name}</p>
            )}
          </Card>
        </div>
      </div>

      <ConfirmDialog open={dialog === "cancel"} onOpenChange={(o) => !o && setDialog(null)} title={t("invoice.cancel_title", { number: i.invoice_number })}
        description={t("invoice.cancel_body")} confirmLabel={t("invoice.cancel_confirm")} tone="danger" busy={busy}
        confirmDisabled={reason.trim().length < 3}
        onConfirm={() => void act(`/invoices/${i.id}/cancel`, { reason: reason.trim() }, t("invoice.cancelled_toast", { number: i.invoice_number }))}>
        <TextArea label={t("invoice.cancel_reason")} value={reason} onChange={(e) => setReason(e.target.value)} required
          hint={t("invoice.cancel_reason_hint")} />
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      </ConfirmDialog>
      <ConfirmDialog open={dialog === "dispatch"} onOpenChange={(o) => !o && setDialog(null)} title={t("invoice.dispatch_title")}
        description={t("invoice.dispatch_body")} confirmLabel={t("invoice.dispatch")} busy={busy}
        onConfirm={() => void act(`/invoices/${i.id}/dispatch`, {}, t("invoice.dispatched_toast"))} />
      <ConfirmDialog open={dialog === "paid"} onOpenChange={(o) => !o && setDialog(null)} title={t("invoice.record_cod")}
        description={t("invoice.record_cod_body", { amount: formatPaise(i.amount_due_paise ?? i.total_paise) })} confirmLabel={t("invoice.record_cod_confirm")} busy={busy}
        onConfirm={() => void act(`/invoices/${i.id}/payment`, { payment_status: "cod_remitted" }, t("invoice.cod_recorded_toast"))} />
      {dialog === "return" && <ReturnDialog invoice={i} onClose={() => setDialog(null)} />}
      {i.created_at && <p className={s.muted}>{t("invoice.created_at", { when: formatDateTime(i.created_at) })}</p>}
      {i.status === "issued" && i.payment_status === "cod_pending" && !isOwner && (
        <StatusChip tone="warning">{t("invoice.cod_owner_records")}</StatusChip>
      )}
    </Page>
  );
}
