import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import type { StockRow } from "../../api/types";
import { invalidate } from "../../app/query";
import { saveErrorMessage } from "../../app/states";
import { AlertCard, ConfirmDialog, NumberField, TextField, useToast } from "../../design/components";
import { t } from "../../i18n";
import { newKey } from "../../lib/idempotency";
import { formatQty } from "../../lib/qty";

/** Thousandths, so quantities like 2.5 m are exact. */
const milli = (q: string) => Math.round(Number(q || 0) * 1000);
const fromMilli = (m: number) => (m / 1000).toFixed(3).replace(/\.?0+$/, "") || "0";

/** Set the counted quantity; the server records the difference as an adjustment with a reason (owner only). */
export function AdjustDialog({ row, onClose }: { row: StockRow | null; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [counted, setCounted] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [key] = useState(newKey);
  if (!row) return null;
  const delta = counted === "" ? 0 : milli(counted) - milli(row.qty_on_hand);
  const signed = delta > 0 ? `+${fromMilli(delta)}` : delta < 0 ? `-${fromMilli(-delta)}` : "0";
  return (
    <ConfirmDialog open onOpenChange={(o) => !o && onClose()} title={t("stock.adjust_title", { sku: row.sku })}
      description={t("stock.adjust_body", { location: row.location_code })} confirmLabel={t("stock.adjust_save")} busy={busy}
      confirmDisabled={counted === "" || delta === 0 || reason.trim().length === 0}
      onConfirm={async () => {
        setBusy(true);
        setError(null);
        try {
          await api.post("/stock/adjustments", { variant_id: row.variant_id, location_id: row.location_id, qty_delta: signed, reason: reason.trim() },
            { idempotencyKey: key });
          invalidate(qc, "/stock", "/variants", "/home");
          toast({ message: t("stock.adjusted_toast", { sku: row.sku, delta: signed }) });
          onClose();
        } catch (e) {
          setError(e);
        } finally {
          setBusy(false);
        }
      }}>
      <p>{t("stock.adjust_now", { qty: formatQty(row.qty_on_hand) })}</p>
      <NumberField label={t("stock.adjust_counted")} decimals={3} value={counted} onChange={setCounted} required />
      <p aria-live="polite"><strong>{counted === "" || delta === 0 ? t("stock.adjust_no_change") : t("stock.adjust_change", { delta: signed })}</strong></p>
      <TextField label={t("stock.adjust_reason")} hint={t("stock.adjust_reason_hint")} required value={reason} onChange={(e) => setReason(e.target.value)} />
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
    </ConfirmDialog>
  );
}
