import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router";
import { api, upload } from "../../api/client";
import type { Purchase, PurchaseLine } from "../../api/types";
import { useAuth } from "../../app/auth";
import { PageSkeleton } from "../../app/Layout";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, Card, ConfirmDialog, DataView, DefinitionList, FileUpload, StatusChip, TextArea, useToast, type Column } from "../../design/components";
import { t } from "../../i18n";
import { formatDate, formatDateTime } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import s from "../screens.module.css";
import { MarkPaidDialog, PurchaseState } from "./payment";

export default function PurchaseDetailScreen() {
  const { id = "" } = useParams();
  const { isOwner } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const p = useItem<Purchase>(`/purchases/${id}`);
  const [reversing, setReversing] = useState(false);
  const [paying, setPaying] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (p.isPending) return <PageSkeleton />;
  if (p.isError) return <ErrorPanel error={p.error} retry={() => void p.refetch()} />;
  const pu = p.data;
  const columns: Column<PurchaseLine>[] = [
    { key: "sku", header: t("variant.sku"), cell: (l) => <span className={s.mono}>{l.sku}</span> },
    { key: "qty", header: t("stock.qty"), align: "right", cell: (l) => formatQty(l.qty) },
    ...(isOwner
      ? ([
          { key: "price", header: t("purchase.unit_price"), align: "right", cell: (l: PurchaseLine) => formatPaise(l.unit_price_paise) },
          { key: "gst", header: t("purchase.gst_rate"), align: "right", cell: (l: PurchaseLine) => `${Number(l.gst_rate)}%`, from: "lg" },
          { key: "landed", header: t("purchase.landed"), align: "right", cell: (l: PurchaseLine) => formatPaise(l.landed_unit_cost_paise) },
          { key: "total", header: t("purchase.line_total"), align: "right", cell: (l: PurchaseLine) => formatPaise(l.line_total_paise), from: "lg" },
        ] as Column<PurchaseLine>[])
      : []),
    { key: "left", header: t("purchase.left_in_batch"), align: "right", cell: (l) => formatQty(l.qty_remaining), from: "lg" },
  ];
  return (
    <Page title={`${pu.supplier_name ?? ""} · ${pu.bill_number}`} back="/purchases"
      meta={pu.status === "reversed" && <StatusChip tone="danger">{t("enums.purchase_status.reversed")}</StatusChip>}
      actions={isOwner && pu.status !== "reversed" && <Button variant="danger" onClick={() => setReversing(true)}>{t("purchase.reverse")}</Button>}>
      {pu.status === "reversed" && <AlertCard tone="danger" title={t("purchase.reversed_on", { when: formatDateTime(pu.reversed_at) })}><p>{pu.reverse_reason}</p></AlertCard>}
      <div className={s.split}>
        <Card title={t("purchase.lines")}>
          <DataView label={t("purchase.lines")} rows={pu.lines ?? []} rowKey={(l) => l.id} columns={columns}
            card={(l) => ({ title: `${l.sku} × ${formatQty(l.qty)}`, meta: isOwner ? t("purchase.landed_each", { cost: formatPaise(l.landed_unit_cost_paise) }) : undefined,
              side: isOwner ? <strong className="num">{formatPaise(l.line_total_paise)}</strong> : undefined })} />
        </Card>
        <Card title={t("purchase.bill")}>
          <DefinitionList items={[
            [t("purchase.bill_date"), formatDate(pu.bill_date)],
            [t("purchase.bill_number"), pu.bill_number],
            ...(isOwner ? ([
              [t("purchase.transport"), formatPaise(pu.transport_paise)],
              [t("purchase.other"), formatPaise(pu.other_charges_paise)],
              [t("purchase.gst_total"), formatPaise(pu.gst_paise)],
              [t("purchase.total"), formatPaise(pu.total_paise)],
            ] as [string, string][]) : []),
            ...(pu.notes ? ([[t("purchase.notes"), pu.notes]] as [string, string][]) : []),
          ]} />
        </Card>
        <Card title={t("purchase.payment_section")}>
          <PurchaseState pu={pu} />
          {isOwner && pu.status !== "reversed" && pu.payment_status === "unpaid" && (
            <div><Button onClick={() => setPaying(true)}>{t("purchase.mark_paid")}</Button></div>
          )}
        </Card>
        {isOwner && (
          <Card title={t("purchase.supplier_bill")}>
            <FileUpload label={pu.bill_attachment_id ? t("purchase.replace_bill") : t("purchase.attach_bill")} hint={t("expense.bill_hint")}
              current={pu.bill_attachment_id
                ? <a href={`/api/v1/attachments/${pu.bill_attachment_id}`} download={pu.bill_file_name ?? undefined}>{t("purchase.download_bill")}{pu.bill_file_name ? ` (${pu.bill_file_name})` : ""}</a>
                : undefined}
              upload={async (file, onProgress) => {
                const form = new FormData();
                form.append("file", file);
                await upload(`/purchases/${pu.id}/bill`, form, onProgress);
                invalidate(qc, "/purchases");
              }} />
          </Card>
        )}
      </div>
      <MarkPaidDialog open={paying} onOpenChange={setPaying} bills={[pu]} />
      <ConfirmDialog open={reversing} onOpenChange={setReversing} title={t("purchase.reverse_title")} description={t("purchase.reverse_body")} tone="danger"
        confirmLabel={t("purchase.reverse")} busy={busy} confirmDisabled={reason.trim().length < 3}
        onConfirm={async () => {
          setBusy(true);
          setError(null);
          try {
            await api.post(`/purchases/${pu.id}/reverse`, { reason: reason.trim() });
            invalidate(qc, "/purchases", "/stock", "/variants");
            setReversing(false);
            toast({ message: t("purchase.reversed_toast") });
          } catch (e) {
            setError(e);
          } finally {
            setBusy(false);
          }
        }}>
        <TextArea label={t("purchase.reverse_reason")} required value={reason} onChange={(e) => setReason(e.target.value)} />
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      </ConfirmDialog>
    </Page>
  );
}
