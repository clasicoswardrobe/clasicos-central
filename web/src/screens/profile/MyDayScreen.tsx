import { useState } from "react";
import type { DailySummary } from "../../api/types";
import { useToday } from "../../app/hooks";
import { Page } from "../../app/Page";
import { useItem } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import { Card, DateField, DefinitionList, EmptyState, SkeletonList, StatTile } from "../../design/components";
import { t } from "../../i18n";
import { formatDate } from "../../lib/dates";
import { formatQty } from "../../lib/qty";
import s from "../screens.module.css";

/** My day (Phase 2, 5.15): what this user sent out on a day. No money. */
export default function MyDayScreen() {
  const today = useToday();
  const [date, setDate] = useState(today);
  const q = useItem<DailySummary>("/me/daily-summary", { date });
  return (
    <Page title={t("myday.title")} back="/profile">
      <DateField label={t("myday.date")} value={date} max={today} onChange={(e) => setDate(e.target.value || today)} />
      {q.isPending ? <SkeletonList rows={2} label={t("common.loading")} /> : q.isError ? <ErrorPanel error={q.error} retry={() => void q.refetch()} /> : (
        <>
          <div className={s.grid2}>
            <StatTile label={t("myday.invoices")} value={q.data.invoices_created} sub={formatDate(q.data.date)} />
            <StatTile label={t("myday.items")} value={formatQty(q.data.items_sent)} />
          </div>
          <Card title={t("myday.by_category")}>
            {Object.keys(q.data.total_items_by_category).length === 0 ? <EmptyState title={t("myday.nothing")} /> : (
              <DefinitionList items={Object.entries(q.data.total_items_by_category).map(([k, v]) => [k, formatQty(v)])} />
            )}
          </Card>
        </>
      )}
    </Page>
  );
}
