import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { api } from "../../api/client";
import type { Count, CountSummary } from "../../api/types";
import { useDeviceLocation, useLocations, useToday } from "../../app/hooks";
import { Page } from "../../app/Page";
import { invalidate, useList } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, Card, DataView, EmptyState, SelectField, SkeletonList, StatusChip, type Column } from "../../design/components";
import { t } from "../../i18n";
import { currentPeriod, formatDateTime } from "../../lib/dates";
import s from "../screens.module.css";

/** Counts (Phase 2, 5.12): start this month's count for a location, or carry on with an open one. */
export default function CountListScreen() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const today = useToday();
  const [deviceLoc] = useDeviceLocation();
  const locs = useLocations();
  const countable = (locs.data?.items ?? []).filter((l) => l.active && (l.type === "store" || l.type === "godown"));
  const [loc, setLoc] = useState("");
  const location = loc || deviceLoc || "";
  const list = useList<CountSummary>("/counts", {});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      // Opening the same month's count again returns the open one, so this is safe to repeat.
      const c = await api.post<Count>("/counts", { location_id: location, period: currentPeriod(today) });
      invalidate(qc, "/counts", "/home");
      nav(`/counts/${c.id}`);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const columns: Column<CountSummary>[] = [
    { key: "period", header: t("count.period"), cell: (c) => c.period },
    { key: "loc", header: t("stock.location"), cell: (c) => c.location_code },
    { key: "opened", header: t("count.opened"), cell: (c) => formatDateTime(c.created_at) },
    { key: "status", header: t("count.status"), cell: (c) => <StatusChip tone={c.status === "open" ? "info" : "success"}>{t(`enums.count_status.${c.status}`)}</StatusChip> },
  ];
  return (
    <Page title={t("count.title")}>
      <Card title={t("count.start_title", { period: currentPeriod(today) })}>
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
        <div className={s.filters}>
          <SelectField label={t("stock.location")} value={location} onChange={(e) => setLoc(e.target.value)} options={countable.map((l) => ({ value: l.id, label: `${l.name} (${l.code})` }))} />
          <Button size="lg" onClick={() => void start()} loading={busy} disabled={!location}>{t("count.start")}</Button>
        </div>
        <p className={s.muted}>{t("count.start_hint")}</p>
      </Card>
      {list.isPending ? (
        <SkeletonList label={t("common.loading")} />
      ) : list.isError ? (
        <ErrorPanel error={list.error} retry={() => void list.refetch()} />
      ) : list.items.length === 0 ? (
        <EmptyState title={t("count.none")} />
      ) : (
        <DataView label={t("count.title")} rows={list.items} rowKey={(c) => c.id} columns={columns} href={(c) => `/counts/${c.id}`}
          card={(c) => ({ title: `${c.location_code} · ${c.period}`, meta: formatDateTime(c.created_at),
            side: <StatusChip tone={c.status === "open" ? "info" : "success"}>{t(`enums.count_status.${c.status}`)}</StatusChip> })}
          hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()} />
      )}
    </Page>
  );
}
