import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type ApiError } from "../../api/client";
import type { CostChoice, CostMethod, SeveralChoices } from "../../api/types";
import { useToday } from "../../app/hooks";
import { ErrorPanel, fieldErrors, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, DateField, Dialog, MoneyField, RadioGroup, SkeletonList, TextField } from "../../design/components";
import { t, tn } from "../../i18n";
import { presetRange } from "../../lib/dates";
import { useSubmissionKey } from "../../lib/idempotency";
import { costsChanged } from "./labels";
import s from "../screens.module.css";

const SHOWN = ["unit_cost_paise", "start_date", "reason"]; // problems with these are said under the field

export type MethodTarget =
  | { kind: "product"; id: string; name: string }
  | { kind: "sku"; id: string; name: string }
  | { kind: "several"; ids: string[] };

/**
 * Set or change a cost method (design note K-3): for a product, one SKU, or several products at once. With
 * `existing`, that method is replaced and a reason is needed; both stay in the history.
 */
export function MethodDialog({ target, existing, first, averageOn, onClose, onSaved }: {
  target: MethodTarget;
  existing?: CostChoice;
  /** No method yet: the start date shows the start of the financial year (P-4). */
  first: boolean;
  averageOn: boolean;
  onClose: () => void;
  /** With the message to show: in the fill step when it opens, else as a toast. */
  onSaved: (productIds: string[], message: string) => void;
}) {
  const qc = useQueryClient();
  const today = useToday();
  const key = useSubmissionKey();
  const several = target.kind === "several";
  const [method, setMethod] = useState<CostMethod | null>(existing?.method ?? null);
  const [cost, setCost] = useState<number | null>(existing?.unit_cost_paise ?? null);
  const [from, setFrom] = useState(existing?.start_date ?? (first ? presetRange("this_fy", today).from : today));
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const ids = several ? target.ids : [];
  const split = useQuery<SeveralChoices, ApiError>({
    queryKey: ["/sku-costs/several/preview", ids],
    queryFn: ({ signal }) => api.post<SeveralChoices>("/sku-costs/several/preview", { product_ids: ids }, { signal, retries: 1 }),
    enabled: several,
    staleTime: 0,
  });
  const fe = fieldErrors(error);
  const count = several ? split.data?.product_ids.length ?? 0 : 1;
  const valid = method !== null && !!from && (method !== "entered" || (cost !== null && cost > 0)) && (!existing || reason.trim().length >= 3) && count > 0;
  const name = several ? "" : target.name;

  const save = async () => {
    setBusy(true);
    setError(null);
    const choice = { start_date: from, method, ...(method === "entered" ? { unit_cost_paise: cost } : {}) };
    const [path, body] = existing
      ? [`/sku-costs/${existing.id}/replace`, { ...choice, reason: reason.trim() }]
      : several
        ? ["/sku-costs/several", { ...choice, product_ids: ids }]
        : ["/sku-costs", { ...choice, [target.kind === "sku" ? "variant_id" : "product_id"]: target.id }];
    try {
      const r = await api.post<SeveralChoices | CostChoice>(path, body, { idempotencyKey: key.for(body) });
      const done = "product_ids" in r ? r.product_ids : [r.product_id];
      costsChanged(qc);
      onSaved(done, several ? tn("costs.saved_several_toast", done.length) : t("costs.saved_toast", { target: name }));
    } catch (e) {
      setError(e);
      if (several) void split.refetch();
    } finally {
      setBusy(false);
    }
  };

  const options: { value: CostMethod; label: string; disabled?: boolean }[] = [
    { value: "latest_batch", label: t("costs.latest_batch_label") },
    { value: "average_batch", label: averageOn ? t("costs.average_label") : t("costs.average_waiting"), disabled: !averageOn },
    ...(several ? [] : [{ value: "entered" as const, label: t("costs.entered_label") }]),
    ...(target.kind === "sku" ? [{ value: "follow_product" as const, label: t("costs.follow_label") }] : []),
  ];
  const left = split.data?.left_alone ?? [];
  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()} description={t("costs.set_body")}
      title={several ? tn("costs.set_title_several", ids.length) : t(existing ? "costs.change_title" : "costs.set_title", { target: name })}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>{t("common.cancel")}</Button>
          <Button onClick={() => void save()} loading={busy} disabled={!valid}>{several && split.data ? tn("costs.save_several", count) : t("costs.save_method")}</Button>
        </>
      }>
      <div className={s.stack}>
        {several && split.isPending && <SkeletonList rows={1} label={t("common.loading")} />}
        {several && split.isError && <ErrorPanel error={split.error} retry={() => void split.refetch()} />}
        {left.length > 0 && (
          <AlertCard tone="info"><p>{tn("costs.left_alone", left.length, { names: left.map((p) => p.name).join(t("common.list_sep")) })}</p></AlertCard>
        )}
        <RadioGroup<CostMethod> label={t("costs.method")} value={method} onChange={setMethod} options={options} />
        {method === "entered" && (
          <MoneyField label={t("costs.unit_cost")} required value={cost} onChange={setCost} hint={t("costs.unit_cost_hint")} error={fe.unit_cost_paise} />
        )}
        <DateField label={t("costs.start_date")} required value={from} max={today} onChange={(e) => setFrom(e.target.value)} hint={t("costs.start_date_hint")} error={fe.start_date} />
        {existing && (
          <TextField label={t("costs.reason")} required value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} hint={t("costs.reason_hint")} error={fe.reason} />
        )}
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error, SHOWN)}</p></AlertCard>}
      </div>
    </Dialog>
  );
}
