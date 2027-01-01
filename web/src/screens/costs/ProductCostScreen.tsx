import { useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { useParams } from "react-router";
import { api } from "../../api/client";
import type { CostChange, CostChoice, ProductCosts, SkuCost } from "../../api/types";
import { Page } from "../../app/Page";
import { useItem, useList } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import {
  AlertCard, Button, Card, ConfirmDialog, DataView, SkeletonList, StatusChip, TextField, useToast, type Column,
} from "../../design/components";
import { t, tn } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { useSubmissionKey } from "../../lib/idempotency";
import { formatPaise } from "../../lib/money";
import {
  costsChanged, methodFromText, methodText, orderOf, productChoice, stillWithoutLines, useChangePreview, useFillPreview,
} from "./labels";
import { MethodDialog, type MethodTarget } from "./MethodDialog";
import { FillDialog, ReviewDialog } from "./SavedCostDialogs";
import { useFillNext, type Filling } from "./useFillNext";
import s from "../screens.module.css";

/** One product's cost methods, its SKUs, what needs attention, and the history (design note K-2). Owner only. */
export default function ProductCostScreen() {
  const { id = "" } = useParams();
  const q = useItem<ProductCosts>(`/sku-costs/products/${id}`, undefined, { staleTime: 0 });
  const [setting, setSetting] = useState<{ target: MethodTarget; existing?: CostChoice } | null>(null);
  const [removing, setRemoving] = useState<CostChoice | null>(null);
  const [filling, setFilling] = useState<Filling | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const fillNext = useFillNext(setFilling);
  if (q.isPending) return <Page title={t("costs.title")} back="/product-costs"><SkeletonList label={t("common.loading")} /></Page>;
  if (q.isError) return <Page title={t("costs.title")} back="/product-costs"><ErrorPanel error={q.error} retry={() => void q.refetch()} /></Page>;
  const p = q.data;
  const whole: MethodTarget = { kind: "product", id: p.product_id, name: p.name };
  const skuName = new Map(p.skus.map((v) => [v.variant_id, v.sku]));
  const targetName = (c: CostChoice) => (c.variant_id ? skuName.get(c.variant_id) ?? "—" : t("costs.whole_product"));
  const inForce = new Set<string>();
  const seen = new Set<string | null>();
  for (const c of p.choices) if (!seen.has(c.variant_id)) { seen.add(c.variant_id); inForce.add(c.id); } // newest start first

  const change = (c: CostChoice) => setSetting({ existing: c, target: c.variant_id ? { kind: "sku", id: c.variant_id, name: targetName(c) } : whole });
  const actions = (c: CostChoice) => {
    const vars = { target: targetName(c), date: formatDate(c.start_date) };
    return (
      <div className={s.row}>
        <Button variant="text" size="sm" aria-label={t("costs.change_method", vars)} onClick={() => change(c)}>{t("common.change")}</Button>
        <Button variant="text" size="sm" aria-label={t("costs.remove_method", vars)} onClick={() => setRemoving(c)}>{t("common.remove")}</Button>
      </div>
    );
  };
  const chip = (c: CostChoice) => <StatusChip tone={inForce.has(c.id) ? "success" : "neutral"}>{t(inForce.has(c.id) ? "costs.in_force" : "costs.earlier")}</StatusChip>;
  const methodCols: Column<CostChoice>[] = [
    { key: "target", header: t("costs.applies_to"), cell: targetName },
    { key: "method", header: t("costs.method"), cell: methodText },
    { key: "from", header: t("costs.from"), cell: (c) => formatDate(c.start_date) },
    { key: "state", header: t("costs.status"), cell: chip, from: "lg" },
    { key: "act", header: <span className="visually-hidden">{t("common.actions")}</span>, cell: actions },
  ];

  const byId = new Map(p.choices.map((c) => [c.id, c]));
  const skuMethod = (v: SkuCost) => {
    const c = v.choice_id ? byId.get(v.choice_id) : undefined;
    return v.own_choice && c ? t("costs.own", { method: methodText(c) }) : t("costs.follows");
  };
  const skuCost = (v: SkuCost) => (v.unit_cost_paise !== null ? <span className="num">{formatPaise(v.unit_cost_paise)}</span>
    : <span className={s.muted}>{v.missing ? t(`costs.missing_${v.missing}`) : "—"}</span>);
  const setSku = (v: SkuCost) => (
    <Button variant="text" size="sm" aria-label={t("costs.set_method_sku", { sku: v.sku })} onClick={() => setSetting({ target: { kind: "sku", id: v.variant_id, name: v.sku } })}>
      {t("costs.set_method")}
    </Button>
  );
  const skuCols: Column<SkuCost>[] = [
    { key: "sku", header: t("costs.sku"), cell: (v) => <span className={s.mono}>{v.sku}</span> },
    { key: "method", header: t("costs.method"), cell: skuMethod },
    { key: "cost", header: t("costs.cost_today"), align: "right", cell: skuCost },
    { key: "act", header: <span className="visually-hidden">{t("common.actions")}</span>, cell: setSku },
  ];
  const target = setting?.target;
  const hasMethod = target?.kind === "sku" ? p.choices.some((c) => c.variant_id === target.id) : !!productChoice(p.choices);
  return (
    <Page title={p.name} back="/product-costs" subtitle={t("costs.title")}
      actions={<Button icon={<Plus size={18} aria-hidden="true" />} onClick={() => setSetting({ target: whole })}>{t("costs.set_method")}</Button>}>
      <Notices productId={id} onFill={() => setFilling({ scope: { product_id: id } })} onReview={() => setReviewing(true)} />
      <Card title={t("costs.methods")}>
        {p.choices.length === 0 ? <p className={s.muted}>{t("costs.no_methods")}</p> : (
          <DataView label={t("costs.methods")} rows={p.choices} rowKey={(c) => c.id} columns={methodCols}
            card={(c) => ({ title: targetName(c), meta: <>{methodFromText(c)}{actions(c)}</>, side: chip(c) })} />
        )}
      </Card>
      <Card title={t("costs.skus")}>
        <DataView label={t("costs.skus")} rows={p.skus} rowKey={(v) => v.variant_id} columns={skuCols}
          card={(v) => ({ title: v.sku, meta: <>{skuMethod(v)}<div>{setSku(v)}</div></>, side: skuCost(v) })} />
      </Card>
      <History productId={id} replaced={p.replaced} targetName={targetName} skuName={skuName} />
      {setting && (
        <MethodDialog target={setting.target} existing={setting.existing} first={!hasMethod} averageOn={p.average_cost_enabled} onClose={() => setSetting(null)}
          onSaved={(_ids, message) => { setSetting(null); void fillNext({ product_id: id }, message); }} />
      )}
      {removing && <RemoveDialog choice={removing} target={targetName(removing)} onClose={() => setRemoving(null)} />}
      {filling && <FillDialog {...filling} onClose={() => setFilling(null)} />}
      {reviewing && <ReviewDialog productId={id} onClose={() => setReviewing(false)} />}
    </Page>
  );
}

/** Sales without a cost, and saved costs that differ from the current method (P-7). Shown only when they apply. */
function Notices({ productId, onFill, onReview }: { productId: string; onFill: () => void; onReview: () => void }) {
  const fill = useFillPreview({ product_id: productId });
  const change = useChangePreview(productId);
  const f = fill.data;
  const without = f ? f.sales + f.still_without_cost : 0;
  return (
    <>
      {(fill.isError || change.isError) && <ErrorPanel error={fill.error ?? change.error} retry={() => { void fill.refetch(); void change.refetch(); }} />}
      {f && without > 0 && (
        <AlertCard tone="warning" title={tn("costs.notice_fill_title", without)} action={f.sales > 0 && <Button size="sm" onClick={onFill}>{t("costs.fill")}</Button>}>
          {f.sales > 0 && <p>{tn("costs.notice_fill", f.sales, { total: formatPaise(f.cost_paise) })}</p>}
          {stillWithoutLines(f.still_without_cost_by_reason).map((l) => <p key={l}>{l}</p>)}
        </AlertCard>
      )}
      {!!change.data?.sales && (
        <AlertCard tone="warning" title={tn("costs.notice_change", change.data.sales)} action={<Button size="sm" onClick={onReview}>{t("costs.review")}</Button>}>
          <p>{t("costs.notice_change_body")}</p>
        </AlertCard>
      )}
    </>
  );
}

function RemoveDialog({ choice, target, onClose }: { choice: CostChoice; target: string; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const key = useSubmissionKey();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const go = async () => {
    setBusy(true);
    setError(null);
    const body = { reason: reason.trim() };
    try {
      await api.post(`/sku-costs/${choice.id}/remove`, body, { idempotencyKey: key.for(body) });
      costsChanged(qc);
      toast({ message: t("costs.removed_toast") });
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <ConfirmDialog open onOpenChange={(o) => !o && onClose()} title={t("costs.remove_title")} description={t("costs.remove_body", { method: methodFromText(choice), target })}
      tone="danger" confirmLabel={t("common.remove")} busy={busy} confirmDisabled={reason.trim().length < 3} onConfirm={() => void go()}>
      <div className={s.stack}>
        <TextField label={t("costs.reason")} required value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} hint={t("costs.reason_hint")} />
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      </div>
    </ConfirmDialog>
  );
}

/** Methods replaced or removed, and saved costs changed, each with its reason. Closed until opened. */
function History({ productId, replaced, targetName, skuName }: {
  productId: string; replaced: CostChoice[]; targetName: (c: CostChoice) => string; skuName: Map<string, string>;
}) {
  const [open, setOpen] = useState(false);
  const changes = useList<CostChange>("/sku-costs/changes", { product_id: productId }, { enabled: open, staleTime: 0 });
  const what = (c: CostChoice) => t(c.replacement_id ? "costs.replaced_on" : "costs.removed_on", { date: formatDate(c.replaced_at) });
  const old = (x: CostChange) => formatPaise(x.old_cogs_paise || x.old_returns_cost_paise);
  const now = (x: CostChange) => (x.new_cogs_basis === "unknown" ? t("costs.without_cost") : formatPaise(x.new_cogs_paise || x.new_returns_cost_paise));
  const methodCols: Column<CostChoice>[] = [
    { key: "target", header: t("costs.applies_to"), cell: targetName },
    { key: "method", header: t("costs.method"), cell: methodFromText },
    { key: "what", header: t("costs.what"), cell: what },
    { key: "reason", header: t("costs.reason"), cell: (c) => c.replaced_reason },
  ];
  const sku = (x: CostChange) => (x.variant_id && skuName.get(x.variant_id)) || "—";
  const costCols: Column<CostChange>[] = [
    { key: "order", header: t("costs.order"), cell: (x) => <span className={s.mono}>{orderOf(x.source_ref)}</span> },
    { key: "sku", header: t("costs.sku"), cell: (x) => <span className={s.mono}>{sku(x)}</span>, from: "lg" },
    { key: "old", header: t("costs.saved_cost"), align: "right", cell: (x) => <span className="num">{old(x)}</span> },
    { key: "new", header: t("costs.new_cost"), align: "right", cell: (x) => <span className="num">{now(x)}</span> },
    { key: "on", header: t("costs.changed_on"), cell: (x) => formatDate(x.created_at) },
    { key: "reason", header: t("costs.reason"), cell: (x) => x.reason },
  ];
  return (
    <Card title={t("costs.history")} action={<Button variant="text" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>{t(open ? "costs.history_hide" : "costs.history_show")}</Button>}>
      {open && (changes.isPending ? <SkeletonList rows={2} label={t("common.loading")} /> : changes.isError ? <ErrorPanel error={changes.error} retry={() => void changes.refetch()} /> : (
        <div className={s.stack}>
          {replaced.length + changes.items.length === 0 && <p className={s.muted}>{t("costs.history_none")}</p>}
          {replaced.length > 0 && (
            <>
              <h3>{t("costs.history_methods")}</h3>
              <DataView label={t("costs.history_methods")} rows={replaced} rowKey={(c) => c.id} columns={methodCols}
                card={(c) => ({ title: `${targetName(c)} · ${methodFromText(c)}`, meta: `${what(c)} · ${c.replaced_reason}` })} />
            </>
          )}
          {changes.items.length > 0 && (
            <>
              <h3>{t("costs.history_costs")}</h3>
              <DataView label={t("costs.history_costs")} rows={changes.items} rowKey={(x) => x.id} columns={costCols}
                card={(x) => ({ title: `${orderOf(x.source_ref)} · ${sku(x)}`, meta: `${formatDate(x.created_at)} · ${x.reason}`, side: <span className="num">{old(x)} → {now(x)}</span> })}
                hasMore={changes.hasNextPage} loadingMore={changes.isFetchingNextPage} onLoadMore={() => void changes.fetchNextPage()} total={changes.total} totalCapped={changes.totalCapped} />
            </>
          )}
        </div>
      ))}
    </Card>
  );
}
