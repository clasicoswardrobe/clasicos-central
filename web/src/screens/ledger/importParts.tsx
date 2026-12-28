import type { ImportProblem, OrdersImport } from "../../api/types";
import { useList } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import { DataView, SkeletonList, StatusChip, type Column, type Tone } from "../../design/components";
import { t, tn } from "../../i18n";
import { formatDate } from "../../lib/dates";
import s from "../screens.module.css";

/** Lists and counts that an import changes. */
export const IMPORT_PATHS = ["/imports", "/held-rows", "/sales-ledger", "/home"];

/** What an import found or did, in plain words (design note S-2). */
export function ImportCounts({ job }: { job: OrdersImport }) {
  const done = job.status === "completed" || job.status === "cancelled";
  const lines: [string, number, Tone][] = [
    [done ? "simport.n_added" : "simport.n_ready", job.rows_ok, "success"],
    ["simport.n_held", job.rows_held, "warning"],
    ["simport.n_not_shipped", job.summary?.skipped?.["not shipped"] ?? 0, "neutral"],
    ["simport.n_duplicate", job.rows_duplicate, "neutral"],
    ["simport.n_problems", job.rows_failed, "danger"],
  ];
  return (
    <div className={s.stack}>
      <ul className={s.stack} style={{ gap: 8, listStyle: "none", padding: 0, margin: 0 }} aria-label={t("simport.counts")}>
        {lines.map(([key, n, tone]) => (n > 0 || key === "simport.n_ready" || key === "simport.n_added") && (
          <li key={key}><StatusChip tone={n > 0 ? tone : "neutral"}>{tn(key, n)}</StatusChip></li>
        ))}
      </ul>
      {job.period_start && (
        <p className={s.muted}>{t("simport.period", { from: formatDate(job.period_start), to: formatDate(job.period_end) })}</p>
      )}
    </div>
  );
}

/** The problems found in the file, with the row each one is on, a page at a time. */
export function ProblemList({ jobId }: { jobId: string }) {
  const list = useList<ImportProblem>(`/imports/${jobId}/errors`, { limit: 50 });
  if (list.isPending) return <SkeletonList rows={3} label={t("common.loading")} />;
  if (list.isError) return <ErrorPanel error={list.error} retry={() => void list.refetch()} />;
  const columns: Column<ImportProblem>[] = [
    { key: "row", header: t("simport.row"), align: "right", cell: (p) => <span className="num">{p.row}</span> },
    { key: "message", header: t("simport.problem"), cell: (p) => p.message },
  ];
  return (
    <DataView label={t("simport.problems")} rows={list.items} rowKey={(p) => `${p.row}:${p.column ?? ""}:${p.message}`} columns={columns}
      card={(p) => ({ title: t("simport.row_n", { row: p.row }), meta: p.message })}
      hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()} />
  );
}

export function statusTone(status: OrdersImport["status"]): Tone {
  return status === "completed" ? "success" : status === "cancelled" ? "neutral" : status === "failed" ? "danger" : "info";
}
