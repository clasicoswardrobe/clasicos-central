import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useCallback, useState } from "react";
import { useSearchParams } from "react-router";
import { api } from "../../api/client";
import type { SearchResult, WriteOff, WriteOffReason } from "../../api/types";
import { useAuth } from "../../app/auth";
import { useDeviceLocation } from "../../app/hooks";
import { Page } from "../../app/Page";
import { invalidate, useList } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import {
  AlertCard,
  Button,
  ComboBox,
  DataView,
  Dialog,
  EmptyState,
  QuantityStepper,
  SegmentedControl,
  SelectField,
  SkeletonList,
  StatusChip,
  TextField,
  useToast,
  type Column,
  type ComboOption,
  type Tone,
} from "../../design/components";
import { t } from "../../i18n";
import { formatDateTime } from "../../lib/dates";
import { newKey } from "../../lib/idempotency";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import s from "../screens.module.css";

export const WO_TONE: Record<WriteOff["status"], Tone> = { pending: "warning", approved: "success", rejected: "neutral" };

/** Write-offs (Phase 2, 5.11): staff request; the owner approves or rejects, pending first. */
export default function WriteOffListScreen() {
  const { isOwner } = useAuth();
  const [params, setParams] = useSearchParams();
  const status = (params.get("status") ?? (isOwner ? "pending" : "")) as "" | WriteOff["status"];
  const list = useList<WriteOff>("/write-offs", { status });
  const [requesting, setRequesting] = useState(false);
  const columns: Column<WriteOff>[] = [
    { key: "when", header: t("writeoff.requested"), cell: (w) => formatDateTime(w.created_at) },
    { key: "sku", header: t("variant.sku"), cell: (w) => <span className={s.mono}>{w.sku}</span> },
    { key: "loc", header: t("stock.location"), cell: (w) => w.location_code },
    { key: "reason", header: t("writeoff.reason"), cell: (w) => t(`enums.write_off_reason.${w.reason}`) },
    { key: "qty", header: t("stock.qty"), align: "right", cell: (w) => formatQty(w.qty) },
    ...(isOwner ? ([{ key: "cost", header: t("writeoff.loss"), align: "right", cell: (w: WriteOff) => formatPaise(w.cost_paise ?? null), from: "lg" }] as Column<WriteOff>[]) : []),
    { key: "status", header: t("writeoff.status"), cell: (w) => <StatusChip tone={WO_TONE[w.status]}>{t(`enums.write_off_status.${w.status}`)}</StatusChip> },
  ];
  return (
    <Page title={t("writeoff.title")} actions={<Button icon={<Plus size={18} aria-hidden="true" />} onClick={() => setRequesting(true)}>{t("writeoff.request")}</Button>}>
      <SegmentedControl<"" | WriteOff["status"]> label={t("writeoff.status")} value={status}
        onChange={(v) => setParams(v ? { status: v } : { status: "" }, { replace: true })}
        options={[{ value: "pending", label: t("enums.write_off_status.pending") }, { value: "approved", label: t("enums.write_off_status.approved") },
          { value: "rejected", label: t("enums.write_off_status.rejected") }, { value: "", label: t("common.all") }]} />
      {list.isPending ? (
        <SkeletonList label={t("common.loading")} />
      ) : list.isError ? (
        <ErrorPanel error={list.error} retry={() => void list.refetch()} />
      ) : list.items.length === 0 ? (
        <EmptyState title={status === "pending" ? t("writeoff.none_pending") : t("writeoff.none")} />
      ) : (
        <DataView label={t("writeoff.title")} rows={list.items} rowKey={(w) => w.id} columns={columns} href={(w) => `/write-offs/${w.id}`}
          card={(w) => ({ title: `${w.sku} × ${formatQty(w.qty)}`, meta: `${t(`enums.write_off_reason.${w.reason}`)} · ${w.location_code} · ${formatDateTime(w.created_at)}`,
            side: <StatusChip tone={WO_TONE[w.status]}>{t(`enums.write_off_status.${w.status}`)}</StatusChip> })}
          hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()} total={list.total} totalCapped={list.totalCapped} />
      )}
      {requesting && <RequestDialog onClose={() => setRequesting(false)} />}
    </Page>
  );
}

function RequestDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [deviceLoc, selling] = useDeviceLocation();
  const [variant, setVariant] = useState<{ id: string; sku: string } | null>(null);
  const [loc, setLoc] = useState("");
  const [qty, setQty] = useState("1");
  const [reason, setReason] = useState<WriteOffReason>("damaged");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [key] = useState(newKey);
  const location = loc || deviceLoc || "";
  const search = useCallback(async (q: string): Promise<ComboOption<{ id: string; sku: string }>[]> => {
    const r = await api.get<SearchResult>("/search", { q, types: "variants", limit: 8, location_id: location || undefined });
    return (r.variants ?? []).map((v) => ({ key: v.id, label: `${v.product_name} · ${v.sku}`, meta: t("stock.in_stock_here", { qty: formatQty(v.qty_on_hand) }), value: { id: v.id, sku: v.sku } }));
  }, [location]);
  const save = async () => {
    if (!variant) return;
    setBusy(true);
    setError(null);
    try {
      await api.post("/write-offs", { variant_id: variant.id, location_id: location, qty, reason, reason_text: text.trim() || null }, { idempotencyKey: key });
      invalidate(qc, "/write-offs", "/home");
      toast({ message: t("writeoff.requested_toast", { sku: variant.sku }) });
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("writeoff.request")} description={t("writeoff.request_body")}
      actions={<><Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button><Button onClick={() => void save()} loading={busy} disabled={!variant || !location}>{t("writeoff.send")}</Button></>}>
      <div className={s.stack}>
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
        {variant ? (
          <div className={s.spread}><strong>{variant.sku}</strong><Button variant="text" onClick={() => setVariant(null)}>{t("common.change")}</Button></div>
        ) : (
          <ComboBox label={t("writeoff.item")} search={search} onSelect={setVariant} placeholder={t("invoice.search_placeholder")} />
        )}
        <SelectField label={t("stock.location")} value={location} onChange={(e) => setLoc(e.target.value)} options={selling.map((l) => ({ value: l.id, label: l.code }))} />
        <QuantityStepper label={t("stock.qty")} value={qty} onChange={setQty} />
        <SelectField label={t("writeoff.reason")} value={reason} onChange={(e) => setReason(e.target.value as WriteOffReason)}
          options={(["damaged", "lost", "expired", "other"] as const).map((r) => ({ value: r, label: t(`enums.write_off_reason.${r}`) }))} />
        <TextField label={t("writeoff.details")} value={text} onChange={(e) => setText(e.target.value)} />
      </div>
    </Dialog>
  );
}
