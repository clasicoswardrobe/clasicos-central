import { useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { api, upload } from "../../api/client";
import type { Page as P, Purchase, PurchaseDraft, PurchasePaymentMode, ReorderLine, SearchResult, Supplier } from "../../api/types";
import { useDeviceLocation, useLocations, useToday } from "../../app/hooks";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { fieldErrors, saveErrorMessage } from "../../app/states";
import { isWide, useBreakpoint } from "../../design/useBreakpoint";
import {
  AlertCard,
  Button,
  Card,
  ComboBox,
  DateField,
  FileUpload,
  FormSection,
  MoneyField,
  NumberField,
  SegmentedControl,
  SelectField,
  TextArea,
  TextField,
  Toggle,
  useToast,
  type ComboOption,
} from "../../design/components";
import { t } from "../../i18n";
import { formatDateTime } from "../../lib/dates";
import { deleteDraft, loadDraft, saveDraft } from "../../lib/drafts";
import { useSubmissionKey } from "../../lib/idempotency";
import { formatPaise } from "../../lib/money";
import s from "../screens.module.css";
import { modeOptions } from "./payment";

interface Line {
  variant_id: string;
  sku: string;
  name: string;
  qty: string;
  price: number | null;
  gst: string;
}
interface Draft {
  supplier: string;
  location: string;
  bill: string;
  date: string;
  transport: number | null;
  other: number | null;
  gstTotal: number | null;
  notes: string;
  lines: Line[];
  /** Supplier payment: paid now (mode, date) or later (due date). */
  pay: "paid" | "unpaid";
  mode: PurchasePaymentMode | "";
  paidOn: string;
  due: string;
}

/** Landed cost per unit, the way the server spreads transport and other charges: by line value. */
export function landedEach(lines: Line[], extra: number): Map<string, number | null> {
  const value = (l: Line) => (l.price ?? 0) * Number(l.qty || 0);
  const total = lines.reduce((a, l) => a + value(l), 0);
  return new Map(
    lines.map((l) => {
      const q = Number(l.qty || 0);
      if (!q || l.price === null) return [l.variant_id, null];
      const share = total ? (extra * value(l)) / total : 0;
      return [l.variant_id, Math.round(l.price + share / q)];
    }),
  );
}

/**
 * Purchase entry (Phase 2, 5.9). Full entry on a desktop or tablet; on a phone the same form is a
 * simple receive flow (item, quantity, price), with the bill extras under "More details".
 */
export default function PurchaseNewScreen() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const wide = isWide(useBreakpoint());
  const today = useToday();
  const [deviceLoc] = useDeviceLocation();
  const locs = useLocations();
  const suppliers = useItem<P<Supplier>>("/suppliers");
  const key = useSubmissionKey();
  const empty: Draft = { supplier: "", location: "", bill: "", date: today, transport: null, other: null, gstTotal: null, notes: "", lines: [],
    pay: "paid", mode: "", paidOn: "", due: "" };
  const [params, setParams] = useSearchParams();
  const [draftId, setDraftId] = useState<string | null>(params.get("draft"));
  const [draftSavedAt, setDraftSavedAt] = useState<string | null>(null);
  const [draftBusy, setDraftBusy] = useState(false);
  const [billFile, setBillFile] = useState<File | null>(null);
  const [fromReorder, setFromReorder] = useState(false);
  const [d, setD] = useState<Draft>(empty);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [ready, setReady] = useState(false);
  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((x) => ({ ...x, [k]: v }));
  const setLines = (lines: Line[]) => setD((x) => ({ ...x, lines }));
  const location = d.location || deviceLoc || "";

  // A server draft (?draft=id) is loaded from the server; otherwise this device's autosave, if any.
  // Older autosaves have no payment fields, so they are laid over the empty form.
  const localName = draftId ? `server-${draftId}` : "new";
  useEffect(() => {
    const id = params.get("draft");
    const reorder = params.get("reorder");
    const at = params.get("location") ?? "";
    const from = params.get("supplier") ?? "";
    // From Stock: "Reorder" pre-fills the items from their last purchase; "Receive stock" picks the location.
    const fromStock = reorder
      ? api.get<{ items: ReorderLine[] }>("/purchases/reorder-lines", { variant_ids: reorder.split(",").filter(Boolean), location_id: at || undefined })
          .then(({ items }) => {
            const sups = [...new Set(items.map((x) => x.last_supplier_id).filter(Boolean))];
            setFromReorder(true);
            return { ...empty, location: at, supplier: sups.length === 1 ? (sups[0] as string) : "",
              lines: items.map((x) => ({ variant_id: x.variant_id, sku: x.sku, name: x.product_name, qty: String(Number(x.suggested_qty)),
                price: x.last_unit_price_paise, gst: x.last_gst_rate ? String(Number(x.last_gst_rate)) : "5" })) };
          })
      : null;
    const load = id
      ? api.get<PurchaseDraft>(`/purchase-drafts/${id}`).then((r) => {
          setDraftSavedAt(r.updated_at);
          return { ...empty, ...(r.data as Partial<Draft>) };
        })
      : fromStock ?? (from
        // From Suppliers → New purchase: a fresh bill for that supplier (the device's autosave is left alone).
        ? Promise.resolve({ ...empty, supplier: from, location: at })
        : loadDraft<Draft>("purchase", "new").then((r) => (r ? { ...empty, ...r.data } : at ? { ...empty, location: at } : null)));
    void load.then((x) => x && setD(x)).catch(() => setDraftId(null)).finally(() => setReady(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once, when the form opens
  }, []);
  useEffect(() => {
    if (!ready) return;
    const id = setTimeout(() => void (d.lines.length || d.bill ? saveDraft("purchase", localName, d) : deleteDraft("purchase", localName)), 500);
    return () => clearTimeout(id);
  }, [d, ready, localName]);

  const search = useCallback(async (q: string): Promise<ComboOption<Line>[]> => {
    const r = await api.get<SearchResult>("/search", { q, types: "variants", limit: 8 });
    return (r.variants ?? []).map((v) => ({ key: v.id, label: `${v.product_name} · ${v.sku}`, value: { variant_id: v.id, sku: v.sku, name: v.product_name, qty: "1", price: null, gst: "5" } }));
  }, []);
  const landed = useMemo(() => landedEach(d.lines, (d.transport ?? 0) + (d.other ?? 0)), [d.lines, d.transport, d.other]);
  const subtotal = d.lines.reduce((a, l) => a + (l.price ?? 0) * Number(l.qty || 0), 0);
  const fe = fieldErrors(error);
  const valid = d.supplier && location && d.bill.trim() && d.date && d.lines.length > 0 && d.lines.every((l) => Number(l.qty) > 0 && l.price !== null)
    && (d.pay === "unpaid" || d.mode);
  const estimate = subtotal + (d.transport ?? 0) + (d.other ?? 0);

  const saveServerDraft = async () => {
    const body = {
      supplier_id: d.supplier || null, location_id: location || null, bill_number: d.bill.trim() || null, bill_date: d.date || null,
      total_paise: Math.round(estimate), lines_count: d.lines.length, data: d,
    };
    setDraftBusy(true);
    setError(null);
    try {
      const r = draftId ? await api.put<PurchaseDraft>(`/purchase-drafts/${draftId}`, body) : await api.post<PurchaseDraft>("/purchase-drafts", body);
      await deleteDraft("purchase", localName);
      setDraftId(r.id);
      setDraftSavedAt(r.updated_at);
      setParams({ draft: r.id }, { replace: true });
      invalidate(qc, "/purchase-drafts");
      toast({ message: t("purchase.draft_saved_toast") });
    } catch (e) {
      setError(e);
    } finally {
      setDraftBusy(false);
    }
  };

  const save = async () => {
    const body = {
      supplier_id: d.supplier,
      location_id: location,
      bill_number: d.bill.trim(),
      bill_date: d.date,
      transport_paise: d.transport ?? 0,
      other_charges_paise: d.other ?? 0,
      gst_paise: d.gstTotal,
      notes: d.notes.trim() || null,
      lines: d.lines.map((l) => ({ variant_id: l.variant_id, qty: l.qty, unit_price_paise: l.price ?? 0, gst_rate: l.gst || "0" })),
      payment_status: d.pay,
      ...(d.pay === "paid" ? { payment_mode: d.mode || null, paid_on: d.paidOn || d.date } : { due_date: d.due || null }),
      draft_id: draftId,
    };
    setBusy(true);
    setError(null);
    try {
      const p = await api.post<Purchase>("/purchases", body, { idempotencyKey: key.for(body) });
      await deleteDraft("purchase", localName);
      if (billFile) {
        const form = new FormData();
        form.append("file", billFile);
        try {
          await upload(`/purchases/${p.id}/bill`, form, () => {});
        } catch {
          toast({ message: t("purchase.bill_upload_failed"), tone: "danger" });
        }
      }
      invalidate(qc, "/purchases", "/purchase-drafts", "/stock", "/variants", "/products");
      toast({ message: t("purchase.saved_toast", { bill: p.bill_number }) });
      nav(`/purchases/${p.id}`, { replace: true });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const showExtras = wide || more;
  return (
    <Page title={wide ? t("purchase.new") : t("purchase.receive")} back="/purchases">
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      {draftId && draftSavedAt && <AlertCard tone="info"><p>{t("purchase.continuing_draft", { when: formatDateTime(draftSavedAt) })}</p></AlertCard>}
      {fromReorder && !draftId && <AlertCard tone="info"><p>{t("purchase.reorder_loaded")}</p></AlertCard>}
      <Card>
        <FormSection title={t("purchase.bill")}>
          <div className={s.formGrid}>
            <SelectField label={t("purchase.supplier")} required value={d.supplier} onChange={(e) => set("supplier", e.target.value)} placeholder={t("common.choose")}
              options={(suppliers.data?.items ?? []).filter((x) => x.active).map((x) => ({ value: x.id, label: x.name }))} error={fe.supplier_id}
              hint={(suppliers.data?.items.length ?? 1) === 0 ? t("purchase.add_supplier_first") : undefined} />
            <SelectField label={t("purchase.location")} required value={location} onChange={(e) => set("location", e.target.value)}
              options={(locs.data?.items ?? []).filter((l) => l.active).map((l) => ({ value: l.id, label: `${l.name} (${l.code})` }))} />
            <TextField label={t("purchase.bill_number")} required value={d.bill} onChange={(e) => set("bill", e.target.value)} error={fe.bill_number} />
            <DateField label={t("purchase.bill_date")} required value={d.date} max={today} onChange={(e) => set("date", e.target.value)} error={fe.bill_date} />
          </div>
        </FormSection>
      </Card>
      <Card title={t("purchase.lines")}>
        <ComboBox<Line> label={t("purchase.add_item")} search={search} placeholder={t("invoice.search_placeholder")}
          onSelect={(l) => setD((x) => (x.lines.some((y) => y.variant_id === l.variant_id) ? x : { ...x, lines: [...x.lines, l] }))} />
        {d.lines.map((l, i) => {
          const upd = (p: Partial<Line>) => setLines(d.lines.map((x, j) => (j === i ? { ...x, ...p } : x)));
          return (
            <div key={l.variant_id} className={s.stack} style={{ gap: 8, borderTop: "1px solid var(--colour-border)", paddingTop: 12 }}>
              <div className={s.spread}>
                <span><strong>{l.name}</strong> <span className={s.mono}>{l.sku}</span></span>
                <Button variant="text" aria-label={t("invoice.remove_item", { sku: l.sku })} icon={<Trash2 size={18} aria-hidden="true" />}
                  onClick={() => setLines(d.lines.filter((_, j) => j !== i))} />
              </div>
              <div className={s.formGrid}>
                <NumberField label={t("stock.qty")} decimals={3} value={l.qty} onChange={(qty) => upd({ qty })} error={fe[`lines[${i}].qty`]} />
                <MoneyField label={t("purchase.unit_price")} value={l.price} onChange={(price) => upd({ price })} error={fe[`lines[${i}].unit_price_paise`]} />
                {showExtras && <NumberField label={t("purchase.gst_rate")} unit="%" decimals={2} value={l.gst} onChange={(gst) => upd({ gst })} />}
                <p className={s.muted} aria-live="polite">{t("purchase.landed_each", { cost: formatPaise(landed.get(l.variant_id) ?? null) })}</p>
              </div>
            </div>
          );
        })}
      </Card>
      {!wide && <Toggle label={t("purchase.more_details")} checked={more} onChange={setMore} />}
      {showExtras && (
        <Card title={t("purchase.charges")}>
          <div className={s.formGrid}>
            <MoneyField label={t("purchase.transport")} value={d.transport} onChange={(v) => set("transport", v)} hint={t("purchase.spread_hint")} />
            <MoneyField label={t("purchase.other")} value={d.other} onChange={(v) => set("other", v)} />
            <MoneyField label={t("purchase.gst_total")} value={d.gstTotal} onChange={(v) => set("gstTotal", v)} hint={t("purchase.gst_total_hint")} />
            <TextArea className={s.full} label={t("purchase.notes")} value={d.notes} onChange={(e) => set("notes", e.target.value)} />
          </div>
        </Card>
      )}
      <Card title={t("purchase.payment_section")}>
        <SegmentedControl label={t("purchase.payment_section")} value={d.pay} onChange={(v) => set("pay", v)}
          options={[{ value: "paid", label: t("purchase.paid_now") }, { value: "unpaid", label: t("purchase.pay_later") }]} />
        <div className={s.formGrid}>
          {d.pay === "paid" ? (
            <>
              <SelectField label={t("purchase.payment_mode")} required value={d.mode} placeholder={t("common.choose")}
                onChange={(e) => set("mode", e.target.value as PurchasePaymentMode)} options={modeOptions()} error={fe.payment_mode} />
              <DateField label={t("purchase.payment_date")} value={d.paidOn || d.date} min={d.date || undefined} max={today}
                onChange={(e) => set("paidOn", e.target.value)} error={fe.paid_on} />
            </>
          ) : (
            <DateField label={t("purchase.due_date")} hint={t("purchase.due_date_hint")} value={d.due} min={d.date || undefined}
              onChange={(e) => set("due", e.target.value)} error={fe.due_date} />
          )}
        </div>
      </Card>
      <Card title={t("purchase.supplier_bill")}>
        <FileUpload label={t("purchase.attach_bill")} hint={t("purchase.supplier_bill_hint")} upload={async (f) => setBillFile(f)}
          doneText={(name) => t("purchase.bill_ready", { name })} />
      </Card>
      <div className={s.actions}>
        <Button variant="secondary" size="lg" onClick={() => void saveServerDraft()} loading={draftBusy}
          disabled={busy || !(d.supplier || d.bill.trim() || d.lines.length)}>
          {t("purchase.save_draft")}
        </Button>
        <Button size="lg" onClick={() => void save()} loading={busy} disabled={!valid || draftBusy}>
          {t("purchase.save", { total: formatPaise(estimate) })}
        </Button>
      </div>
    </Page>
  );
}
