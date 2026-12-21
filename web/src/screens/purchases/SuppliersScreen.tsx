import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Ban, Check, Clock, FileDown, FilePlus2, Mail, Pencil, Phone, Plus, ReceiptText, RotateCcw, Wallet } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api } from "../../api/client";
import type { Page as P, Supplier, SupplierSummary } from "../../api/types";
import { initials } from "../../app/Layout";
import { useAuth } from "../../app/auth";
import { useDebounced } from "../../app/hooks";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, fieldErrors, saveErrorMessage } from "../../app/states";
import {
  AlertCard, Button, ButtonLink, ConfirmDialog, DataView, Dialog, EmptyState, MenuButton, SegmentedControl, SelectField, Skeleton,
  SkeletonList, StatusChip, TextField, Toggle, useToast, type Column, type MenuItem,
} from "../../design/components";
import { t, tn } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatPhone, gstinState, stateLabel, stateName, STATE_OPTIONS } from "../../lib/states";
import { StatCard, StatRow, apiHref } from "../common/StatCard";
import st from "../common/list.module.css";
import s from "../screens.module.css";
import sp from "./suppliers.module.css";

type Tab = "all" | "active" | "pending" | "inactive";
type Payable = "" | "due" | "overdue" | "settled";
const NUM = new Intl.NumberFormat("en-IN");
const PCT = new Intl.NumberFormat("en-IN", { style: "percent", maximumFractionDigits: 0 });

function placeName(r: Supplier): string {
  const state = r.state_code ? stateLabel(r.state_code) : "";
  return r.city && state ? t("supplier.city_state", { city: r.city, state }) : r.city || state;
}

/** What is owed to the supplier: settled, owed (with the next due date) or overdue. Owner sees the amount. */
function PayableCell({ r, isOwner }: { r: Supplier; isOwner: boolean }) {
  if (r.payable_state === "settled" || !r.payable_state) {
    return <StatusChip tone="success" icon={<Check size={14} aria-hidden="true" />}>{t("supplier.settled")}</StatusChip>;
  }
  const overdue = r.payable_state === "overdue";
  return (
    <span className={st.stack}>
      {isOwner && <strong className={`num ${sp.nowrap} ${overdue ? sp.owedOverdue : sp.owed}`}>{formatPaise(r.payable_paise ?? 0)}</strong>}
      {overdue
        ? <StatusChip tone="danger" icon={<AlertTriangle size={14} aria-hidden="true" />}>{tn("supplier.overdue_n", r.overdue_bills ?? 0)}</StatusChip>
        : <StatusChip tone="warning" icon={<Clock size={14} aria-hidden="true" />}>
            {r.next_due_date ? t("supplier.due_on", { date: formatDate(r.next_due_date) }) : tn("supplier.unpaid_n", r.unpaid_bills ?? 0)}
          </StatusChip>}
    </span>
  );
}

function Categories({ r }: { r: Supplier }) {
  const cats = r.categories ?? [];
  if (cats.length === 0) return null;
  return (
    <span className={sp.cats} title={cats.map((c) => c.name).join(t("common.list_sep"))}>
      <span className={st.tag}>{cats[0]?.name}</span>
      {cats.length > 1 && <span className={st.sub}>{t("supplier.more_categories", { count: cats.length - 1 })}</span>}
    </span>
  );
}

