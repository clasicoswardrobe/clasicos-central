import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, upload } from "../../api/client";
import type { OrdersImport } from "../../api/types";
import { Page } from "../../app/Page";
import { invalidate, useList } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import {
  AlertCard, Button, ButtonLink, Card, Checkbox, DataView, EmptyState, FileUpload, FormSection, SkeletonList, StatusChip, type Column,
} from "../../design/components";
import { t, tEnum, tn } from "../../i18n";
import { formatDate, formatDateTime } from "../../lib/dates";
import { newKey } from "../../lib/idempotency";
import { IMPORT_PATHS, ImportCounts, ProblemList, statusTone } from "./importParts";
import s from "../screens.module.css";

/**
 * Shopify orders import (design note S-2). Upload checks the file and saves nothing; Confirm adds the ready items;
 * Discard throws the check away. Past imports are listed below, each with its counts and an undo. Owner only.
 */
export default function ShopifyImportScreen() {
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [pct, setPct] = useState<number | null>(null);
  const [job, setJob] = useState<OrdersImport | null>(null);
  const [accept, setAccept] = useState(false);
  const [busy, setBusy] = useState<"commit" | "discard" | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [formKey, setFormKey] = useState(0);
  // One key per upload and per confirm: a retry after a dropped connection is never saved twice.
  const [keys, setKeys] = useState(() => ({ upload: newKey(), commit: newKey() }));

  const check = async () => {
    if (!file) return;
    setError(null);
    setPct(0);
    const form = new FormData();
    form.append("type", "shopify_orders");
    form.append("file", file);
    try {
      setJob(await upload<OrdersImport>("/imports", form, setPct, keys.upload));
      invalidate(qc, "/imports");
    } catch (e) {
      setError(e);
    } finally {
      setPct(null);
    }
  };

  const commit = async () => {
    if (!job) return;
    setBusy("commit");
    setError(null);
    try {
      setJob(await api.post<OrdersImport>(`/imports/${job.id}/commit`, { accept_failed_rows: job.rows_failed > 0 && accept }, { idempotencyKey: keys.commit }));
      invalidate(qc, ...IMPORT_PATHS);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  const reset = () => {
    setJob(null);
    setFile(null);
    setAccept(false);
    setError(null);
    setKeys({ upload: newKey(), commit: newKey() });
    setFormKey((k) => k + 1);
  };

  const discard = async () => {
    if (!job) return;
    setBusy("discard");
    setError(null);
    try {
      await api.post(`/imports/${job.id}/cancel`, { reason: t("simport.discard_reason") });
      invalidate(qc, "/imports");
      reset();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  const ready = job ? job.rows_ok + job.rows_held : 0;
  return (
    <Page title={t("simport.title")} subtitle={t("simport.subtitle")}>
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      {job?.status === "completed" ? (
        <Card title={t("simport.done_title")}>
          <ImportCounts job={job} />
          <div className={s.actions}>
            {job.rows_held > 0 && <ButtonLink to="/held-items">{t("simport.see_held")}</ButtonLink>}
            <ButtonLink to={`/sales-ledger?import_job_id=${job.id}`} variant={job.rows_held > 0 ? "secondary" : "primary"}>{t("simport.see_sales")}</ButtonLink>
            <Button variant="secondary" onClick={reset}>{t("simport.another")}</Button>
          </div>
        </Card>
      ) : job ? (
        <Card title={t("simport.preview_title")}>
          <p>{t("simport.preview_body")}</p>
          <ImportCounts job={job} />
          {job.rows_failed > 0 && (
            <FormSection title={t("simport.problems")}>
              <ProblemList jobId={job.id} />
              <Checkbox label={t("simport.accept_failed")} checked={accept} onChange={setAccept} hint={t("simport.accept_failed_hint")} />
            </FormSection>
          )}
          {ready === 0 && <AlertCard tone="info"><p>{t("simport.nothing_new")}</p></AlertCard>}
          <div className={s.actions}>
            {ready > 0 && (
              <Button onClick={() => void commit()} loading={busy === "commit"} disabled={busy !== null || (job.rows_failed > 0 && !accept)}>
                {tn("simport.confirm", ready)}
              </Button>
            )}
            <Button variant="secondary" onClick={() => void discard()} loading={busy === "discard"} disabled={busy !== null}>{t("simport.discard")}</Button>
          </div>
        </Card>
      ) : (
        <Card>
          <p>{t("simport.intro")}</p>
          <div className={s.stack} key={formKey}>
            <FileUpload label={t("simport.file")} accept=".csv,text/csv" hint={t("simport.file_hint")} maxBytes={50 * 1024 * 1024}
              chooseText={t("import.choose_csv")} upload={async (f) => { setFile(f); setKeys((k) => ({ ...k, upload: newKey() })); }}
              doneText={(name) => t("import.file_chosen", { name })} />
          </div>
          <div className={s.actions}>
            <Button onClick={() => void check()} disabled={!file} loading={pct !== null}>{pct !== null ? t("simport.checking") : t("simport.check")}</Button>
          </div>
        </Card>
      )}
      <PastImports />
    </Page>
  );
}

function PastImports() {
  const list = useList<OrdersImport>("/imports", { type: "shopify_orders" });
  const columns: Column<OrdersImport>[] = [
    { key: "when", header: t("simport.when"), cell: (j) => formatDateTime(j.created_at) },
    { key: "who", header: t("simport.who"), cell: (j) => j.created_by_name ?? "—", from: "lg" },
    { key: "period", header: t("simport.dates"), cell: (j) => (j.period_start ? `${formatDate(j.period_start)} – ${formatDate(j.period_end)}` : "—") },
    { key: "added", header: t("simport.added"), align: "right", cell: (j) => <span className="num">{j.rows_ok}</span> },
    { key: "held", header: t("simport.held"), align: "right", cell: (j) => <span className="num">{j.rows_held}</span>, from: "lg" },
    { key: "status", header: t("simport.status"), cell: (j) => <StatusChip tone={statusTone(j.status)}>{tEnum("import_status", j.status)}</StatusChip> },
  ];
  return (
    <Card title={t("simport.past")}>
      {list.isPending ? <SkeletonList rows={3} label={t("common.loading")} /> : list.isError ? <ErrorPanel error={list.error} retry={() => void list.refetch()} /> : list.items.length === 0 ? (
        <EmptyState title={t("simport.none")} />
      ) : (
        <DataView label={t("simport.past")} rows={list.items} rowKey={(j) => j.id} columns={columns} href={(j) => `/shopify-imports/${j.id}`}
          card={(j) => ({ title: formatDateTime(j.created_at), meta: [j.period_start ? `${formatDate(j.period_start)} – ${formatDate(j.period_end)}` : null, tn("simport.n_added", j.rows_ok)].filter(Boolean).join(" · "),
            side: <StatusChip tone={statusTone(j.status)}>{tEnum("import_status", j.status)}</StatusChip> })}
          hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()} total={list.total} totalCapped={list.totalCapped} />
      )}
    </Card>
  );
}
