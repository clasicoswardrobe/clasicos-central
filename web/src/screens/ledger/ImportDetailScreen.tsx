import { useQueryClient } from "@tanstack/react-query";
import { Undo2 } from "lucide-react";
import { useState } from "react";
import { useParams } from "react-router";
import { api } from "../../api/client";
import type { OrdersImport } from "../../api/types";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import {
  AlertCard, Button, ButtonLink, Card, ConfirmDialog, DefinitionList, FormSection, SkeletonList, StatusChip, TextArea,
} from "../../design/components";
import { t, tEnum, tn } from "../../i18n";
import { formatDateTime } from "../../lib/dates";
import { IMPORT_PATHS, ImportCounts, ProblemList, statusTone } from "./importParts";
import s from "../screens.module.css";

/** One Shopify orders import: its counts, its problems, and Undo with a reason (design note S-2). Owner only. */
export default function ImportDetailScreen() {
  const { id } = useParams();
  const job = useItem<OrdersImport>(`/imports/${id}`);
  const [undoing, setUndoing] = useState(false);
  if (job.isPending) return <Page title={t("simport.detail_title")} back="/shopify-imports"><SkeletonList label={t("common.loading")} /></Page>;
  if (job.isError) return <Page title={t("simport.detail_title")} back="/shopify-imports"><ErrorPanel error={job.error} retry={() => void job.refetch()} /></Page>;
  const j = job.data;
  const removed = j.summary?.removed;
  return (
    <Page title={t("simport.detail_title")} back="/shopify-imports" subtitle={formatDateTime(j.created_at)}
      meta={<StatusChip tone={statusTone(j.status)}>{tEnum("import_status", j.status)}</StatusChip>}
      actions={j.status === "completed" ? <Button variant="secondary" icon={<Undo2 size={18} aria-hidden="true" />} onClick={() => setUndoing(true)}>{t("simport.undo")}</Button> : undefined}>
      <Card>
        <ImportCounts job={j} />
        {j.status === "completed" && (
          <div className={s.actions}>
            <ButtonLink variant="secondary" to={`/sales-ledger?import_job_id=${j.id}`}>{t("simport.see_sales")}</ButtonLink>
          </div>
        )}
      </Card>
      {j.status === "cancelled" && (
        <Card title={t("simport.undone_title")}>
          <DefinitionList items={[
            [t("simport.undone_when"), formatDateTime(j.cancelled_at)],
            [t("simport.undone_reason"), j.cancel_reason ?? "—"],
            [t("simport.undone_removed"), removed ? tn("simport.n_removed", removed.rows ?? 0) : "—"],
          ]} />
        </Card>
      )}
      {j.rows_failed > 0 && (
        <Card>
          <FormSection title={t("simport.problems")}><ProblemList jobId={j.id} /></FormSection>
        </Card>
      )}
      {undoing && <UndoDialog job={j} onClose={() => setUndoing(false)} />}
    </Page>
  );
}

function UndoDialog({ job, onClose }: { job: OrdersImport; onClose: () => void }) {
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/imports/${job.id}/cancel`, { reason: reason.trim() });
      invalidate(qc, ...IMPORT_PATHS);
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <ConfirmDialog open onOpenChange={(o) => !o && onClose()} title={t("simport.undo_title")} tone="danger" busy={busy}
      confirmLabel={t("simport.undo")} confirmDisabled={!reason.trim()} onConfirm={() => void go()}
      description={t("simport.undo_body", { added: tn("simport.n_items", job.rows_ok), held: tn("simport.n_items", job.rows_held) })}>
      <div className={s.stack}>
        <TextArea label={t("simport.undo_reason")} required value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      </div>
    </ConfirmDialog>
  );
}
