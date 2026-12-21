import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { api, upload } from "../../api/client";
import type { Channel, Expense, ExpenseCategory, Page as P, Scope } from "../../api/types";
import { useLocations, useToday } from "../../app/hooks";
import { PageSkeleton } from "../../app/Layout";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, fieldErrors, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, Card, DateField, FileUpload, MoneyField, SelectField, TextArea, TextField, useToast } from "../../design/components";
import { t } from "../../i18n";
import { useSubmissionKey } from "../../lib/idempotency";
import { formatPaise } from "../../lib/money";
import s from "../screens.module.css";

const SCOPES: Scope[] = ["business", "store", "channel"];
const CHANNELS: Channel[] = ["store", "shopify", "meesho", "amazon", "myntra", "online_other"];

/** New or edit expense, with a bill photo or PDF (Phase 2, 5.13). */
export default function ExpenseFormScreen() {
  const { id } = useParams();
  const existing = useItem<Expense>(id ? `/expenses/${id}` : null);
  if (id && existing.isPending) return <PageSkeleton />;
  if (id && existing.isError) return <ErrorPanel error={existing.error} retry={() => void existing.refetch()} />;
  return <ExpenseForm key={id ?? "new"} existing={id ? existing.data : undefined} />;
}

function ExpenseForm({ existing }: { existing?: Expense }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const today = useToday();
  const key = useSubmissionKey();
  const cats = useItem<P<ExpenseCategory>>("/expense-categories");
  const locs = useLocations();
  const [category, setCategory] = useState(existing?.category_id ?? "");
  const [date, setDate] = useState(existing?.expense_date ?? today);
  const [amount, setAmount] = useState<number | null>(existing?.amount_paise ?? null);
  const [gst, setGst] = useState<number | null>(existing?.gst_paise ?? 0);
  const [scope, setScope] = useState<Scope | "">(existing?.scope ?? "");
  const [channel, setChannel] = useState<Channel | "">(existing?.channel ?? "");
  const [location, setLocation] = useState(existing?.location_id ?? "");
  const [vendor, setVendor] = useState(existing?.vendor_name ?? "");
  const [notes, setNotes] = useState(existing?.notes ?? "");
  const [reason, setReason] = useState("");
  const [saved, setSaved] = useState<Expense | null>(existing ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const cat = cats.data?.items.find((c) => c.id === category);
  // Scope and channel default from the category until the owner changes them.
  useEffect(() => {
    if (cat && !existing) {
      setScope(cat.scope);
      setChannel(cat.channel ?? "");
    }
  }, [cat, existing]);
  const fe = fieldErrors(error);
  const olderMonth = !!existing && existing.expense_date < today.slice(0, 8) + "01";
  const amountChanged = !!existing && (amount !== existing.amount_paise || (gst ?? 0) !== existing.gst_paise);
  const valid = category && date && amount && amount > 0 && (scope !== "channel" || channel) && (scope !== "store" || location) && (!olderMonth || !amountChanged || reason.trim());

  const save = async () => {
    const body = {
      category_id: category, expense_date: date, amount_paise: amount, gst_paise: gst ?? 0,
      scope: scope || undefined, channel: scope === "channel" ? channel || null : null, location_id: scope === "store" ? location || null : null,
      vendor_name: vendor.trim() || null, notes: notes.trim() || null,
    };
    setBusy(true);
    setError(null);
    try {
      const e = existing
        ? await api.patch<Expense>(`/expenses/${existing.id}`, { ...body, ...(reason.trim() ? { reason: reason.trim() } : {}) })
        : await api.post<Expense>("/expenses", body, { idempotencyKey: key.for(body) });
      invalidate(qc, "/expenses");
      setSaved(e);
      toast({ message: existing ? t("expense.updated_toast") : t("expense.saved_toast") });
      if (!existing) nav(`/expenses/${e.id}`, { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Page title={existing ? t("expense.edit") : t("expense.new")} back="/expenses">
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      <Card>
        <div className={s.formGrid}>
          <SelectField label={t("expense.category")} required value={category} onChange={(e) => setCategory(e.target.value)} placeholder={t("common.choose")} error={fe.category_id}
            options={(cats.data?.items ?? []).filter((c) => c.active || c.id === category).map((c) => ({ value: c.id, label: `${c.name}${c.type === "income" ? ` (${t("expense.income")})` : ""}` }))} />
          <DateField label={t("expense.date")} required value={date} max={today} onChange={(e) => setDate(e.target.value)} error={fe.expense_date} />
          <MoneyField label={t("expense.amount")} required value={amount} onChange={setAmount} hint={t("expense.amount_hint")} error={fe.amount_paise} />
          <MoneyField label={t("expense.gst")} value={gst} onChange={setGst} error={fe.gst_paise} />
          <SelectField label={t("expense.scope")} value={scope} onChange={(e) => setScope(e.target.value as Scope)} options={SCOPES.map((x) => ({ value: x, label: t(`enums.scope.${x}`) }))} />
          {scope === "channel" && (
            <SelectField label={t("expense.channel")} required value={channel} onChange={(e) => setChannel(e.target.value as Channel)} placeholder={t("common.choose")} error={fe.channel}
              options={CHANNELS.map((c) => ({ value: c, label: t(`enums.channel.${c}`) }))} />
          )}
          {scope === "store" && (
            <SelectField label={t("expense.location")} required value={location} onChange={(e) => setLocation(e.target.value)} placeholder={t("common.choose")} error={fe.location_id}
              options={(locs.data?.items ?? []).map((l) => ({ value: l.id, label: `${l.name} (${l.code})` }))} />
          )}
          <TextField label={t("expense.vendor")} value={vendor} onChange={(e) => setVendor(e.target.value)} />
          <TextArea className={s.full} label={t("expense.notes")} value={notes} onChange={(e) => setNotes(e.target.value)} />
          {olderMonth && amountChanged && (
            <TextArea className={s.full} label={t("expense.change_reason")} required value={reason} onChange={(e) => setReason(e.target.value)} hint={t("expense.change_reason_hint")} />
          )}
        </div>
        <p><strong>{t("expense.total_line", { amount: formatPaise((amount ?? 0) + (gst ?? 0)) })}</strong></p>
      </Card>
      <div className={s.actions}>
        <Button size="lg" onClick={() => void save()} loading={busy} disabled={!valid}>{existing ? t("common.save_changes") : t("expense.save")}</Button>
      </div>
      {saved && (
        <Card title={t("expense.bill")}>
          <FileUpload label={t("expense.attach_bill")} hint={t("expense.bill_hint")}
            current={saved.bill_attachment_id ? <a href={`/api/v1/attachments/${saved.bill_attachment_id}`}>{t("expense.download_bill")}</a> : undefined}
            upload={async (file, onProgress) => {
              const form = new FormData();
              form.append("file", file);
              const att = await upload<{ id: string }>(`/expenses/${saved.id}/attachments`, form, onProgress);
              setSaved({ ...saved, bill_attachment_id: att.id });
              invalidate(qc, "/expenses");
            }} />
        </Card>
      )}
      {!saved && <p className={s.muted}>{t("expense.bill_after_save")}</p>}
    </Page>
  );
}
