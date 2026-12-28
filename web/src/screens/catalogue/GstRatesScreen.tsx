import { useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { Category, GstResolved, GstRule, Page as P, SearchResult } from "../../api/types";
import { useToday } from "../../app/hooks";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, fieldErrors, saveErrorMessage } from "../../app/states";
import {
  AlertCard, Button, Card, Checkbox, ComboBox, ConfirmDialog, DataView, DateField, Dialog, EmptyState, MoneyField, NumberField,
  RadioGroup, SegmentedControl, SelectField, SkeletonList, StatusChip, TextField, type ComboOption, type Column,
} from "../../design/components";
import { t, tEnum } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { basisText, rateText } from "../ledger/labels";
import s from "../screens.module.css";

type State = "in_force" | "upcoming" | "replaced";

/** Which rule is in force today for each category or HSN code; later ones are upcoming, earlier ones replaced. */
function withState(rules: GstRule[], today: string): (GstRule & { state: State })[] {
  const current = new Map<string, string>();
  for (const r of rules) {
    const k = r.category_id ?? `hsn:${r.hsn_prefix}`;
    if (r.effective_from <= today && (current.get(k) ?? "") < r.effective_from) current.set(k, r.effective_from);
  }
  return rules.map((r) => {
    const k = r.category_id ?? `hsn:${r.hsn_prefix}`;
    const state: State = r.effective_from > today ? "upcoming" : r.effective_from === current.get(k) ? "in_force" : "replaced";
    return { ...r, state };
  });
}

/**
 * GST rate rules (design note S-1). A rule is never edited: a new rule from a new date replaces it, so sales before
 * that date keep their rate. Owner only.
 */
export default function GstRatesScreen() {
  const today = useToday();
  const list = useItem<P<GstRule>>("/gst-rates");
  const cats = useItem<P<Category>>("/categories", { limit: 200 });
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<GstRule | null>(null);
  const names = useMemo(() => new Map((cats.data?.items ?? []).map((c) => [c.id, c.name])), [cats.data]);
  const target = (r: GstRule) => (r.category_id ? names.get(r.category_id) ?? r.category_code ?? "—" : t("gst.hsn_target", { hsn: r.hsn_prefix ?? "" }));
  const rows = useMemo(() => withState(list.data?.items ?? [], today), [list.data, today]);
  const chip = (st: State) => <StatusChip tone={st === "in_force" ? "success" : st === "upcoming" ? "info" : "neutral"}>{t(`gst.state_${st}`)}</StatusChip>;
  const remove = (r: GstRule) => (r.used_by_invoice_lines ? null : (
    <Button variant="text" size="sm" icon={<Trash2 size={18} aria-hidden="true" />} aria-label={t("gst.remove_label", { target: target(r) })} onClick={() => setRemoving(r)} />
  ));
  const columns: Column<GstRule & { state: State }>[] = [
    { key: "target", header: t("gst.applies_to"), cell: (r) => target(r) },
    { key: "rate", header: t("gst.rate"), cell: (r) => <span className={r.state === "replaced" ? s.muted : undefined}>{rateText(r)}</span> },
    { key: "basis", header: t("gst.limit_on"), cell: (r) => basisText(r), from: "lg" },
    { key: "from", header: t("gst.starts"), cell: (r) => formatDate(r.effective_from) },
    { key: "state", header: t("gst.status"), cell: (r) => chip(r.state) },
    { key: "remove", header: <span className="visually-hidden">{t("gst.remove")}</span>, cell: (r) => remove(r) },
  ];
  return (
    <Page title={t("gst.title")} back="/more" subtitle={t("gst.subtitle")}
      actions={<Button icon={<Plus size={18} aria-hidden="true" />} onClick={() => setAdding(true)}>{t("gst.add")}</Button>}>
      {list.isPending ? <SkeletonList label={t("common.loading")} /> : list.isError ? <ErrorPanel error={list.error} retry={() => void list.refetch()} /> : rows.length === 0 ? (
        <EmptyState title={t("gst.none")} action={<Button onClick={() => setAdding(true)}>{t("gst.add")}</Button>}>{t("gst.none_body")}</EmptyState>
      ) : (
        <DataView label={t("gst.title")} rows={rows} rowKey={(r) => r.id} columns={columns}
          card={(r) => ({ title: `${target(r)} · ${rateText(r)}`, meta: [t("gst.from_date", { date: formatDate(r.effective_from) }), r.threshold_paise ? basisText(r) : null].filter(Boolean).join(" · "),
            side: <div className={s.row}>{chip(r.state)}{remove(r)}</div> })} />
      )}
      <CheckPrice />
      {adding && <AddRuleDialog categories={cats.data?.items ?? []} today={today} onClose={() => setAdding(false)} />}
      {removing && <RemoveRuleDialog rule={removing} target={target(removing)} onClose={() => setRemoving(null)} />}
    </Page>
  );
}