/** Suppliers (Phase 2, 5.9): who you buy from, what you buy, and what you owe them. Money is owner-only. */
export default function SuppliersScreen() {
  const { isOwner } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Tab | null) ?? "all";
  const setTab = (next: Tab) => { setSelected(new Set()); setParams(next === "all" ? {} : { tab: next }, { replace: true }); };
  const [q, setQ] = useState("");
  const [state, setState] = useState("");
  const [category, setCategory] = useState("");
  const [payable, setPayable] = useState<Payable>("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [editing, setEditing] = useState<Supplier | "new" | null>(null);
  const [deactivating, setDeactivating] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);

  const filters = {
    q: useDebounced(q.trim(), 250) || undefined,
    state_code: state || undefined,
    category_id: category || undefined,
    payable: payable || (tab === "pending" ? "pending" : undefined),
    status: tab === "active" || tab === "inactive" ? tab : undefined,
  };
  const list = useItem<P<Supplier>>("/suppliers", filters);
  const summary = useItem<SupplierSummary>("/suppliers/summary");
  const sm = summary.data;
  const rows = list.data?.items ?? [];
  const chosen = rows.filter((r) => selected.has(r.id));

  const setActive = async (ids: string[], active: boolean) => {
    setBusy(true);
    try {
      const r = await api.post<{ updated: number }>("/suppliers/bulk", { ids, active });
      invalidate(qc, "/suppliers");
      setSelected(new Set());
      toast({ message: tn("supplier.updated_toast", r.updated) });
    } catch (e) {
      toast({ message: saveErrorMessage(e), tone: "danger" });
    } finally {
      setBusy(false);
      setDeactivating(null);
    }
  };

  const menu = (r: Supplier): MenuItem[] => [
    ...(r.phone ? [{ label: t("supplier.call"), icon: <Phone size={16} aria-hidden="true" />, href: `tel:${r.phone}` }] : []),
    ...(r.email ? [{ label: t("supplier.send_email"), icon: <Mail size={16} aria-hidden="true" />, href: `mailto:${r.email}` }] : []),
    { label: t("supplier.bills"), icon: <ReceiptText size={16} aria-hidden="true" />, to: `/purchases?supplier=${r.id}` },
    ...(isOwner && r.payable_state && r.payable_state !== "settled"
      ? [{ label: t("supplier.pay_bills"), icon: <Wallet size={16} aria-hidden="true" />, to: `/purchases?tab=unpaid&supplier=${r.id}` }] : []),
    ...(isOwner ? [r.active
      ? { label: t("supplier.deactivate"), icon: <Ban size={16} aria-hidden="true" />, tone: "danger" as const, onSelect: () => setDeactivating([r.id]) }
      : { label: t("supplier.reactivate"), icon: <RotateCcw size={16} aria-hidden="true" />, onSelect: () => void setActive([r.id], true) }] : []),
  ];

  const columns: Column<Supplier>[] = [
    { key: "supplier", header: t("supplier.supplier"), cell: (r) => (
      <span className={sp.who}>
        <span className={`${sp.avatar} ${sp.rowAvatar}`} aria-hidden="true">{initials(r.name)}</span>
        <span className={st.stack}>
          <span className={st.name}>{r.name}</span>
          <span className={st.meta}>
            {r.gstin && <span className={st.sku}>{r.gstin}</span>}
            {!r.active && <StatusChip icon={<Ban size={14} aria-hidden="true" />}>{t("enums.status.inactive")}</StatusChip>}
          </span>
          <span className={st.meta}>
            {(r.city || r.state_code) && <span className={st.sub}>{placeName(r)}</span>}
            <Categories r={r} />
          </span>
        </span>
      </span>
    ) },
    { key: "contact", header: t("supplier.contact"), cell: (r) => (r.contact_name || r.phone || r.email) ? (
      <span className={st.stack}>
        {r.contact_name && <span>{r.contact_name}</span>}
        {r.phone && <a className={`${st.sub} ${sp.contactLink} num`} href={`tel:${r.phone}`} onClick={(e) => e.stopPropagation()}>{formatPhone(r.phone)}</a>}
        {r.email && <a className={`${st.sub} ${sp.contactLink} ${sp.email}`} title={r.email} href={`mailto:${r.email}`} onClick={(e) => e.stopPropagation()}>{r.email}</a>}
      </span>
    ) : <span className={st.sub}>{t("supplier.no_contact")}</span>, from: "lg" },
    { key: "purchases", header: t("supplier.purchases"), cell: (r) => r.bills_count ? (
      <span className={st.stack}>
        {isOwner
          ? <strong className={`num ${sp.nowrap}`}>{formatPaise(r.total_purchases_paise ?? 0)}</strong>
          : <span className={sp.nowrap}>{tn("supplier.bills_n", r.bills_count)}</span>}
        <span className={st.sub}>
          {isOwner && `${tn("supplier.bills_n", r.bills_count)} · `}
          {r.last_purchase_date && t("supplier.last_bill", { date: formatDate(r.last_purchase_date) })}
        </span>
      </span>
    ) : <span className={st.sub}>{t("supplier.no_purchases")}</span> },
    { key: "payable", header: t("supplier.payable"), cell: (r) => <PayableCell r={r} isOwner={isOwner} /> },
    { key: "actions", header: <span className="visually-hidden">{t("common.actions")}</span>, align: "right", cell: (r) => (
      <span className={st.rowActions} onClick={(e) => e.stopPropagation()}>
        {isOwner && r.active && (
          <ButtonLink to={`/purchases/new?supplier=${r.id}`} variant="secondary" size="sm" title={t("supplier.new_purchase")}
            icon={<FilePlus2 size={16} aria-hidden="true" />} aria-label={t("supplier.new_purchase_named", { name: r.name })}>
            <span className={sp.wideOnly}>{t("supplier.new_purchase")}</span>
          </ButtonLink>
        )}
        {isOwner && (
          <button type="button" className={st.iconAction} onClick={() => setEditing(r)} aria-label={t("supplier.edit_named", { name: r.name })} title={t("common.edit")}>
            <Pencil size={18} aria-hidden="true" />
          </button>
        )}
        <MenuButton label={t("supplier.more_named", { name: r.name })} items={menu(r)} />
      </span>
    ) },
  ];

  const tabs: { value: Tab; label: string }[] = [
    { value: "all", label: sm ? t("supplier.tab_all", { count: NUM.format(sm.total) }) : t("stock.filter_all") },
    { value: "active", label: sm ? t("supplier.tab_active", { count: NUM.format(sm.active) }) : t("enums.status.active") },
    { value: "pending", label: sm ? t("supplier.tab_pending", { count: NUM.format(sm.pending) }) : t("supplier.payable") },
    { value: "inactive", label: sm ? t("supplier.tab_inactive", { count: NUM.format(sm.inactive) }) : t("enums.status.inactive") },
  ];
  const exportFilters = { ...filters, q: q.trim() || undefined };

  return (
    <Page title={t("supplier.title")}
      subtitle={sm ? t("supplier.subtitle", { total: NUM.format(sm.total), active: NUM.format(sm.active) }) : undefined}
      actions={isOwner && (
        <>
          <a className={`${st.linkButton} ${st.collapse}`} href={apiHref("/exports/suppliers", exportFilters)} download title={t("supplier.export_csv")}>
            <FileDown size={18} aria-hidden="true" />
            <span className={st.linkText}>{t("supplier.export_csv")}</span>
          </a>
          <Button icon={<Plus size={18} aria-hidden="true" />} onClick={() => setEditing("new")}>{t("supplier.new")}</Button>
        </>
      )}>
      {summary.isPending ? <Skeleton height={96} /> : sm && (
        <StatRow>
          <StatCard label={t("supplier.stat_total")} value={NUM.format(sm.total)}
            sub={t("supplier.stat_total_sub", { active: NUM.format(sm.active), inactive: NUM.format(sm.inactive) })} />
          {isOwner ? (
            <StatCard label={t("supplier.stat_payable")} value={formatPaise(sm.payable_total_paise ?? 0)} tone={sm.overdue_bills ? "danger" : undefined}
              sub={sm.unpaid_bills === 0
                ? <StatusChip tone="success" icon={<Check size={14} aria-hidden="true" />}>{t("supplier.stat_payable_none")}</StatusChip>
                : sm.overdue_bills
                  ? <StatusChip tone="danger" icon={<AlertTriangle size={14} aria-hidden="true" />}>{tn("supplier.overdue_n", sm.overdue_bills)}</StatusChip>
                  : tn("supplier.unpaid_n", sm.unpaid_bills)}
              foot={sm.unpaid_bills > 0 && <Link to="/purchases?tab=unpaid">{t("supplier.stat_payable_pay")}</Link>} />
          ) : (
            <StatCard label={t("supplier.stat_pending")} value={NUM.format(sm.pending)} sub={tn("supplier.stat_pending_sub", sm.unpaid_bills)} />
          )}
          {isOwner && (
            <StatCard label={t("supplier.stat_month")} value={formatPaise(sm.month_purchases_paise ?? 0)} sub={tn("supplier.stat_month_sub", sm.month_bills)} />
          )}
          {isOwner && (
            <StatCard label={t("supplier.stat_top")} value={sm.top_category?.name ?? "—"}
              sub={sm.top_category ? t("supplier.stat_top_sub", { pct: PCT.format(sm.top_category.share) }) : t("supplier.stat_top_none")} />
          )}
        </StatRow>
      )}
      <div className={st.toolbar}>
        <TextField className={st.search} label={t("supplier.search")} hideLabel type="search" value={q} onChange={(e) => setQ(e.target.value)}
          placeholder={t("supplier.search_placeholder")} />
        <SelectField className={st.select} label={t("supplier.state")} hideLabel value={state} onChange={(e) => setState(e.target.value)}
          options={[{ value: "", label: t("supplier.all_states") }, ...(sm?.states ?? []).map((c) => ({ value: c, label: stateLabel(c) }))]} />
        <SelectField className={st.select} label={t("supplier.category")} hideLabel value={category} onChange={(e) => setCategory(e.target.value)}
          options={[{ value: "", label: t("supplier.all_categories") }, ...(sm?.categories ?? []).map((c) => ({ value: c.id, label: c.name }))]} />
        <SelectField className={st.select} label={t("supplier.payable")} hideLabel value={payable} onChange={(e) => setPayable(e.target.value as Payable)}
          options={[
            { value: "", label: t("supplier.all_payable") },
            { value: "due", label: t("supplier.payable_due") },
            { value: "overdue", label: t("supplier.payable_overdue") },
            { value: "settled", label: t("supplier.payable_settled") },
          ]} />
      </div>
      <SegmentedControl<Tab> label={t("supplier.tabs")} value={tab} onChange={setTab} options={tabs} />
      {isOwner && chosen.length > 0 && (
        <div className={st.bulkBar} role="region" aria-label={tn("supplier.selected_n", chosen.length)}>
          <strong>{tn("supplier.selected_n", chosen.length)}</strong>
          <span className={st.bulkActions}>
            <a className={st.linkButton} href={apiHref("/exports/suppliers", { ids: chosen.map((r) => r.id) })} download>
              <FileDown size={18} aria-hidden="true" />
              {t("supplier.export_selected")}
            </a>
            {chosen.some((r) => r.active) && (
              <Button size="sm" variant="secondary" onClick={() => setDeactivating(chosen.filter((r) => r.active).map((r) => r.id))}>{t("supplier.deactivate_selected")}</Button>
            )}
            {chosen.some((r) => !r.active) && (
              <Button size="sm" variant="secondary" loading={busy} onClick={() => void setActive(chosen.filter((r) => !r.active).map((r) => r.id), true)}>{t("supplier.reactivate_selected")}</Button>
            )}
            <Button size="sm" variant="text" onClick={() => setSelected(new Set())}>{t("supplier.clear_selection")}</Button>
          </span>
        </div>
      )}
      {list.isPending ? <SkeletonList label={t("common.loading")} /> : list.isError ? <ErrorPanel error={list.error} retry={() => void list.refetch()} /> :
        rows.length === 0 ? (
          <EmptyState title={filters.q || state || category || payable || tab !== "all" ? t("common.no_matches") : t("supplier.none")}
            action={isOwner && tab === "all" && <Button onClick={() => setEditing("new")}>{t("supplier.new")}</Button>} />
        ) : (
          <DataView label={t("supplier.title")} rows={rows} rowKey={(r) => r.id} columns={columns} href={(r) => `/purchases?supplier=${r.id}`}
            selection={isOwner ? { selected, onChange: setSelected, rowLabel: (r) => t("supplier.select_row", { name: r.name }) } : undefined}
            card={(r) => ({
              leading: <span className={sp.avatar} aria-hidden="true">{initials(r.name)}</span>,
              title: r.name,
              meta: [r.contact_name, r.city ?? (r.state_code && stateLabel(r.state_code)), r.categories?.[0]?.name].filter(Boolean).join(" · "),
              side: <PayableCell r={r} isOwner={isOwner} />,
            })}
            total={sm?.total} />
        )}
      {editing && <SupplierDialog existing={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
      {deactivating && (
        <ConfirmDialog open onOpenChange={(o) => !o && setDeactivating(null)} title={tn("supplier.deactivate_title", deactivating.length)}
          description={t("supplier.deactivate_body")} confirmLabel={t("supplier.deactivate")} tone="danger" busy={busy}
          onConfirm={() => void setActive(deactivating, false)} />
      )}
    </Page>
  );
}

function SupplierDialog({ existing, onClose }: { existing: Supplier | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(existing?.name ?? "");
  const [contact, setContact] = useState(existing?.contact_name ?? "");
  const [gstin, setGstin] = useState(existing?.gstin ?? "");
  const [state, setState] = useState(existing?.state_code ?? "");
  const [city, setCity] = useState(existing?.city ?? "");
  const [phone, setPhone] = useState(existing?.phone ?? "");
  const [email, setEmail] = useState(existing?.email ?? "");
  const [active, setActive] = useState(existing?.active ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const fe = fieldErrors(error);
  const g = gstinState(gstin);
  const save = async () => {
    setBusy(true);
    setError(null);
    const body = {
      name: name.trim(), contact_name: contact.trim() || null, gstin: gstin.trim().toUpperCase() || null,
      state_code: state || g.state || null, city: city.trim() || null, phone: phone.trim() || null, email: email.trim() || null,
      ...(existing ? { active } : {}),
    };
    try {
      if (existing) await api.patch(`/suppliers/${existing.id}`, body);
      else await api.post("/suppliers", body);
      invalidate(qc, "/suppliers");
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={existing ? t("supplier.edit") : t("supplier.new")}
      actions={<><Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button><Button onClick={() => void save()} loading={busy} disabled={!name.trim() || (!!gstin && !g.valid)}>{t("common.save")}</Button></>}>
      <div className={s.stack}>
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
        <TextField label={t("supplier.name")} required value={name} onChange={(e) => setName(e.target.value)} error={fe.name} />
        <TextField label={t("supplier.contact_name")} value={contact} onChange={(e) => setContact(e.target.value)} error={fe.contact_name} />
        <TextField label={t("supplier.phone")} inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} error={fe.phone} />
        <TextField label={t("supplier.email")} type="email" inputMode="email" value={email} onChange={(e) => setEmail(e.target.value)} error={fe.email} />
        <TextField label={t("supplier.gstin")} value={gstin} onChange={(e) => setGstin(e.target.value.toUpperCase())} maxLength={15}
          error={gstin && !g.valid ? t("location.gstin_invalid") : fe.gstin} hint={g.state ? t("location.gstin_state", { state: stateName(g.state) }) : undefined} />
        <SelectField label={t("supplier.state")} value={state || g.state || ""} onChange={(e) => setState(e.target.value)} options={STATE_OPTIONS} placeholder={t("common.not_set")} />
        <TextField label={t("supplier.city")} value={city} onChange={(e) => setCity(e.target.value)} hint={t("supplier.city_hint")} error={fe.city} />
        {existing && <Toggle label={t("supplier.active")} checked={active} onChange={setActive} />}
      </div>
    </Dialog>
  );
}
