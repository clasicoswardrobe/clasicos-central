import { Check, Minus, UserPlus, X } from "lucide-react";
import { useState } from "react";
import type { Customer, CustomerSegment, CustomerSummary } from "../../api/types";
import { initials } from "../../app/Layout";
import { useAuth } from "../../app/auth";
import { useDebounced } from "../../app/hooks";
import { Page } from "../../app/Page";
import { useItem, useList } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import {
  ButtonLink, DataView, EmptyState, SegmentedControl, SelectField, Skeleton, SkeletonList, StatusChip, TextField, type Column,
} from "../../design/components";
import { t, tn } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { STATES, stateLabel } from "../../lib/states";
import c from "./customers.module.css";
import { StatCard, StatRow } from "../common/StatCard";
import { VipBadge } from "./VipBadge";

const NUM = new Intl.NumberFormat("en-IN");
const PCT = new Intl.NumberFormat("en-IN", { style: "percent", maximumFractionDigits: 0 });
const STATE_FILTER = Object.entries(STATES).sort(([, a], [, b]) => a.localeCompare(b)).map(([value, label]) => ({ value, label }));

/** Customers (Phase 2, 5.5): phones masked on lists, for everyone; money only for the owner. */
export default function CustomerListScreen() {
  const { isOwner } = useAuth();
  const [q, setQ] = useState("");
  const [segment, setSegment] = useState<CustomerSegment>("all");
  const [state, setState] = useState("");
  const dq = useDebounced(q.trim(), 300);
  const summary = useItem<CustomerSummary>("/customers/summary");
  const list = useList<Customer>("/customers", { q: dq, segment: segment === "all" ? undefined : segment, state_code: state || undefined });
  const filtered = !!dq || segment !== "all" || !!state;

  const columns: Column<Customer>[] = [
    { key: "name", header: t("customer.customer"), cell: (r) => (
      <span className={c.customer}>
        <span className={c.avatar} aria-hidden="true">{initials(r.name)}</span>
        <span className={c.stack}>
          <span className={c.nameRow}>
            <span className={c.name}>{r.name}</span>
            {r.tier === "vip" && <VipBadge />}
          </span>
          <span className={`${c.sub} ${c.nowrap} num`}>{r.phone_masked}</span>
        </span>
      </span>
    ) },
    { key: "state", header: t("customer.state"), cell: (r) => <span className={c.nowrap}>{stateLabel(r.state_code)}</span>, from: "lg" },
    { key: "consent", header: t("customer.consent"), cell: (r) => <Consent value={r.marketing_consent} /> },
    { key: "orders", header: t("customer.orders"), align: "right", cell: (r) => <span className="num">{NUM.format(r.orders_count ?? 0)}</span> },
    ...(isOwner ? [{ key: "spent", header: t("customer.total_spent"), align: "right" as const,
      cell: (r: Customer) => <strong className="num">{formatPaise(r.total_spent_paise ?? 0)}</strong> }] : []),
    { key: "last", header: t("customer.last_purchase"), cell: (r) => r.last_purchase_at
      ? <span className={c.nowrap}>{formatDate(r.last_purchase_at)}</span> : <span className={`${c.sub} ${c.nowrap}`}>{t("customer.never")}</span> },
    { key: "view", header: <span className="visually-hidden">{t("common.actions")}</span>, align: "right", cell: (r) => (
      <ButtonLink to={`/customers/${r.id}`} variant="secondary" size="sm" aria-label={t("customer.view_named", { name: r.name })}>
        {t("customer.view")}
      </ButtonLink>
    ) },
  ];

  const sm = summary.data;
  const pct = (n: number) => (sm && sm.total ? t("customer.of_total", { pct: PCT.format(n / sm.total) }) : "");
  return (
    <Page title={t("customer.list_title")}
      subtitle={sm ? t("customer.subtitle", { total: NUM.format(sm.total), new: NUM.format(sm.new), days: sm.new_days }) : undefined}
      actions={<ButtonLink to="/customers/new" icon={<UserPlus size={18} aria-hidden="true" />}>{t("customer.new")}</ButtonLink>}>
      {summary.isPending ? <Skeleton height={96} /> : sm && (
        <StatRow>
          <StatCard label={t("customer.stat_total")} value={NUM.format(sm.total)}
            sub={`${tn("customer.new_n", sm.new, { days: sm.new_days })} · ${t("customer.vip_n", { count: NUM.format(sm.vip) })}`} />
          <StatCard label={t("customer.stat_active")} value={NUM.format(sm.active)} sub={`${t("customer.stat_active_sub", { days: sm.active_days })} · ${pct(sm.active)}`} />
          <StatCard label={t("customer.stat_opted_in")} value={NUM.format(sm.opted_in)} sub={pct(sm.opted_in)} />
          {isOwner && <StatCard label={t("customer.stat_avg")} value={sm.avg_spent_paise != null ? formatPaise(sm.avg_spent_paise) : "—"} sub={t("customer.stat_avg_sub")} />}
        </StatRow>
      )}
      <div className={c.toolbar}>
        <SegmentedControl label={t("customer.segments")} value={segment} onChange={setSegment}
          options={[
            { value: "all", label: t("customer.seg_all") },
            { value: "active", label: t("customer.seg_active") },
            { value: "new", label: t("customer.seg_new") },
            { value: "opted_in", label: t("customer.seg_opted_in") },
            { value: "vip", label: t("customer.seg_vip") },
          ]} />
        <div className={c.filters}>
          <TextField className={c.search} label={t("customer.search")} hideLabel type="search" value={q}
            onChange={(e) => setQ(e.target.value)} placeholder={t("customer.search_placeholder")} />
          <SelectField className={c.state} label={t("customer.state")} hideLabel value={state} onChange={(e) => setState(e.target.value)}
            options={[{ value: "", label: t("customer.all_states") }, ...STATE_FILTER]} />
        </div>
      </div>
      {segment === "vip" && sm && <p className={c.sub}>{t("customer.vip_hint", { amount: formatPaise(sm.vip_spend_paise) })}</p>}
      {list.isPending ? (
        <SkeletonList label={t("common.loading")} />
      ) : list.isError ? (
        <ErrorPanel error={list.error} retry={() => void list.refetch()} />
      ) : list.items.length === 0 ? (
        <EmptyState title={filtered ? t("common.no_matches") : t("customer.none_title")} action={<ButtonLink to="/customers/new">{t("customer.new")}</ButtonLink>} />
      ) : (
        <DataView label={t("customer.list_title")} rows={list.items} rowKey={(r) => r.id} columns={columns} href={(r) => `/customers/${r.id}`}
          card={(r) => ({
            title: r.tier === "vip" ? `${r.name} · ${t("customer.vip")}` : r.name,
            meta: [r.phone_masked, r.state_code && stateLabel(r.state_code), tn("customer.orders_n", r.orders_count ?? 0)].filter(Boolean).join(" · "),
            side: isOwner ? <strong className="num">{formatPaise(r.total_spent_paise ?? 0)}</strong> : undefined,
          })}
          hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()}
          total={list.total} totalCapped={list.totalCapped} />
      )}
    </Page>
  );
}

/** Marketing consent as a labelled chip with an icon, so it never relies on colour. */
function Consent({ value }: { value: Customer["marketing_consent"] }) {
  if (value === "yes") return <StatusChip tone="success" icon={<Check size={14} aria-hidden="true" />}>{t("customer.consent_yes")}</StatusChip>;
  if (value === "no") return <StatusChip tone="danger" icon={<X size={14} aria-hidden="true" />}>{t("customer.consent_no")}</StatusChip>;
  return <StatusChip icon={<Minus size={14} aria-hidden="true" />}>{t("customer.consent_not_asked")}</StatusChip>;
}