function AddRuleDialog({ categories, today, onClose }: { categories: Category[]; today: string; onClose: () => void }) {
  const qc = useQueryClient();
  const [by, setBy] = useState<"category" | "hsn">("category");
  const [category, setCategory] = useState("");
  const [hsn, setHsn] = useState("");
  const [kind, setKind] = useState<"split" | "flat">("split");
  const [below, setBelow] = useState("5");
  const [above, setAbove] = useState("18");
  const [limit, setLimit] = useState<number | null>(250000);
  const [basis, setBasis] = useState<"taxable_value" | "price_incl_gst" | null>(null);
  const [afterDiscount, setAfterDiscount] = useState(true);
  const [from, setFrom] = useState(today);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const fe = fieldErrors(error);
  const split = kind === "split";
  const valid = (by === "category" ? !!category : /^(\d{2}|\d{4}|\d{6}|\d{8})$/.test(hsn)) && below !== "" && !!from
    && (!split || (above !== "" && !!limit && basis !== null));

  const save = async () => {
    setBusy(true);
    setError(null);
    const body = {
      category_id: by === "category" ? category : null,
      hsn_prefix: by === "hsn" ? hsn : null,
      rate_below: below,
      rate_above: split ? above : null,
      threshold_paise: split ? limit : null,
      threshold_basis: split ? basis : null,
      threshold_after_discount: split ? afterDiscount : null,
      effective_from: from,
      notes: notes.trim() || null,
    };
    try {
      await api.post("/gst-rates", body);
      invalidate(qc, "/gst-rates");
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()} title={t("gst.add")} description={t("gst.add_body")}
      actions={<><Button variant="secondary" onClick={onClose} disabled={busy}>{t("common.cancel")}</Button><Button onClick={() => void save()} loading={busy} disabled={!valid}>{t("gst.save")}</Button></>}>
      <div className={s.stack}>
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
        <SegmentedControl label={t("gst.applies_to")} hideLabel={false} value={by} onChange={setBy}
          options={[{ value: "category", label: t("gst.by_category") }, { value: "hsn", label: t("gst.by_hsn") }]} />
        {by === "category" ? (
          <SelectField label={t("gst.category")} required value={category} onChange={(e) => setCategory(e.target.value)} placeholder={t("common.choose")}
            options={categories.map((c) => ({ value: c.id, label: c.name }))} error={fe.category_id} />
        ) : (
          <TextField label={t("gst.hsn")} required inputMode="numeric" value={hsn} onChange={(e) => setHsn(e.target.value.replace(/\D/g, "").slice(0, 8))}
            hint={t("gst.hsn_hint")} error={fe.hsn_prefix} />
        )}
        <SegmentedControl label={t("gst.kind")} hideLabel={false} value={kind} onChange={setKind}
          options={[{ value: "split", label: t("gst.kind_split") }, { value: "flat", label: t("gst.kind_flat") }]} />
        <div className={s.formGrid}>
          <NumberField label={split ? t("gst.rate_up_to") : t("gst.rate")} unit="%" decimals={2} required value={below} onChange={setBelow} error={fe.rate_below} />
          {split && <NumberField label={t("gst.rate_above")} unit="%" decimals={2} required value={above} onChange={setAbove} error={fe.rate_above} />}
          {split && <MoneyField label={t("gst.limit")} required value={limit} onChange={setLimit} hint={t("gst.limit_hint")} error={fe.threshold_paise} />}
        </div>
        {split && (
          <>
            <RadioGroup label={t("gst.limit_on")} value={basis} onChange={setBasis}
              options={[{ value: "taxable_value", label: t("enums.threshold_basis.taxable_value") }, { value: "price_incl_gst", label: t("enums.threshold_basis.price_incl_gst") }]} />
            <Checkbox label={t("gst.after_discount_label")} checked={afterDiscount} onChange={setAfterDiscount} hint={t("gst.after_discount_hint")} />
          </>
        )}
        <DateField label={t("gst.starts")} required value={from} onChange={(e) => setFrom(e.target.value)} hint={t("gst.starts_hint")} error={fe.effective_from} />
        <TextField label={t("gst.notes")} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={500} />
      </div>
    </Dialog>
  );
}

