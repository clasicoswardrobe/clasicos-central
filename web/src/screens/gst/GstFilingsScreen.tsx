import { useSearchParams } from "react-router";
import type { GstFilingMonth, GstFilingYear } from "../../api/types";
import { useToday } from "../../app/hooks";
import { Page } from "../../app/Page";
import { useItem } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import { AlertCard, DataView, SelectField, SkeletonList, StatusChip, type Column } from "../../design/components";
import { t, tEnum, tn } from "../../i18n";
import { financialYear } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { filingTone, monthLabel, yearOptions } from "./gstParts";
import s from "../screens.module.css";

/** The financial year's twelve months, April to March, each with its GST filing status (docs/gst-filings-design.md). */
export default function GstFilingsScreen() {
  const today = useToday();
  const current = financialYear(today);
  const [params, setParams] = useSearchParams();
  const fy = params.get("fy") ?? current;
  const year = useItem<GstFilingYear>(`/gst-filings?fy=${fy}`);

  const status = (m: GstFilingMonth) =>
    m.started ? <StatusChip tone={filingTone(m.status)}>{tEnum("gst_filing_status", m.status)}</StatusChip> : <span className={s.muted}>{t("gstf.not_started")}</span>;
  const money = (v: number | null) => (v === null ? "—" : formatPaise(v));
  const columns: Column<GstFilingMonth>[] = [
    { key: "month", header: t("gstf.month"), cell: (m) => monthLabel(m.period) },
    { key: "status", header: t("gstf.status"), cell: status },
    { key: "tax", header: t("gstf.tax_paid"), align: "right", cell: (m) => <span className="num">{money(m.tax_paid_paise)}</span> },
    { key: "fee", header: t("gstf.late_fee"), align: "right", cell: (m) => <span className="num">{money(m.late_fee_paise)}</span>, from: "lg" },
    { key: "docs", header: t("gstf.documents"), align: "right", cell: (m) => <span className="num">{m.id ? m.documents_count : "—"}</span>, from: "lg" },
  ];

  return (
    <Page title={t("gstf.title")} subtitle={t("gstf.subtitle")}>
      <AlertCard tone="info"><p>{t("gstf.not_expense")}</p></AlertCard>
      <div className={s.formGrid}>
        <SelectField label={t("gstf.year")} value={fy} onChange={(e) => setParams(e.target.value === current ? {} : { fy: e.target.value }, { replace: true })}
          options={yearOptions(current).map((y) => ({ value: y, label: y }))} />
      </div>
      {year.isPending ? <SkeletonList label={t("common.loading")} /> : year.isError ? <ErrorPanel error={year.error} retry={() => void year.refetch()} /> : (
        <DataView label={t("gstf.title")} rows={year.data.months} rowKey={(m) => m.period} columns={columns}
          href={(m) => (m.started ? `/gst-filings/${m.period}` : "")}
          card={(m) => ({
            title: monthLabel(m.period),
            meta: m.id ? [t("gstf.tax_paid") + " " + money(m.tax_paid_paise), tn("gstf.n_documents", m.documents_count)].join(" · ") : undefined,
            side: status(m),
          })} />
      )}
    </Page>
  );
}
