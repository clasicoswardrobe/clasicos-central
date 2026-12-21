import { useState } from "react";
import { useSearchParams } from "react-router";
import type { Movement, Variant } from "../../api/types";
import { useAuth } from "../../app/auth";
import { useLocations, useToday } from "../../app/hooks";
import { Page } from "../../app/Page";
import { STALE, useItem, useList } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import { DataView, DateRangePicker, EmptyState, SelectField, SkeletonList, type Column } from "../../design/components";
import { t, tEnum } from "../../i18n";
import { formatDateTime, presetRange } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import s from "../screens.module.css";

/** The stock ledger for a variant or a location: every movement, newest first. */
export default function MovementsScreen() {
  const { isOwner } = useAuth();
  const [params] = useSearchParams();
  const variantId = params.get("variant_id") ?? "";
  const today = useToday();
  const locs = useLocations();
  const [loc, setLoc] = useState(params.get("location_id") ?? "");
  const [range, setRange] = useState(() => presetRange("this_month", today));
  const variant = useItem<Variant>(variantId ? `/variants/${variantId}` : null);
  const list = useList<Movement>("/stock/movements", { variant_id: variantId, location_id: loc, from: range.from, to: range.to }, { staleTime: STALE.stock });
  const locCode = (id: string) => locs.data?.items.find((l) => l.id === id)?.code ?? "";
  const columns: Column<Movement>[] = [
    { key: "when", header: t("stock.when"), cell: (m) => formatDateTime(m.created_at) },
    { key: "type", header: t("stock.movement"), cell: (m) => tEnum("movement", m.movement_type) },
    { key: "loc", header: t("stock.location"), cell: (m) => m.location_code ?? locCode(m.location_id) },
    { key: "reason", header: t("stock.reason"), cell: (m) => m.reason ?? "", from: "lg" },
    ...(isOwner ? ([{ key: "cost", header: t("stock.unit_cost"), align: "right", cell: (m: Movement) => formatPaise(m.unit_cost_paise), from: "lg" }] as Column<Movement>[]) : []),
    { key: "qty", header: t("stock.change"), align: "right", cell: (m) => <strong>{Number(m.qty_delta) > 0 ? "+" : ""}{formatQty(m.qty_delta)}</strong> },
  ];
  return (
    <Page title={variant.data ? t("stock.movements_for", { sku: variant.data.sku }) : t("stock.movements")} back={variantId ? `/catalogue/variants/${variantId}` : "/stock"}>
      <div className={s.filters}>
        <SelectField label={t("stock.location")} value={loc} onChange={(e) => setLoc(e.target.value)} placeholder={t("stock.all_locations")}
          options={(locs.data?.items ?? []).map((l) => ({ value: l.id, label: l.code }))} />
      </div>
      <DateRangePicker label={t("dates.range")} value={range} onChange={setRange} today={today} />
      {list.isPending ? (
        <SkeletonList label={t("common.loading")} />
      ) : list.isError ? (
        <ErrorPanel error={list.error} retry={() => void list.refetch()} />
      ) : list.items.length === 0 ? (
        <EmptyState title={t("stock.no_movements")} />
      ) : (
        <DataView label={t("stock.movements")} rows={list.items} rowKey={(m) => m.id} columns={columns}
          card={(m) => ({ title: tEnum("movement", m.movement_type), meta: `${formatDateTime(m.created_at)} · ${m.location_code ?? locCode(m.location_id)}${m.reason ? ` · ${m.reason}` : ""}`,
            side: <strong className="num">{Number(m.qty_delta) > 0 ? "+" : ""}{formatQty(m.qty_delta)}</strong> })}
          hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()} total={list.total} totalCapped={list.totalCapped} />
      )}
    </Page>
  );
}
