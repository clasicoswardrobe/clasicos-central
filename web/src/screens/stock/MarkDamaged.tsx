import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import { useDeviceLocation } from "../../app/hooks";
import { invalidate } from "../../app/query";
import { saveErrorMessage } from "../../app/states";
import { AlertCard, Button, Dialog, QuantityStepper, SelectField, TextField, useToast } from "../../design/components";
import { t } from "../../i18n";
import { newKey } from "../../lib/idempotency";
import s from "../screens.module.css";

/** Mark damaged (Phase 2, 5.10): quantity and reason; the stock moves to the damaged location. */
export function MarkDamagedButton({ variantId, sku }: { variantId: string; sku: string }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [deviceLoc, selling] = useDeviceLocation();
  const [open, setOpen] = useState(false);
  const [loc, setLoc] = useState<string>("");
  const [qty, setQty] = useState("1");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [key] = useState(newKey);
  const location = loc || deviceLoc || "";
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post("/stock/damaged", { variant_id: variantId, location_id: location, qty, reason: reason.trim() }, { idempotencyKey: key });
      invalidate(qc, "/stock", "/variants", "/products");
      toast({ message: t("stock.damaged_toast", { qty, sku }) });
      setOpen(false);
      setReason("");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <div><Button variant="secondary" onClick={() => setOpen(true)}>{t("stock.mark_damaged")}</Button></div>
      <Dialog open={open} onOpenChange={setOpen} title={t("stock.mark_damaged_title", { sku })} description={t("stock.mark_damaged_body")}
        actions={<><Button variant="secondary" onClick={() => setOpen(false)}>{t("common.cancel")}</Button>
          <Button onClick={() => void save()} loading={busy} disabled={!location || !reason.trim() || !qty}>{t("stock.mark_damaged")}</Button></>}>
        <div className={s.stack}>
          {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
          <SelectField label={t("stock.location")} value={location} onChange={(e) => setLoc(e.target.value)} options={selling.map((l) => ({ value: l.id, label: l.code }))} />
          <QuantityStepper label={t("stock.qty")} value={qty} onChange={setQty} />
          <TextField label={t("stock.reason")} required value={reason} onChange={(e) => setReason(e.target.value)} />
        </div>
      </Dialog>
    </>
  );
}
