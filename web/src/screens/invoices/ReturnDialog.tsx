import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { api } from "../../api/client";
import type { CreditNote, CreditReason, Invoice } from "../../api/types";
import { invalidate } from "../../app/query";
import { saveErrorMessage } from "../../app/states";
import { AlertCard, Button, Checkbox, Dialog, QuantityStepper, SelectField, TextField, useToast } from "../../design/components";
import { t } from "../../i18n";
import { useSubmissionKey } from "../../lib/idempotency";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import s from "../screens.module.css";

const REASONS: CreditReason[] = ["size_issue", "damaged_in_transit", "defective", "colour_mismatch", "not_as_described", "customer_changed_mind", "delivery_failed", "other"];

interface Pick {
  on: boolean;
  qty: string;
  resellable: boolean;
}

/** Return flow (Phase 2, 5.4): pick lines, quantity, resellable, reason; the credit total shows before saving. */
export function ReturnDialog({ invoice, onClose }: { invoice: Invoice; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const nav = useNavigate();
  const key = useSubmissionKey();
  const lines = useMemo(() => invoice.lines ?? [], [invoice.lines]);
  const [picks, setPicks] = useState<Record<string, Pick>>(() => Object.fromEntries(lines.map((l) => [l.id, { on: lines.length === 1, qty: formatQty(l.qty), resellable: true }])));
  const [reason, setReason] = useState<CreditReason>("size_issue");
  const [note, setNote] = useState("");
  const [preview, setPreview] = useState<CreditNote | null>(null);
  const [previewError, setPreviewError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const body = useMemo(() => {
    const chosen = lines.filter((l) => picks[l.id]?.on && Number(picks[l.id]?.qty) > 0);
    if (!chosen.length) return null;
    return {
      reason_code: reason,
      reason_text: note.trim() || null,
      lines: chosen.map((l) => ({ invoice_line_id: l.id, qty: picks[l.id]!.qty, resellable: picks[l.id]!.resellable, reason_code: reason, reason_text: note.trim() || null })),
    };
  }, [lines, picks, reason, note]);

  useEffect(() => {
    setPreview(null);
    setPreviewError(null);
    if (!body) return;
    const ctl = new AbortController();
    const id = setTimeout(() => {
      api.post<CreditNote>(`/invoices/${invoice.id}/credit-notes/preview`, body, { signal: ctl.signal, retries: 1 })
        .then(setPreview)
        .catch((e) => (e as Error).name !== "AbortError" && setPreviewError(e));
    }, 300);
    return () => {
      clearTimeout(id);
      ctl.abort();
    };
  }, [body, invoice.id]);

  const save = async () => {
    if (!body) return;
    setBusy(true);
    setError(null);
    try {
      const cn = await api.post<CreditNote>(`/invoices/${invoice.id}/credit-notes`, body, { idempotencyKey: key.for(body) });
      invalidate(qc, "/invoices", "/credit-notes", "/stock", "/home");
      toast({ message: t("return.saved_toast", { number: cn.credit_note_number, total: formatPaise(cn.total_paise) }) });
      onClose();
      nav(`/invoices/${invoice.id}`);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()} title={t("return.title", { number: invoice.invoice_number })}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>{t("common.cancel")}</Button>
          <Button onClick={() => void save()} loading={busy} disabled={!preview}>
            {preview ? t("return.confirm_total", { total: formatPaise(preview.total_paise) }) : t("return.confirm")}
          </Button>
        </>
      }>
      <div className={s.stack}>
        {lines.map((l) => {
          const p = picks[l.id]!;
          const set = (x: Partial<Pick>) => setPicks((all) => ({ ...all, [l.id]: { ...p, ...x } }));
          return (
            <div key={l.id} className={s.stack} style={{ gap: 8, borderBottom: "1px solid var(--colour-border)", paddingBottom: 12 }}>
              <Checkbox label={`${l.product_name_snapshot} · ${l.sku_snapshot} (${t("return.sold", { qty: formatQty(l.qty) })})`} checked={p.on} onChange={(on) => set({ on })} />
              {p.on && (
                <div className={s.row}>
                  <QuantityStepper label={t("return.qty")} value={p.qty} max={l.qty} onChange={(qty) => set({ qty })} />
                  <Checkbox label={t("return.resellable")} checked={p.resellable} onChange={(resellable) => set({ resellable })}
                    hint={p.resellable ? t("return.resellable_hint") : t("return.damaged_hint")} />
                </div>
              )}
            </div>
          );
        })}
        <SelectField label={t("return.reason")} value={reason} onChange={(e) => setReason(e.target.value as CreditReason)}
          options={REASONS.map((r) => ({ value: r, label: t(`enums.credit_reason.${r}`) }))} />
        <TextField label={t("return.note")} value={note} onChange={(e) => setNote(e.target.value)} />
        {preview && (
          <dl className={s.totals}>
            <dt>{t("invoice.taxable")}</dt><dd>{formatPaise(preview.taxable_paise)}</dd>
            <dt className={s.grand}>{t("return.credit_total")}</dt><dd className={s.grand}>{formatPaise(preview.total_paise)}</dd>
          </dl>
        )}
        {previewError !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(previewError)}</p></AlertCard>}
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      </div>
    </Dialog>
  );
}
