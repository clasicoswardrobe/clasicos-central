import { Paperclip, Plus } from "lucide-react";
import { useState } from "react";
import type { Expense, ExpenseCategory, Page as P } from "../../api/types";
import { useToday } from "../../app/hooks";
import { Page } from "../../app/Page";
import { useItem, useList } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import { ButtonLink, DataView, DateRangePicker, EmptyState, SelectField, SkeletonList, type Column } from "../../design/components";
import { t } from "../../i18n";
import { formatDate, presetRange } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import s from "../screens.module.css";

/** Expenses and income (Phase 2, 5.13). Owner only. */
export default function ExpenseListScreen() {
  const today = useToday();
  const [range, setRange] = useState(() => presetRange("this_month", today));
  const [category, setCategory] = useState("");
  const cats = useItem<P<ExpenseCategory>>("/expense-categories");
  const list = useList<Expense>("/expenses", { from: range.from, to: range.to, category_id: category || undefined });
  const total = list.items.reduce((a, e) => a + (e.category_type === "income" ? -e.total_paise : e.total_paise), 0);
  const columns: Column<Expense>[] = [
    { key: "date", header: t("expense.date"), cell: (e) => formatDate(e.expense_date) },
    { key: "cat", header: t("expense.category"), cell: (e) => e.category_name ?? "" },
    { key: "vendor", header: t("expense.vendor"), cell: (e) => e.vendor_name ?? "", from: "lg" },
    { key: "scope", header: t("expense.scope"), cell: (e) => t(`enums.scope.${e.scope}`), from: "lg" },
    { key: "bill", header: t("expense.bill"), cell: (e) => (e.bill_attachment_id ? <Paperclip size={16} aria-label={t("expense.has_bill")} /> : null) },
    { key: "total", header: t("expense.total"), align: "right", cell: (e) => (e.category_type === "income" ? t("expense.income_amount", { amount: formatPaise(e.total_paise) }) : formatPaise(e.total_paise)) },
  ];
  return (
    <Page title={t("expense.list_title")} actions={<ButtonLink to="/expenses/new" icon={<Plus size={18} aria-hidden="true" />}>{t("expense.new")}</ButtonLink>}>
      <div className={s.filters}>
        <SelectField label={t("expense.category")} value={category} onChange={(e) => setCategory(e.target.value)} placeholder={t("common.all")}
          options={(cats.data?.items ?? []).map((c) => ({ value: c.id, label: c.name }))} />
      </div>
      <DateRangePicker label={t("dates.range")} value={range} onChange={setRange} today={today} />
      {list.isPending ? (
        <SkeletonList label={t("common.loading")} />
      ) : list.isError ? (
        <ErrorPanel error={list.error} retry={() => void list.refetch()} />
      ) : list.items.length === 0 ? (
        <EmptyState title={t("expense.none")} action={<ButtonLink to="/expenses/new">{t("expense.new")}</ButtonLink>} />
      ) : (
        <>
          <p className={s.muted}>{t("expense.shown_total", { amount: formatPaise(total) })}</p>
          <DataView label={t("expense.list_title")} rows={list.items} rowKey={(e) => e.id} columns={columns} href={(e) => `/expenses/${e.id}`}
            card={(e) => ({ title: e.category_name ?? "", meta: [formatDate(e.expense_date), e.vendor_name].filter(Boolean).join(" · "),
              side: <strong className="num">{formatPaise(e.total_paise)}</strong> })}
            hasMore={list.hasNextPage} loadingMore={list.isFetchingNextPage} onLoadMore={() => void list.fetchNextPage()} total={list.total} totalCapped={list.totalCapped} />
        </>
      )}
    </Page>
  );
}
