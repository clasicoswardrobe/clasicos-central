import { useState } from "react";
import { Link } from "react-router";
import type { Alert } from "../../api/types";
import { useAlerts } from "../../app/alerts";
import { Page } from "../../app/Page";
import { useList } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, EmptyState, SegmentedControl, SkeletonList, StatusChip, useToast, type Tone } from "../../design/components";
import { t } from "../../i18n";
import { formatDateTime } from "../../lib/dates";
import s from "../screens.module.css";

const TONE: Record<string, Tone> = { new_order: "info", low_stock: "warning", out_of_stock: "danger", system_check: "danger" };

/** Alerts (Phase 2, 5.14). Owner only; the open list comes from the shared poller. */
export default function AlertsScreen() {
  const [view, setView] = useState<"open" | "any">("open");
  const live = useAlerts();
  const history = useList<Alert>("/alerts", { status: "any" }, { enabled: view === "any" });
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const items = view === "open" ? live.open : history.items;
  const seen = async (a: Alert) => {
    setBusy(a.id);
    try {
      await live.markSeen(a.id);
      if (view === "any") void history.refetch();
    } catch (e) {
      toast({ message: saveErrorMessage(e), tone: "danger" });
    } finally {
      setBusy(null);
    }
  };
  const link = (a: Alert) =>
    a.alert_type === "new_order" && typeof a.payload.invoice_id === "string" ? `/invoices/${a.payload.invoice_id}`
      : a.variant_id ? `/catalogue/variants/${a.variant_id}` : null;
  const loading = view === "open" ? !live.loaded : history.isPending;
  return (
    <Page title={t("alerts.title")}>
      <SegmentedControl label={t("alerts.view")} value={view} onChange={setView}
        options={[{ value: "open", label: t("alerts.open_count", { n: live.count }) }, { value: "any", label: t("alerts.all") }]} />
      {loading ? <SkeletonList label={t("common.loading")} /> : view === "any" && history.isError ? <ErrorPanel error={history.error} retry={() => void history.refetch()} /> :
        items.length === 0 ? <EmptyState title={view === "open" ? t("alerts.none_open") : t("alerts.none")} /> : (
          <ul className={s.alertGrid} aria-label={t("alerts.title")} style={{ listStyle: "none", padding: 0, margin: 0 }}>
            {items.map((a) => {
              const to = link(a);
              return (
                <li key={a.id}>
                  <AlertCard tone={TONE[a.alert_type] ?? "info"} title={t(`enums.alert_type.${a.alert_type}`)}
                    action={a.status === "open" ? <Button variant="secondary" size="sm" loading={busy === a.id} onClick={() => void seen(a)}>{t("alerts.mark_seen")}</Button>
                      : <StatusChip>{t(`enums.alert_status.${a.status}`)}</StatusChip>}>
                    <p>{a.message}</p>
                    <p className={s.muted}>{formatDateTime(a.created_at)}{to && <> · <Link to={to}>{t("alerts.open_item")}</Link></>}</p>
                  </AlertCard>
                </li>
              );
            })}
          </ul>
        )}
      {view === "any" && history.hasNextPage && <Button variant="secondary" loading={history.isFetchingNextPage} onClick={() => void history.fetchNextPage()}>{t("list.load_more")}</Button>}
    </Page>
  );
}
