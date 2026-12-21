import { useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Check, Clock, Undo2 } from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import type { Purchase, PurchasePaymentMode } from "../../api/types";
import { useToday } from "../../app/hooks";
import { invalidate } from "../../app/query";
import { saveErrorMessage } from "../../app/states";
import { AlertCard, ConfirmDialog, DateField, SelectField, StatusChip, useToast } from "../../design/components";
import { t, tn } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import p from "./purchases.module.css";

export const PAYMENT_MODES: PurchasePaymentMode[] = ["bank_transfer", "upi", "cash", "cheque", "card"];

export const modeOptions = () => PAYMENT_MODES.map((m) => ({ value: m, label: t(`enums.purchase_payment_mode.${m}`) }));

export function isOverdue(pu: Pick<Purchase, "status" | "payment_status" | "due_date">, today: string): boolean {
  return pu.status !== "reversed" && pu.payment_status === "unpaid" && !!pu.due_date && pu.due_date < today;
}

/** One status per bill: reversed, overdue, unpaid (with due date) or paid (with mode). Icon + word, never colour alone. */
export function PurchaseState({ pu }: { pu: Purchase }) {
  const today = useToday();
  if (pu.status === "reversed")
    return <StatusChip tone="danger" icon={<Undo2 size={14} aria-hidden="true" />}>{t("enums.purchase_status.reversed")}</StatusChip>;
  if (pu.payment_status === "unpaid") {
    const late = isOverdue(pu, today);
    return (
      <span className={p.stack}>
        <span>
          <StatusChip tone={late ? "danger" : "warning"} icon={late ? <AlertCircle size={14} aria-hidden="true" /> : <Clock size={14} aria-hidden="true" />}>
            {late ? t("purchase.overdue") : t("purchase.unpaid")}
          </StatusChip>
        </span>
        <span className={p.sub}>
          {pu.due_date ? (late ? t("purchase.overdue_since", { date: formatDate(pu.due_date) }) : t("purchase.due_on", { date: formatDate(pu.due_date) })) : t("purchase.no_due")}
        </span>
      </span>
    );
  }
  return (
    <span className={p.stack}>
      <span>
        <StatusChip tone="success" icon={<Check size={14} aria-hidden="true" />}>
          {pu.payment_mode ? t("purchase.paid_mode", { mode: t(`enums.purchase_payment_mode.${pu.payment_mode}`) }) : t("purchase.paid_plain")}
        </StatusChip>
      </span>
      <span className={p.sub}>{pu.paid_on ? t("purchase.paid_on", { date: formatDate(pu.paid_on) }) : t("purchase.mode_unknown")}</span>
    </span>
  );
}

/** Record payment for one or more unpaid bills: mode and date, all or none. */
export function MarkPaidDialog({ open, onOpenChange, bills, onDone }: {
  open: boolean; onOpenChange: (o: boolean) => void; bills: Purchase[]; onDone?: () => void;
}) {
  const qc = useQueryClient();
  const toast = useToast();
  const today = useToday();
  const [mode, setMode] = useState<PurchasePaymentMode | "">("");
  const [paidOn, setPaidOn] = useState(today);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const total = bills.reduce((a, b) => a + (b.total_paise ?? 0), 0);
  const latestBill = bills.reduce((a, b) => (b.bill_date > a ? b.bill_date : a), "");
  return (
    <ConfirmDialog open={open} onOpenChange={onOpenChange} title={tn("purchase.mark_paid_title", bills.length)}
      description={t("purchase.mark_paid_body", { total: formatPaise(total) })} confirmLabel={t("purchase.mark_paid")} busy={busy}
      confirmDisabled={!mode || !paidOn}
      onConfirm={async () => {
        setBusy(true);
        setError(null);
        try {
          await api.post("/purchases/payments", { purchase_ids: bills.map((b) => b.id), payment_mode: mode, paid_on: paidOn });
          invalidate(qc, "/purchases", "/purchases/summary");
          toast({ message: tn("purchase.paid_toast", bills.length) });
          onOpenChange(false);
          onDone?.();
        } catch (e) {
          setError(e);
        } finally {
          setBusy(false);
        }
      }}>
      <SelectField label={t("purchase.payment_mode")} required value={mode} placeholder={t("common.choose")}
        onChange={(e) => setMode(e.target.value as PurchasePaymentMode)} options={modeOptions()} />
      <DateField label={t("purchase.payment_date")} required value={paidOn} min={latestBill || undefined} max={today}
        onChange={(e) => setPaidOn(e.target.value)} />
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
    </ConfirmDialog>
  );
}
