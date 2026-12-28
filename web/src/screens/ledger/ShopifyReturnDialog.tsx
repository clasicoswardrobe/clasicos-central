import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../../api/client";
import type { CreditReason, LedgerRow, ReturnPreview } from "../../api/types";
import { useToday } from "../../app/hooks";
import { invalidate } from "../../app/query";
import { saveErrorMessage } from "../../app/states";
import { AlertCard, Button, Checkbox, DateField, Dialog, QuantityStepper, SelectField, useToast } from "../../design/components";
import { t } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { useSubmissionKey } from "../../lib/idempotency";
import { formatPaise } from "../../lib/money";
import { compareQty, formatQty } from "../../lib/qty";
import { productText, refNumber } from "./labels";
import s from "../screens.module.css";

const REASONS: CreditReason[] = ["size_issue", "damaged_in_transit", "defective", "colour_mismatch", "not_as_described", "customer_changed_mind", "delivery_failed", "other"];

/**
 * A return against a Shopify sale (design note S-5, D-6). The system works out the amount; the preview shows exactly
 * the figure that will be saved (W-3). Shopify sales do not change stock in 1b, so neither do their returns.
 */
export function ShopifyReturnDialog({ sale, onClose }: { sale: LedgerRow; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const today = useToday();
  const key = useSubmissionKey();
  const [day, setDay] = useState(today);
  const [qty, setQty] = useState("1");
  const [reason, setReason] = useState<CreditReason>("size_issue");
  const [resellable, setResellable] = useState(true);
  const [preview, setPreview] = useState<ReturnPreview | null>(null);
  const [previewError, setPreviewError] = useState<unknown>(null);
  const [left, setLeft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const body = useMemo(() => (Number(qty) > 0 && day ? { return_date: day, qty: Number(qty), reason_code: reason, resellable } : null), [day, qty, reason, resellable]);

  useEffect(() => {
    setPreview(null);
    setPreviewError(null);
    if (!body) return;
    const ctl = new AbortController();
    const id = setTimeout(() => {
      api.post<ReturnPreview>(`/sales-ledger/${sale.id}/returns/preview`, body, { signal: ctl.signal, retries: 1 })
        .then((p) => {
          setPreview(p);
          setLeft(String(Number(p.qty_sold) - Number(p.qty_returned_before)));
        })
        .catch((e) => (e as Error).name !== "AbortError" && setPreviewError(e));
    }, 300);
    return () => {
      clearTimeout(id);
      ctl.abort();
    };
  }, [body, sale.id]);

  const save = async () => {
    if (!body) return;
    setBusy(true);
    setError(null);
    try {
      await api.post(`/sales-ledger/${sale.id}/returns`, body, { idempotencyKey: key.for(body) });
      invalidate(qc, "/sales-ledger", "/held-rows", "/home");
      toast({ message: t("sreturn.saved_toast", { order: refNumber(sale), amount: formatPaise(-(preview?.sale_taxable_paise ?? 0)) }) });
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const nothingLeft = left !== null && compareQty(left, "0") <= 0;
  const qtyError = previewError instanceof ApiError ? previewError.fieldErrors.qty : undefined;
  const dateError = previewError instanceof ApiError ? previewError.fieldErrors.return_date : undefined;
  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()} title={t("sreturn.title", { order: refNumber(sale) })}
      description={t("sreturn.sale", { product: productText(sale), date: formatDate(sale.sale_date), qty: formatQty(sale.qty) })}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>{t("common.cancel")}</Button>
          <Button onClick={() => void save()} loading={busy} disabled={!preview || nothingLeft}>
            {preview ? t("sreturn.confirm_amount", { amount: formatPaise(-preview.sale_taxable_paise) }) : t("sreturn.confirm")}
          </Button>
        </>
      }>
      <div className={s.stack}>
        {left !== null && preview && (
          <p className={s.muted}>{t("sreturn.already", { returned: formatQty(preview.qty_returned_before), left: formatQty(left) })}</p>
        )}
        <div className={s.formGrid}>
          <DateField label={t("sreturn.date")} required value={day} min={sale.sale_date} max={today} onChange={(e) => setDay(e.target.value)} error={dateError} />
          <QuantityStepper label={t("sreturn.qty")} value={qty} max={left ?? sale.qty} onChange={setQty} error={qtyError} />
        </div>
        <SelectField label={t("return.reason")} value={reason} onChange={(e) => setReason(e.target.value as CreditReason)}
          options={REASONS.map((r) => ({ value: r, label: t(`enums.credit_reason.${r}`) }))} />
        <Checkbox label={t("return.resellable")} checked={resellable} onChange={setResellable}
          hint={resellable ? t("sreturn.resellable_hint") : t("sreturn.damaged_hint")} />
        {preview && (
          <dl className={s.totals}>
            <dt className={s.grand}>{t("sreturn.amount")}</dt><dd className={s.grand}>{formatPaise(-preview.sale_taxable_paise)}</dd>
          </dl>
        )}
        <p className={s.muted}>{t("sreturn.no_stock")}</p>
        {previewError !== null && !qtyError && !dateError && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(previewError)}</p></AlertCard>}
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      </div>
    </Dialog>
  );
}