function RemoveRuleDialog({ rule, target, onClose }: { rule: GstRule; target: string; onClose: () => void }) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.del(`/gst-rates/${rule.id}`);
      invalidate(qc, "/gst-rates");
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <ConfirmDialog open onOpenChange={(o) => !o && onClose()} title={t("gst.remove_title")} tone="danger" busy={busy} confirmLabel={t("gst.remove")}
      onConfirm={() => void go()} description={t("gst.remove_body", { target, rate: rateText(rule), date: formatDate(rule.effective_from) })}>
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
    </ConfirmDialog>
  );
}

/** Pick a product and a price, and see the rate it would get today (for checking a rule with the CA). */
function CheckPrice() {
  const [variant, setVariant] = useState<{ id: string; label: string; price: number } | null>(null);
  const [price, setPrice] = useState<number | null>(null);
  const shown = price ?? variant?.price ?? null;
  const res = useItem<GstResolved>(variant ? "/gst-rates/resolve" : null, { variant_id: variant?.id, unit_price_paise: shown ?? undefined });
  const search = useCallback(async (q: string): Promise<ComboOption<{ id: string; label: string; price: number }>[]> => {
    const r = await api.get<SearchResult>("/search", { q, types: "variants", limit: 8 });
    return (r.variants ?? []).map((v) => ({ key: v.id, label: `${v.product_name} · ${v.sku}`, meta: formatPaise(v.selling_price_paise),
      value: { id: v.id, label: `${v.product_name} · ${v.sku}`, price: v.selling_price_paise } }));
  }, []);
  return (
    <Card title={t("gst.check_title")}>
      <p className={s.muted}>{t("gst.check_body")}</p>
      <div className={s.formGrid}>
        <ComboBox label={t("gst.check_product")} placeholder={t("invoice.search_placeholder")} search={search} clearOnSelect={false}
          onSelect={(v) => { setVariant(v); setPrice(null); }} />
        <MoneyField label={t("gst.check_price")} value={shown} onChange={setPrice} disabled={!variant} hint={t("gst.check_price_hint")} />
      </div>
      {variant && res.data && (
        <AlertCard tone={res.data.gst_rate === null ? "warning" : "info"} role="status">
          <p>{res.data.gst_rate === null ? t("gst.check_none") : t("gst.check_result", {
            rate: `${Number(res.data.gst_rate)}%`, product: variant.label, price: formatPaise(res.data.unit_price_paise), source: tEnum("gst_source", res.data.source),
          })}</p>
          {res.data.test_value_paise !== null && <p className={s.muted}>{t("gst.check_tested", { value: formatPaise(res.data.test_value_paise) })}</p>}
        </AlertCard>
      )}
      {res.isError && <ErrorPanel error={res.error} />}
    </Card>
  );
}
