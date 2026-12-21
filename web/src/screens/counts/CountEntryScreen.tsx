import { useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router";
import { api, ApiError } from "../../api/client";
import type { Count, CountReason, NextLine, NextLines } from "../../api/types";
import { useAuth } from "../../app/auth";
import { useOnline } from "../../app/hooks";
import { PageSkeleton } from "../../app/Layout";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import { isWide, useBreakpoint } from "../../design/useBreakpoint";
import {
  AlertCard,
  Button,
  Card,
  Dialog,
  EmptyState,
  NumberField,
  QuantityStepper,
  SelectField,
  StatusChip,
  useToast,
} from "../../design/components";
import { t } from "../../i18n";
import { deleteDraft, loadDraft, saveDraft } from "../../lib/drafts";
import { useSubmissionKey } from "../../lib/idempotency";
import { formatQty } from "../../lib/qty";
import { formatOptions } from "../../lib/options";
import s from "../screens.module.css";
import st from "./count.module.css";

const REASONS: CountReason[] = ["damaged", "lost", "miscount", "found", "other"];
type Pending = Record<string, string>; // variant_id -> counted qty not yet saved

/**
 * Count entry (Phase 2, 5.12). Phones: one variant at a time, a large number field, next and
 * previous, a progress bar; each entry is saved as it goes. Desktop: a table, Tab moves between
 * rows. Staff count blind: the system figure is never sent to them (4.5).
 */
export default function CountEntryScreen() {
  const { id = "" } = useParams();
  const { isOwner } = useAuth();
  const wide = isWide(useBreakpoint());
  const online = useOnline();
  const count = useItem<Count>(`/counts/${id}`, undefined, { staleTime: 0 });
  const [lines, setLines] = useState<NextLine[]>([]);
  const [total, setTotal] = useState(0);
  const [after, setAfter] = useState<string | null | undefined>(undefined);
  const [loadingLines, setLoadingLines] = useState(true);
  const [linesError, setLinesError] = useState<unknown>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [pending, setPending] = useState<Pending>({});
  const [saveState, setSaveState] = useState<"idle" | "saving" | "failed">("idle");
  const [index, setIndex] = useState(0);
  const [reviewing, setReviewing] = useState(false);

  // Load every line (in SKU order) once; phones page through them one at a time.
  const loadMore = useCallback(async (cursor?: string | null) => {
    setLoadingLines(true);
    try {
      const page = await api.get<NextLines>(`/counts/${id}/next-lines`, { after: cursor ?? undefined, limit: 200 });
      setLines((xs) => (cursor ? [...xs, ...page.items] : page.items));
      setTotal(page.total);
      setValues((v) => ({ ...Object.fromEntries(page.items.filter((i) => i.counted_qty !== null).map((i) => [i.variant_id, formatQty(i.counted_qty)])), ...v }));
      setAfter(page.next_after);
      setLinesError(null);
    } catch (e) {
      setLinesError(e);
    } finally {
      setLoadingLines(false);
    }
  }, [id]);
  useEffect(() => void loadMore(null), [loadMore]);
  useEffect(() => {
    if (after) void loadMore(after);
  }, [after, loadMore]);

  // Unsaved entries survive a reload (8.5); they are sent again when the connection is back.
  useEffect(() => {
    void loadDraft<Pending>("count", id).then((d) => {
      if (d && Object.keys(d.data).length) {
        setPending(d.data);
        setValues((v) => ({ ...v, ...d.data }));
      }
    });
  }, [id]);
  useEffect(() => {
    void (Object.keys(pending).length ? saveDraft("count", id, pending) : deleteDraft("count", id));
  }, [pending, id]);

  const flushing = useRef(false);
  const flush = useCallback(async () => {
    const entries = Object.entries(pending);
    if (!entries.length || flushing.current) return;
    flushing.current = true;
    setSaveState("saving");
    try {
      await api.put(`/counts/${id}/lines`, entries.map(([variant_id, counted_qty]) => ({ variant_id, counted_qty })), { retries: 2 });
      setPending((p) => {
        const next = { ...p };
        for (const [k, v] of entries) if (next[k] === v) delete next[k];
        return next;
      });
      setSaveState("idle");
    } catch {
      setSaveState("failed");
    } finally {
      flushing.current = false;
    }
  }, [pending, id]);
  // Debounced save of each entry (the PUT is an upsert, so repeats are harmless).
  useEffect(() => {
    if (!Object.keys(pending).length) return;
    const tm = setTimeout(() => void flush(), 600);
    return () => clearTimeout(tm);
  }, [pending, flush]);
  useEffect(() => {
    if (online && saveState === "failed") void flush();
  }, [online, saveState, flush]);

  const setValue = (variantId: string, v: string) => {
    setValues((x) => ({ ...x, [variantId]: v }));
    if (v !== "") setPending((p) => ({ ...p, [variantId]: v }));
  };

  const counted = useMemo(() => lines.filter((l) => values[l.variant_id] !== undefined && values[l.variant_id] !== "").length, [lines, values]);

  if (count.isPending) return <PageSkeleton />;
  if (count.isError) return <ErrorPanel error={count.error} retry={() => void count.refetch()} />;
  const c = count.data;
  const open = c.status === "open";

  if (!open) return <Submitted count={c} isOwner={isOwner} />;

  const current = lines[index];
  const saveNote =
    saveState === "failed" ? t("count.not_saved") : saveState === "saving" || Object.keys(pending).length ? t("count.saving") : t("count.all_saved");

  return (
    <Page title={t("count.entry_title", { location: c.location_code, period: c.period })} back="/counts"
      meta={<StatusChip tone={saveState === "failed" ? "danger" : "neutral"}>{saveNote}</StatusChip>}>
      <div className={st.progressWrap}>
        <div className={st.progress} role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={counted}
          aria-label={t("count.progress_label")}>
          <span style={{ width: `${total ? (counted / total) * 100 : 0}%` }} />
        </div>
        <span className={s.muted}>{t("count.progress", { counted, total })}</span>
      </div>
      {linesError !== null && <ErrorPanel error={linesError} retry={() => void loadMore(null)} />}
      {!loadingLines && lines.length === 0 && <EmptyState title={t("count.nothing_to_count")} />}

      {wide ? (
        <Card>
          <table className={st.table} aria-label={t("count.entry_table")}>
            <thead>
              <tr>
                <th scope="col">{t("variant.sku")}</th>
                <th scope="col">{t("product.name")}</th>
                <th scope="col" className={st.num}>{t("count.counted")}</th>
              </tr>
            </thead>
            <tbody>
              {lines.map((l) => (
                <tr key={l.variant_id}>
                  <td className={s.mono}>{l.sku}</td>
                  <td>{l.product_name} <span className={s.muted}>{formatOptions(l.attributes)}</span></td>
                  <td className={st.num}>
                    <NumberField label={t("count.counted_for", { sku: l.sku })} hideLabel decimals={l.qty_unit === "metre" ? 3 : 0}
                      value={values[l.variant_id] ?? ""} onChange={(v) => setValue(l.variant_id, v)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      ) : (
        current && (
          <Card className={st.one}>
            <p className={s.muted}>{t("count.item_of", { n: index + 1, total: lines.length })}</p>
            <h2 className={st.oneName}>{current.product_name}</h2>
            <p className={s.mono}>{current.sku}</p>
            <p className={s.muted}>{formatOptions(current.attributes)}</p>
            <QuantityStepper size="lg" label={t("count.how_many")} value={values[current.variant_id] ?? ""} unit={current.qty_unit} allowZero
              onChange={(v) => setValue(current.variant_id, v)} id={`count-${current.variant_id}`} />
            <div className={st.nav}>
              <Button variant="secondary" size="lg" icon={<ChevronLeft size={22} aria-hidden="true" />} disabled={index === 0}
                onClick={() => setIndex((i) => Math.max(0, i - 1))}>{t("count.previous")}</Button>
              <Button size="lg" disabled={index >= lines.length - 1}
                onClick={() => {
                  if (values[current.variant_id] === undefined || values[current.variant_id] === "") setValue(current.variant_id, "0");
                  setIndex((i) => Math.min(lines.length - 1, i + 1));
                }}>
                {t("count.next")} <ChevronRight size={22} aria-hidden="true" />
              </Button>
            </div>
          </Card>
        )
      )}

      {saveState === "failed" && (
        <AlertCard tone="warning" role="status" action={<Button variant="secondary" onClick={() => void flush()}>{t("common.retry")}</Button>}>
          <p>{t("count.kept_on_device", { n: Object.keys(pending).length })}</p>
        </AlertCard>
      )}
      <div className={s.actions}>
        <Button size="lg" onClick={() => setReviewing(true)} disabled={Object.keys(pending).length > 0 || counted === 0}>
          {t("count.review_submit")}
        </Button>
      </div>
      {reviewing && <SubmitDialog count={c} isOwner={isOwner} onClose={() => setReviewing(false)} uncounted={total - counted} />}
    </Page>
  );
}

/** Submit: every gap needs a reason; the owner sees the adjustments that will be posted. */
function SubmitDialog({ count, isOwner, onClose, uncounted }: { count: Count; isOwner: boolean; onClose: () => void; uncounted: number }) {
  const qc = useQueryClient();
  const toast = useToast();
  const key = useSubmissionKey();
  const [gaps, setGaps] = useState<{ variant_id: string; sku: string; gap?: string }[] | null>(null);
  const [reasons, setReasons] = useState<Record<string, CountReason>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  // The owner gets the gaps up front from the count; staff learn which lines differ (never by how much) from the server.
  useEffect(() => {
    if (!isOwner) return;
    void api.get<Count>(`/counts/${count.id}`).then((c) =>
      setGaps(c.lines.filter((l) => l.gap_qty && Number(l.gap_qty) !== 0).map((l) => ({ variant_id: l.variant_id, sku: l.sku, gap: l.gap_qty }))),
    );
  }, [isOwner, count.id]);

  const submit = async () => {
    const body = { lines: Object.entries(reasons).map(([variant_id, reason]) => ({ variant_id, reason })) };
    setBusy(true);
    setError(null);
    try {
      const done = await api.post<Count>(`/counts/${count.id}/submit`, body, { idempotencyKey: key.for(body) });
      invalidate(qc, "/counts", "/stock", "/home");
      toast({ message: t("count.submitted_toast", { n: done.adjustments?.length ?? 0 }) });
      onClose();
    } catch (e) {
      if (e instanceof ApiError && e.code === "validation_failed" && e.detailList.some((d) => d.variant_id)) {
        setGaps((prev) => {
          const known = new Map((prev ?? []).map((g) => [g.variant_id, g]));
          for (const d of e.detailList) {
            const vid = String(d.variant_id);
            if (!known.has(vid)) known.set(vid, { variant_id: vid, sku: String(d.sku ?? vid), gap: d.gap_qty as string | undefined });
          }
          return [...known.values()];
        });
      } else setError(e);
    } finally {
      setBusy(false);
    }
  };
  const needReason = (gaps ?? []).filter((g) => !reasons[g.variant_id]);
  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()} title={t("count.submit_title")} description={t("count.submit_body")}
      actions={<><Button variant="secondary" onClick={onClose} disabled={busy}>{t("common.cancel")}</Button>
        <Button onClick={() => void submit()} loading={busy} disabled={needReason.length > 0 || (isOwner && gaps === null)}>{t("count.submit")}</Button></>}>
      <div className={s.stack}>
        {uncounted > 0 && <AlertCard tone="warning"><p>{t("count.uncounted_warning", { n: uncounted })}</p></AlertCard>}
        {gaps && gaps.length > 0 && (
          <>
            <p>{isOwner ? t("count.gaps_owner") : t("count.gaps_staff")}</p>
            {gaps.map((g) => (
              <div key={g.variant_id} className={s.spread}>
                <span>
                  <span className={s.mono}>{g.sku}</span>
                  {isOwner && g.gap && <> · <strong>{Number(g.gap) > 0 ? "+" : ""}{formatQty(g.gap)}</strong></>}
                </span>
                <SelectField label={t("count.reason_for", { sku: g.sku })} hideLabel value={reasons[g.variant_id] ?? ""} placeholder={t("count.choose_reason")}
                  onChange={(e) => setReasons((r) => ({ ...r, [g.variant_id]: e.target.value as CountReason }))}
                  options={REASONS.map((r) => ({ value: r, label: t(`enums.count_reason.${r}`) }))} />
              </div>
            ))}
          </>
        )}
        {gaps && gaps.length === 0 && isOwner && <p>{t("count.no_gaps")}</p>}
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      </div>
    </Dialog>
  );
}

function Submitted({ count, isOwner }: { count: Count; isOwner: boolean }) {
  const changed = count.lines.filter((l) => l.reason);
  return (
    <Page title={t("count.entry_title", { location: count.location_code, period: count.period })} back="/counts"
      meta={<StatusChip tone="success">{t("enums.count_status.submitted")}</StatusChip>}>
      <Card title={t("count.adjustments")}>
        {changed.length === 0 ? (
          <p>{t("count.no_adjustments")}</p>
        ) : (
          changed.map((l) => (
            <div key={l.id} className={s.spread}>
              <span><span className={s.mono}>{l.sku}</span> · {t(`enums.count_reason.${l.reason!}`)}</span>
              {isOwner && l.gap_qty && <strong className="num">{Number(l.gap_qty) > 0 ? "+" : ""}{formatQty(l.gap_qty)}</strong>}
            </div>
          ))
        )}
      </Card>
    </Page>
  );
}
