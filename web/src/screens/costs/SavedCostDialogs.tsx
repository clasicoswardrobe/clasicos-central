import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, ApiError } from "../../api/client";
import type { ChangePreview, CostedSale, FillPreview } from "../../api/types";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, DataView, Dialog, SkeletonList, StatusChip, TextField, useToast, type Column } from "../../design/components";
import { t, tn } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { useSubmissionKey } from "../../lib/idempotency";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import { costsChanged, orderOf, stillWithoutLines, useChangePreview, useFillPreview, type CostScope } from "./labels";
import s from "../screens.module.css";

const SHOWN = ["reason"];
const COMMON: Column<CostedSale>[] = [
  { key: "order", header: t("costs.order"), cell: (r) => <span className={s.mono}>{orderOf(r.source_ref)}</span> },
  { key: "date", header: t("costs.date"), cell: (r) => formatDate(r.sale_date) },
  { key: "sku", header: t("costs.sku"), cell: (r) => <span className={s.mono}>{r.sku ?? "—"}</span> },
  { key: "qty", header: t("costs.qty"), align: "right", cell: (r) => <span className="num">{formatQty(r.qty)}</span> },
];
const meta = (r: CostedSale) => [formatDate(r.sale_date), r.sku, t("ledger.qty_n", { qty: formatQty(r.qty) })].filter(Boolean).join(" · ");
const newCost = (r: CostedSale) => (r.cost_paise === null ? <StatusChip tone="warning">{t("costs.without_cost")}</StatusChip> : <span className="num">{formatPaise(r.cost_paise)}</span>);

/** The figures are saved only as shown: a 409 means they changed, so the new ones are read and shown (K-4, K-5). */
function useSave(path: string, refetch: () => Promise<unknown>) {
  const qc = useQueryClient();
  const key = useSubmissionKey();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [changed, setChanged] = useState(false);
  const save = async (body: unknown): Promise<boolean> => {
    setBusy(true);
    setError(null);
    setChanged(false);
    try {
      await api.post(path, body, { idempotencyKey: key.for(body) });
      costsChanged(qc);
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.code === "conflict") {
        await refetch();
        setChanged(true);
      } else setError(e);
      return false;
    } finally {
      setBusy(false);
    }
  };
  const messages = (
    <>
      {changed && <AlertCard tone="warning" role="alert"><p>{t("costs.figures_changed")}</p></AlertCard>}
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error, SHOWN)}</p></AlertCard>}
    </>
  );
  return { save, busy, messages };
}

function FirstShown({ p }: { p: FillPreview | ChangePreview }) {
  return p.sales > p.items.length ? <p className={s.muted}>{t("costs.first_shown", { count: p.items.length })}</p> : null;
}

/** Give a cost to sales that have none, after seeing them and the total (K-4). */
export function FillDialog({ scope, saved, onClose }: { scope: CostScope; saved?: string; onClose: () => void }) {
  const toast = useToast();
  const q = useFillPreview(scope);
  const { save, busy, messages } = useSave("/sku-costs/fill", q.refetch);
  const p = q.data;
  const go = async () => {
    if (!p || !(await save({ ...scope, expected_sales: p.sales, expected_cost_paise: p.cost_paise }))) return;
    toast({ message: tn("costs.filled_toast", p.sales, { total: formatPaise(p.cost_paise) }) });
    onClose();
  };
  return (
    <Dialog open wide onOpenChange={(o) => !o && !busy && onClose()} title={t("costs.fill_title")}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>{t("costs.not_now")}</Button>
          <Button onClick={() => void go()} loading={busy} disabled={!p?.sales}>{t("costs.fill")}</Button>
        </>
      }>
      <div className={s.stack}>
        {saved && <AlertCard tone="success" role="status"><p>{saved}</p></AlertCard>}
        {messages}
        {q.isPending ? <SkeletonList rows={3} label={t("common.loading")} /> : q.isError ? <ErrorPanel error={q.error} retry={() => void q.refetch()} /> : (
          <>
            <p><strong>{q.data.sales ? tn("costs.fill_summary", q.data.sales, { total: formatPaise(q.data.cost_paise) }) : t("costs.fill_none")}</strong></p>
            {q.data.sales > 0 && (
              <DataView label={t("costs.fill_title")} rows={q.data.items} rowKey={(r) => r.ledger_row_id}
                columns={[...COMMON, { key: "cost", header: t("costs.cost"), align: "right", cell: newCost }]}
                card={(r) => ({ title: orderOf(r.source_ref), meta: meta(r), side: newCost(r) })} />
            )}
            <FirstShown p={q.data} />
            {q.data.still_without_cost > 0 && (
              <AlertCard tone="info" title={tn("costs.still_title", q.data.still_without_cost)}>
                {stillWithoutLines(q.data.still_without_cost_by_reason).map((l) => <p key={l}>{l}</p>)}
              </AlertCard>
            )}
          </>
        )}
      </div>
    </Dialog>
  );
}

/** Saved costs that differ from the current method: old and new, changed only with a reason (K-5, C-14). */
export function ReviewDialog({ productId, onClose }: { productId: string; onClose: () => void }) {
  const toast = useToast();
  const q = useChangePreview(productId);
  const { save, busy, messages } = useSave("/sku-costs/change", q.refetch);
  const [reason, setReason] = useState("");
  const p = q.data;
  const go = async () => {
    if (!p || !(await save({ product_id: productId, expected_sales: p.sales, expected_new_cost_paise: p.new_cost_paise, reason: reason.trim() }))) return;
    toast({ message: tn("costs.changed_toast", p.sales) });
    onClose();
  };
  type Row = ChangePreview["items"][number];
  const oldCost = (r: Row) => <span className="num">{formatPaise(r.old_cost_paise)}</span>;
  const columns: Column<Row>[] = [
    ...(COMMON as Column<Row>[]),
    { key: "old", header: t("costs.saved_cost"), align: "right", cell: oldCost },
    { key: "new", header: t("costs.new_cost"), align: "right", cell: newCost },
  ];
  return (
    <Dialog open wide onOpenChange={(o) => !o && !busy && onClose()} title={t("costs.review_title")}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>{t("costs.keep")}</Button>
          <Button onClick={() => void go()} loading={busy} disabled={!p?.sales || reason.trim().length < 3}>{t("costs.save_new")}</Button>
        </>
      }>
      <div className={s.stack}>
        {messages}
        {q.isPending ? <SkeletonList rows={3} label={t("common.loading")} /> : q.isError ? <ErrorPanel error={q.error} retry={() => void q.refetch()} /> : q.data.sales === 0 ? <p>{t("costs.review_none")}</p> : (
          <>
            <p><strong>{tn("costs.review_summary", q.data.sales, { old: formatPaise(q.data.old_cost_paise), new: formatPaise(q.data.new_cost_paise) })}</strong></p>
            {q.data.left_without_cost > 0 && <AlertCard tone="warning"><p>{tn("costs.review_left", q.data.left_without_cost)}</p></AlertCard>}
            <DataView label={t("costs.review_title")} rows={q.data.items} rowKey={(r) => r.ledger_row_id} columns={columns}
              card={(r) => ({ title: orderOf(r.source_ref), meta: <>{meta(r)} · {t("costs.saved_cost")} {oldCost(r)}</>, side: newCost(r) })} />
            <FirstShown p={q.data} />
            <TextField label={t("costs.reason")} required value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} hint={t("costs.reason_hint")} />
          </>
        )}
      </div>
    </Dialog>
  );
}
