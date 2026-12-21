import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router";
import { api } from "../../api/client";
import type { WriteOff } from "../../api/types";
import { useAuth } from "../../app/auth";
import { PageSkeleton } from "../../app/Layout";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, Card, ConfirmDialog, DefinitionList, StatusChip, TextArea, useToast } from "../../design/components";
import { t } from "../../i18n";
import { formatDateTime } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import { WO_TONE } from "./WriteOffListScreen";
import s from "../screens.module.css";

/** Approve shows the loss that will be recorded before the owner confirms; reject needs a note. */
export default function WriteOffDetailScreen() {
  const { id = "" } = useParams();
  const { isOwner } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const w = useItem<WriteOff>(`/write-offs/${id}`, undefined, { staleTime: 0 });
  const [dialog, setDialog] = useState<null | "approve" | "reject">(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (w.isPending) return <PageSkeleton />;
  if (w.isError) return <ErrorPanel error={w.error} retry={() => void w.refetch()} />;
  const wo = w.data;
  const decide = async (path: "approve" | "reject") => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/write-offs/${wo.id}/${path}`, { decision_note: note.trim() || null });
      invalidate(qc, "/write-offs", "/stock", "/home");
      toast({ message: t(path === "approve" ? "writeoff.approved_toast" : "writeoff.rejected_toast", { sku: wo.sku }) });
      setDialog(null);
    } catch (e) {
      setError(e);
      invalidate(qc, `/write-offs/${wo.id}`);
    } finally {
      setBusy(false);
    }
  };
  const est = wo.estimated_cost_paise;
  return (
    <Page title={t("writeoff.detail_title", { sku: wo.sku })} back="/write-offs" meta={<StatusChip tone={WO_TONE[wo.status]}>{t(`enums.write_off_status.${wo.status}`)}</StatusChip>}>
      <Card>
        <DefinitionList items={[
          [t("writeoff.item"), `${wo.product_name ?? ""} · ${wo.sku}`],
          [t("stock.location"), wo.location_code],
          [t("stock.qty"), formatQty(wo.qty)],
          [t("writeoff.reason"), `${t(`enums.write_off_reason.${wo.reason}`)}${wo.reason_text ? ` · ${wo.reason_text}` : ""}`],
          [t("writeoff.requested"), formatDateTime(wo.created_at)],
          ...(wo.decided_at ? ([[t("writeoff.decided"), `${formatDateTime(wo.decided_at)}${wo.decision_note ? ` · ${wo.decision_note}` : ""}`]] as [string, string][]) : []),
          ...(isOwner && wo.cost_paise != null ? ([[t("writeoff.loss"), formatPaise(wo.cost_paise)]] as [string, string][]) : []),
          ...(isOwner && wo.status === "pending" ? ([[t("writeoff.loss_if_approved"), est == null ? t("writeoff.not_enough_stock") : formatPaise(est)]] as [string, string][]) : []),
        ]} />
        {isOwner && wo.status === "pending" && (
          <div className={s.actions}>
            <Button onClick={() => setDialog("approve")} disabled={est == null}>{t("writeoff.approve")}</Button>
            <Button variant="secondary" onClick={() => setDialog("reject")}>{t("writeoff.reject")}</Button>
          </div>
        )}
      </Card>
      <ConfirmDialog open={dialog === "approve"} onOpenChange={(o) => !o && setDialog(null)} title={t("writeoff.approve_title")}
        description={t("writeoff.approve_body", { qty: formatQty(wo.qty), sku: wo.sku, loss: formatPaise(est ?? 0) })}
        confirmLabel={t("writeoff.approve_confirm", { loss: formatPaise(est ?? 0) })} busy={busy} onConfirm={() => void decide("approve")}>
        <TextArea label={t("writeoff.note_optional")} value={note} onChange={(e) => setNote(e.target.value)} />
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      </ConfirmDialog>
      <ConfirmDialog open={dialog === "reject"} onOpenChange={(o) => !o && setDialog(null)} title={t("writeoff.reject_title")} tone="danger"
        confirmLabel={t("writeoff.reject")} busy={busy} confirmDisabled={note.trim().length < 3} onConfirm={() => void decide("reject")}>
        <TextArea label={t("writeoff.note_required")} required value={note} onChange={(e) => setNote(e.target.value)} hint={t("writeoff.note_hint")} />
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      </ConfirmDialog>
    </Page>
  );
}
