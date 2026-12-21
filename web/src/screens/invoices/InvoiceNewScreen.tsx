import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ScanLine, Share2, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, sharePdf } from "../../api/client";
import type { Customer, Invoice, InvoiceIn, LookupResult, PaymentType, Preview, SearchResult } from "../../api/types";
import { useAuth } from "../../app/auth";
import { useDebounced, useDeviceLocation } from "../../app/hooks";
import { Page } from "../../app/Page";
import { invalidate } from "../../app/query";
import { saveErrorMessage } from "../../app/states";
import { useBreakpoint, isWide } from "../../design/useBreakpoint";
import {
  AlertCard,
  BarcodeField,
  ButtonLink,
  Button,
  Card,
  ComboBox,
  EmptyState,
  MoneyField,
  QuantityStepper,
  SegmentedControl,
  SelectField,
  StatusChip,
  StickyBar,
  TextField,
  useToast,
  type ComboOption,
} from "../../design/components";
import { t } from "../../i18n";
import { deleteDraft, loadDraft, saveDraft } from "../../lib/drafts";
import { formatTime } from "../../lib/dates";
import { useSubmissionKey } from "../../lib/idempotency";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import { STATE_OPTIONS } from "../../lib/states";
import { CustomerPicker } from "../customers/CustomerPicker";
import s from "../screens.module.css";
import st from "./invoice.module.css";

interface Line {
  variant: LookupResult;
  qty: string;
  /** Owner only; null means the variant's price. */
  price: number | null;
  discount: number | null;
}

interface Draft {
  locationId: string | null;
  lines: Line[];
  customer: Customer | null;
  channel: "store" | "online_other";
  payment: PaymentType;
  pos: string;
  discount: number | null;
  coupon: string;
  orderRef: string;
}

const EMPTY: Draft = { locationId: null, lines: [], customer: null, channel: "store", payment: "cash", pos: "", discount: null, coupon: "", orderRef: "" };

/**
 * New invoice (Phase 2, 5.3): built for a phone in one hand. Items by scan, SKU or search; the
 * total comes from /invoices/preview after each change (debounced 300 ms), so what is shown is
 * exactly what will be saved. One Save; the Idempotency-Key is made when the screen opens.
 */
