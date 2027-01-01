import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, type ApiError } from "../../api/client";
import type { ProductCostPage, ProductCostRow } from "../../api/types";
import { useDebounced } from "../../app/hooks";
import { Page } from "../../app/Page";
import { ErrorPanel } from "../../app/states";
import { Button, DataView, EmptyState, SegmentedControl, SkeletonList, StatusChip, TextField, type Column } from "../../design/components";
import { t, tn } from "../../i18n";
import { methodFromText } from "./labels";
import { MethodDialog } from "./MethodDialog";
import { FillDialog } from "./SavedCostDialogs";
import { useFillNext, type Filling } from "./useFillNext";
import s from "../screens.module.css";
import st from "../common/list.module.css";

/**
 * Product costs (docs/phase-1b-screens-product-costs-design.md, K-1): each product's cost method and its sales
 * without a cost. Several products can be given one method at once (P-2). Owner only.
 */
export default function ProductCostsScreen() {
  const [q, setQ] = useState("");
  const [show, setShow] = useState<"all" | "without">("all");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [setting, setSetting] = useState(false);
  const [filling, setFilling] = useState<Filling | null>(null);
  const fillNext = useFillNext(setFilling);
  const params = useDebounced({ q: q.trim() || undefined, without_cost: show === "without" || undefined, limit: 200 }, 250);
  const list = useInfiniteQuery<ProductCostPage, ApiError>({
    queryKey: ["/sku-costs", "list", params],
    queryFn: ({ pageParam, signal }) => api.get<ProductCostPage>("/sku-costs", { ...params, cursor: pageParam as string | undefined }, { signal }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    staleTime: 0, // purchases, imports and returns change these figures too
  });
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const head = list.data?.pages[0];
  const chosen = items.filter((p) => selected.has(p.id));
  const method = (p: ProductCostRow) => (p.choice ? methodFromText(p.choice) : <span className={s.muted}>{t("costs.not_chosen")}</span>);
  const without = (p: ProductCostRow) => (p.sales_without_cost ? <StatusChip tone="warning">{tn("costs.without_n", p.sales_without_cost)}</StatusChip> : null);
  const columns: Column<ProductCostRow>[] = [
    { key: "product", header: t("costs.product"), cell: (p) => p.name, after: (p) => p.status === "archived" && <> <StatusChip>{t("enums.status.archived")}</StatusChip></> },
    { key: "method", header: t("costs.method"), cell: method },
    { key: "without", header: t("costs.without_count"), cell: (p) => without(p) ?? "—" },
  ];
  return (
    <Page title={t("costs.title")} subtitle={t("costs.subtitle")}>
      <div className={st.toolbar}>
        <TextField className={st.search} label={t("costs.search")} hideLabel type="search" value={q} placeholder={t("costs.search_placeholder")}
          onChange={(e) => { setSelected(new Set()); setQ(e.target.value); }} />
        <SegmentedControl label={t("costs.show")} value={show} onChange={(v) => { setSelected(new Set()); setShow(v); }}
          options={[{ value: "all", label: t("costs.show_all") }, { value: "without", label: t("costs.show_without") }]} />
      </div>
      {chosen.length > 0 && (
        <div className={st.bulkBar} role="region" aria-label={tn("costs.selected_n", chosen.length)}>
          <strong>{tn("costs.selected_n", chosen.length)}</strong>
          <span className={st.bulkActions}>
            <Button size="sm" onClick={() => setSetting(true)}>{t("costs.set_method")}</Button>
            <Button size="sm" variant="text" onClick={() => setSelected(new Set())}>{t("costs.clear_selection")}</Button>
          </span>
        </div>
      )}
      {list.isPending ? <SkeletonList label={t("common.loading")} /> : list.isError ? <ErrorPanel error={list.error} retry={() => void list.refetch()} /> : items.length === 0 ? (
        show === "without" && !params.q ? <EmptyState title={t("costs.none_without")} /> : <EmptyState title={t("costs.none")}>{t("costs.none_body")}</EmptyState>
      ) : (
        <DataView label={t("costs.title")} rows={items} rowKey={(p) => p.id} columns={columns} href={(p) => `/product-costs/${p.id}`}
          selection={{ selected, onChange: setSelected, rowLabel: (p) => t("costs.select_row", { name: p.name }) }}
          card={(p) => ({ title: p.name, meta: method(p), side: without(p) })}
          hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()} total={head?.total_estimate} totalCapped={head?.total_is_capped} />
      )}
      {setting && (
        <MethodDialog target={{ kind: "several", ids: chosen.map((p) => p.id) }} first averageOn={head?.average_cost_enabled ?? false} onClose={() => setSetting(false)}
          onSaved={(ids, message) => { setSetting(false); setSelected(new Set()); if (ids.length) void fillNext({ product_ids: ids }, message); }} />
      )}
      {filling && <FillDialog {...filling} onClose={() => setFilling(null)} />}
    </Page>
  );
}
