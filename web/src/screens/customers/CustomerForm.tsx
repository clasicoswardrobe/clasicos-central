import { useState } from "react";
import { api, ApiError } from "../../api/client";
import type { Customer } from "../../api/types";
import { fieldErrors, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, SegmentedControl, SelectField, TextArea, TextField } from "../../design/components";
import { t } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { parseIndianMobile, STATE_OPTIONS } from "../../lib/states";
import s from "../screens.module.css";

export interface CustomerFormValues {
  name: string;
  phone: string;
  email: string;
  address: string;
  state_code: string;
  marketing_consent: "yes" | "no" | "not_asked";
}

export function initialCustomer(c?: Customer | null): CustomerFormValues {
  return {
    name: c?.name ?? "",
    phone: c?.phone ? c.phone.replace(/^\+91/, "") : "",
    email: c?.email ?? "",
    address: c?.address ?? "",
    state_code: c?.state_code ?? "",
    marketing_consent: c?.marketing_consent ?? "not_asked",
  };
}

/**
 * Customer form (Phase 2, 5.5). A phone that already belongs to a customer is not created twice:
 * the API answers 409 with the existing id, and the form offers that customer instead.
 */
export function CustomerForm({ existing, onSaved, onUseExisting, compact, submitLabel }: { existing?: Customer | null; onSaved: (c: Customer) => void; onUseExisting?: (c: Customer) => void; compact?: boolean; submitLabel?: string }) {
  const [v, setV] = useState<CustomerFormValues>(() => initialCustomer(existing));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [duplicate, setDuplicate] = useState<Customer | null>(null);
  const set = <K extends keyof CustomerFormValues>(k: K, val: CustomerFormValues[K]) => setV((x) => ({ ...x, [k]: val }));
  const fe = fieldErrors(error);
  const phoneOk = parseIndianMobile(v.phone);
  const phoneError = v.phone && !phoneOk ? t("customer.phone_invalid") : (fe.phone ?? null);

  const submit = async () => {
    if (!phoneOk) return;
    setBusy(true);
    setError(null);
    setDuplicate(null);
    const body: Record<string, unknown> = {
      name: v.name.trim(),
      phone: phoneOk,
      state_code: v.state_code || null,
      marketing_consent: v.marketing_consent,
    };
    if (!compact || v.email) body.email = v.email.trim() || null;
    if (!compact || v.address) body.address = v.address.trim() || null;
    try {
      const c = existing
        ? await api.patch<Customer>(`/customers/${existing.id}`, body)
        : await api.post<Customer>("/customers", body);
      onSaved(c);
    } catch (e) {
      const id = e instanceof ApiError && e.code === "conflict" ? (e.details as { existing_id?: string } | undefined)?.existing_id : undefined;
      if (id) {
        try {
          setDuplicate(await api.get<Customer>(`/customers/${id}`));
        } catch {
          setError(e);
        }
      } else setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className={s.stack} onSubmit={(e) => { e.preventDefault(); void submit(); }} noValidate>
      {duplicate && (
        <AlertCard tone="info" title={t("customer.duplicate_title")}
          action={onUseExisting && <Button variant="secondary" onClick={() => onUseExisting(duplicate)}>{t("customer.use_existing")}</Button>}>
          <p>{t("customer.duplicate_body", { name: duplicate.name, phone: duplicate.phone_masked ?? "" })}</p>
        </AlertCard>
      )}
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      <div className={s.formGrid}>
        <TextField label={t("customer.name")} value={v.name} onChange={(e) => set("name", e.target.value)} required
          error={fe.name} autoComplete="off" />
        <TextField label={t("customer.phone")} prefix="+91" inputMode="tel" value={v.phone} onChange={(e) => set("phone", e.target.value)}
          required error={phoneError} hint={t("customer.phone_hint")} autoComplete="off" />
        <SelectField label={t("customer.state")} value={v.state_code} onChange={(e) => set("state_code", e.target.value)}
          options={STATE_OPTIONS} placeholder={t("common.not_set")} hint={t("customer.state_hint")} error={fe.state_code} />
        {!compact && (
          <>
            <TextField label={t("customer.email")} type="email" value={v.email} onChange={(e) => set("email", e.target.value)} error={fe.email} />
            <TextArea className={s.full} label={t("customer.address")} value={v.address} onChange={(e) => set("address", e.target.value)} error={fe.address} />
          </>
        )}
        <div className={s.full}>
          <SegmentedControl label={t("customer.consent")} hideLabel={false} value={v.marketing_consent}
            onChange={(c) => set("marketing_consent", c)}
            options={[{ value: "yes", label: t("enums.consent.yes") }, { value: "no", label: t("enums.consent.no") }, { value: "not_asked", label: t("enums.consent.not_asked") }]} />
          {existing?.marketing_consent_at && (
            <p className={s.muted}>{t("customer.consent_on", { date: formatDate(existing.marketing_consent_at) })}</p>
          )}
        </div>
      </div>
      <div className={s.actions}>
        <Button type="submit" loading={busy} disabled={!v.name.trim() || !phoneOk}>
          {submitLabel ?? (existing ? t("common.save") : t("customer.create"))}
        </Button>
      </div>
    </form>
  );
}