export default function InvoiceNewScreen() {
  const { isOwner } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const wide = isWide(useBreakpoint());
  const [deviceLoc, selling] = useDeviceLocation();
  const [d, setD] = useState<Draft>(EMPTY);
  const [restoredAt, setRestoredAt] = useState<number | null>(null);
  const [ready, setReady] = useState(false);
  const [scanError, setScanError] = useState<string | null>(null);
  const [scanning, setScanning] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewError, setPreviewError] = useState<ApiError | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [attempt, setAttempt] = useState(1);
  const [saveError, setSaveError] = useState<unknown>(null);
  const [saved, setSaved] = useState<Invoice | null>(null);
  const key = useSubmissionKey();
  const locationId = d.locationId ?? deviceLoc;

  // Drafts: an unfinished invoice survives a reload or a dropped session (8.5).
  useEffect(() => {
    void loadDraft<Draft>("invoice", "new").then((r) => {
      if (r && r.data.lines.length) {
        setD({ ...EMPTY, ...r.data });
        setRestoredAt(r.savedAt);
      }
      setReady(true);
    });
  }, []);
  useEffect(() => {
    if (!ready || saved) return;
    const id = setTimeout(() => void (d.lines.length ? saveDraft("invoice", "new", d) : deleteDraft("invoice", "new")), 500);
    return () => clearTimeout(id);
  }, [d, ready, saved]);

  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((x) => ({ ...x, [k]: v }));
  const delivery = d.channel !== "store" || d.payment === "cod";
  const pos = d.pos || (delivery ? (d.customer?.state_code ?? "") : "");

  const body: InvoiceIn | null = useMemo(() => {
    if (!locationId || !d.lines.length) return null;
    return {
      location_id: locationId,
      customer_id: d.customer?.id ?? null,
      channel: d.channel,
      payment_type: d.payment,
      place_of_supply_state: delivery ? pos || null : null,
      channel_order_ref: d.channel === "online_other" ? d.orderRef.trim() || null : null,
      discount_paise: isOwner ? (d.discount ?? 0) : 0,
      coupon_code: isOwner ? d.coupon.trim() || null : null,
      lines: d.lines.map((l) => ({
        variant_id: l.variant.id,
        qty: l.qty || "0",
        ...(isOwner && l.price !== null ? { unit_price_paise: l.price } : {}),
        ...(isOwner && l.discount ? { line_discount_paise: l.discount } : {}),
      })),
    };
  }, [locationId, d, delivery, pos, isOwner]);

  // Preview on every change, debounced 300 ms; only the latest answer is shown.
  const debounced = useDebounced(body, 300);
  const seq = useRef(0);
  useEffect(() => {
    if (!debounced || debounced.lines.some((l) => !l.qty || l.qty === "0")) {
      setPreview(null);
      return;
    }
    const n = ++seq.current;
    const ctl = new AbortController();
    setPreviewing(true);
    api
      .post<Preview>("/invoices/preview", debounced, { signal: ctl.signal, retries: 1 })
      .then((p) => {
        if (n === seq.current) {
          setPreview(p);
          setPreviewError(null);
        }
      })
      .catch((e) => {
        if (n === seq.current && e instanceof ApiError) {
          setPreviewError(e);
          setPreview(null);
        }
      })
      .finally(() => n === seq.current && setPreviewing(false));
    return () => ctl.abort();
  }, [debounced]);

  const addVariant = useCallback((v: LookupResult) => {
    setD((x) => {
      const i = x.lines.findIndex((l) => l.variant.id === v.id);
      if (i >= 0) {
        const lines = [...x.lines];
        const cur = lines[i]!;
        lines[i] = { ...cur, variant: v, qty: String(Number(cur.qty || 0) + 1) };
        return { ...x, lines };
      }
      return { ...x, lines: [...x.lines, { variant: v, qty: "1", price: null, discount: null }] };
    });
  }, []);

  // A scan that arrives before the locations have loaded waits for them instead of being lost.
  const pendingScans = useRef<string[]>([]);
  const lookup = async (code: string) => {
    if (!locationId) {
      pendingScans.current.push(code);
      setScanning(true);
      return;
    }
    setScanError(null);
    setScanning(true);
    try {
      addVariant(await api.get<LookupResult>("/variants/lookup", { code, location_id: locationId }, { retries: 1 }));
    } catch (e) {
      setScanError(e instanceof ApiError && (e.code === "not_found" || e.code === "conflict") ? e.message : saveErrorMessage(e));
    } finally {
      setScanning(false);
    }
  };

  useEffect(() => {
    if (!locationId || pendingScans.current.length === 0) return;
    const codes = pendingScans.current.splice(0);
    void (async () => {
      for (const c of codes) await lookup(c);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once the location is known
  }, [locationId]);

  const searchVariants = useCallback(
    async (q: string): Promise<ComboOption<string>[]> => {
      const r = await api.get<SearchResult>("/search", { q, types: "variants", limit: 8, location_id: locationId ?? undefined });
      return (r.variants ?? []).map((v) => ({
        key: v.id,
        label: `${v.product_name} · ${v.sku}`,
        meta: t("invoice.search_meta", { price: formatPaise(v.selling_price_paise), qty: formatQty(v.qty_on_hand) }),
        value: v.sku,
      }));
    },
    [locationId],
  );

  const shortBy = useMemo(() => {
    const m = new Map<string, string>();
    for (const w of preview?.warnings ?? []) {
      if (w.code === "stock_short") for (const x of w.details ?? []) if (x.variant_id) m.set(x.variant_id, String(x.available ?? "0"));
    }
    return m;
  }, [preview]);
  const slabByLine = useMemo(() => {
    const m = new Map<number, string>();
    for (const w of preview?.warnings ?? []) if (w.code === "gst_rate_slab_changed" && w.line_no) m.set(w.line_no, w.message);
    return m;
  }, [preview]);
  const missingTax = (preview?.warnings ?? []).filter((w) => w.code.startsWith("missing_"));

  const blocker = !locationId
    ? t("invoice.need_location")
    : !d.lines.length
      ? t("invoice.need_items")
      : delivery && !pos
        ? t("invoice.need_state")
        : shortBy.size
          ? t("invoice.fix_stock")
          : missingTax.length
            ? t("invoice.fix_tax")
            : previewError
              ? previewError.message
              : null;

  const save = async () => {
    if (!body || blocker) return;
    setSaving(true);
    setSaveError(null);
    setAttempt(1);
    try {
      const inv = await api.post<Invoice>("/invoices", body, {
        idempotencyKey: key.for(body),
        onRetry: (n) => setAttempt(n),
      });
      setSaved(inv);
      key.reset();
      await deleteDraft("invoice", "new");
      invalidate(qc, "/invoices", "/home", "/stock", "/me", "/variants", "/search");
      toast({ message: t("invoice.saved_toast", { number: inv.invoice_number }) });
    } catch (e) {
      setSaveError(e);
    } finally {
      setSaving(false);
    }
  };

  const startOver = () => {
    setD({ ...EMPTY, locationId: d.locationId });
    setSaved(null);
    setPreview(null);
    setRestoredAt(null);
    setSaveError(null);
    key.reset();
    void deleteDraft("invoice", "new");
  };

  if (saved) return <Saved invoice={saved} onNew={startOver} />;

  const locName = selling.find((l) => l.id === locationId);
  const totals = (
    <Totals preview={preview} busy={previewing} lines={d.lines.length} />
  );
  const saveButton = (
    <Button size="lg" block onClick={() => void save()} loading={saving}
      loadingLabel={attempt > 1 ? t("invoice.saving_try", { n: attempt }) : t("common.saving")} disabled={!!blocker || !preview}>
      {preview ? t("invoice.save_total", { total: formatPaise(preview.total_paise) }) : t("invoice.save")}
    </Button>
  );

  return (
    <Page title={t("invoice.new")} back="/invoices">
      {restoredAt && (
        <AlertCard tone="info" role="status" action={<Button variant="text" onClick={startOver}>{t("invoice.start_over")}</Button>}>
          <p>{t("invoice.restored", { time: formatTime(new Date(restoredAt)) })}</p>
        </AlertCard>
      )}
      {saveError !== null && (
        <AlertCard tone="danger" role="alert" title={t("invoice.not_saved")}>
          <p>{saveErrorMessage(saveError)}</p>
          {saveError instanceof ApiError && saveError.code === "network" && <p>{t("invoice.kept")}</p>}
        </AlertCard>
      )}
      <div className={st.layout}>
        <div className={s.stack}>
          <Card flat>
            <div className={st.locRow}>
              {selling.length > 1 ? (
                <SelectField label={t("invoice.location")} value={locationId ?? ""} onChange={(e) => set("locationId", e.target.value || null)}
                  options={selling.map((l) => ({ value: l.id, label: `${l.name} (${l.code})`, disabled: !l.gstin }))} />
              ) : (
                <span className={s.muted}>{t("invoice.selling_from", { location: locName?.name ?? "" })}</span>
              )}
            </div>
            <BarcodeField label={t("invoice.scan_label")} placeholder={t("invoice.scan_placeholder")} onScan={(c) => void lookup(c)}
              busy={scanning} error={scanError} autoFocus={wide} action={<><ScanLine size={18} aria-hidden="true" /> {t("invoice.add")}</>} />
            <ComboBox<string> label={t("invoice.search_label")} placeholder={t("invoice.search_placeholder")} search={searchVariants}
              onSelect={(sku) => void lookup(sku)} />
          </Card>

          {d.lines.length === 0 ? (
            <EmptyState title={t("invoice.empty_title")}>{t("invoice.empty_body")}</EmptyState>
          ) : (
            <ul className={st.lines} aria-label={t("invoice.items")}>
              {d.lines.map((l, i) => {
                const pl = preview?.lines[i];
                const avail = shortBy.get(l.variant.id);
                return (
                  <li key={l.variant.id} className={st.line}>
                    <div className={st.lineHead}>
                      <div className={st.lineName}>
                        <strong>{l.variant.product_name}</strong>
                        <span className={s.muted}>
                          {l.variant.sku} · {formatPaise(l.price ?? l.variant.selling_price_paise)}
                          {pl?.gst_rate && ` · ${t("invoice.gst_rate", { rate: formatQty(pl.gst_rate) })}`}
                        </span>
                      </div>
                      <Button variant="text" onClick={() => set("lines", d.lines.filter((_, j) => j !== i))}
                        aria-label={t("invoice.remove_item", { sku: l.variant.sku })} icon={<Trash2 size={18} aria-hidden="true" />} />
                    </div>
                    <div className={st.lineControls}>
                      <QuantityStepper label={t("invoice.qty_for", { sku: l.variant.sku })} hideLabel value={l.qty} unit={l.variant.qty_unit}
                        onChange={(q) => set("lines", d.lines.map((x, j) => (j === i ? { ...x, qty: q } : x)))} />
                      <span className={st.lineTotal}>{pl?.line_total_paise != null ? formatPaise(pl.line_total_paise) : "—"}</span>
                    </div>
                    {avail !== undefined && (
                      <StatusChip tone="danger">{Number(avail) <= 0 ? t("invoice.none_left") : t("invoice.only_left", { qty: formatQty(avail) })}</StatusChip>
                    )}
                    {slabByLine.has(i + 1) && <StatusChip tone="warning">{slabByLine.get(i + 1)}</StatusChip>}
                    {isOwner && (
                      <div className={st.ownerLine}>
                        <MoneyField label={t("invoice.price")} value={l.price ?? l.variant.selling_price_paise}
                          onChange={(p) => set("lines", d.lines.map((x, j) => (j === i ? { ...x, price: p === l.variant.selling_price_paise ? null : p } : x)))} />
                        <MoneyField label={t("invoice.line_discount")} value={l.discount}
                          onChange={(p) => set("lines", d.lines.map((x, j) => (j === i ? { ...x, discount: p } : x)))} />
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
          {missingTax.length > 0 && (
            <AlertCard tone="danger" title={t("invoice.tax_missing_title")}>
              {missingTax.map((w, i) => <p key={i}>{w.message}</p>)}
            </AlertCard>
          )}
        </div>

        <div className={s.stack}>
          <Card title={t("invoice.sale")}>
            <SegmentedControl label={t("invoice.channel")} value={d.channel} onChange={(c) => set("channel", c)} block
              options={[{ value: "store", label: t("enums.channel.store") }, { value: "online_other", label: t("enums.channel.online_other") }]} />
            <SegmentedControl<PaymentType> label={t("invoice.payment")} hideLabel={false} value={d.payment} onChange={(p) => set("payment", p)} block
              options={(["cash", "upi", "card", "cod"] as const).map((p) => ({ value: p, label: t(`enums.payment_type.${p}`) }))} />
            {d.payment === "cod" && <p className={s.muted}>{t("invoice.cod_hint")}</p>}
            {delivery && (
              <SelectField label={t("invoice.delivery_state")} required value={pos} onChange={(e) => set("pos", e.target.value)}
                options={STATE_OPTIONS} placeholder={t("common.choose")} hint={t("invoice.delivery_state_hint")}
                error={previewError?.fieldErrors.place_of_supply_state} />
            )}
            {d.channel === "online_other" && (
              <TextField label={t("invoice.order_ref")} value={d.orderRef} onChange={(e) => set("orderRef", e.target.value)} />
            )}
          </Card>
          <Card title={t("invoice.customer")}>
            <CustomerPicker value={d.customer} onChange={(c) => set("customer", c)} />
          </Card>
          {isOwner && (
            <Card title={t("invoice.discount")}>
              <MoneyField label={t("invoice.invoice_discount")} value={d.discount} onChange={(p) => set("discount", p)} />
              <TextField label={t("invoice.coupon")} value={d.coupon} onChange={(e) => set("coupon", e.target.value)} />
            </Card>
          )}
          {wide && (
            <Card title={t("invoice.totals")}>
              {totals}
              {blocker && d.lines.length > 0 && <p className={s.muted} role="status">{blocker}</p>}
              {saveButton}
            </Card>
          )}
        </div>
      </div>
      {!wide && (
        <StickyBar className={st.sticky}>
          <div className={st.stickyTop}>
            <span>{t("invoice.total")}</span>
            <strong className={st.stickyTotal} aria-live="polite">{preview ? formatPaise(preview.total_paise) : "—"}</strong>
          </div>
          {blocker && d.lines.length > 0 && <p className={s.muted} role="status">{blocker}</p>}
          {saveButton}
        </StickyBar>
      )}
    </Page>
  );
}

function Totals({ preview, busy, lines }: { preview: Preview | null; busy: boolean; lines: number }) {
  if (!preview) return <p className={s.muted}>{busy ? t("invoice.working_out") : lines ? t("invoice.working_out") : t("invoice.no_items_yet")}</p>;
  const intra = preview.tax_type === "intra_state";
  return (
    <dl className={s.totals} aria-busy={busy}>
      <dt>{t("invoice.subtotal")}</dt>
      <dd>{formatPaise(preview.subtotal_paise)}</dd>
      {preview.discount_paise > 0 && (
        <>
          <dt>{t("invoice.discount")}</dt>
          <dd>{formatPaise(-preview.discount_paise)}</dd>
        </>
      )}
      <dt>{t("invoice.taxable")}</dt>
      <dd>{formatPaise(preview.taxable_paise)}</dd>
      {intra ? (
        <>
          <dt>{t("invoice.cgst")}</dt>
          <dd>{formatPaise(preview.cgst_paise)}</dd>
          <dt>{t("invoice.sgst")}</dt>
          <dd>{formatPaise(preview.sgst_paise)}</dd>
        </>
      ) : (
        <>
          <dt>{t("invoice.igst")}</dt>
          <dd>{formatPaise(preview.igst_paise)}</dd>
        </>
      )}
      <dt className={s.grand}>{t("invoice.total")}</dt>
      <dd className={s.grand}>{formatPaise(preview.total_paise)}</dd>
    </dl>
  );
}

function Saved({ invoice, onNew }: { invoice: Invoice; onNew: () => void }) {
  const [sharing, setSharing] = useState(false);
  return (
    <Page title={t("invoice.saved_title")}>
      <Card>
        <div className={s.stack} style={{ alignItems: "center", textAlign: "center" }}>
          <CheckCircle2 size={48} aria-hidden="true" color="var(--colour-success)" />
          <p className={s.muted}>{t("invoice.number")}</p>
          <p className={s.big}>{invoice.invoice_number}</p>
          <p>{t("invoice.saved_total", { total: formatPaise(invoice.total_paise) })}</p>
          <div className={s.actions} style={{ justifyContent: "center" }}>
            <Button size="lg" icon={<Share2 size={20} aria-hidden="true" />} loading={sharing} loadingLabel={t("common.loading")}
              onClick={async () => {
                setSharing(true);
                try {
                  await sharePdf(`/invoices/${invoice.id}/pdf`, `${invoice.invoice_number}.pdf`);
                } finally {
                  setSharing(false);
                }
              }}>
              {t("invoice.share_pdf")}
            </Button>
            <ButtonLink to={`/invoices/${invoice.id}`} size="lg" variant="secondary">
              {t("invoice.view")}
            </ButtonLink>
            <Button size="lg" variant="secondary" onClick={onNew}>
              {t("invoice.new")}
            </Button>
          </div>
        </div>
      </Card>
    </Page>
  );
}
