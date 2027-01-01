import { useEffect, useRef, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { t } from "../../i18n";
import { useBreakpoint, type Breakpoint } from "../useBreakpoint";
import { Button } from "./Button";
import { CardList, CardListItem } from "./display";
import s from "./dataview.module.css";

export interface Column<T> {
  key: string;
  header: ReactNode;
  cell: (row: T) => ReactNode;
  align?: "left" | "right";
  /** Smallest breakpoint that shows this column (md shows fewer columns than lg). */
  from?: Exclude<Breakpoint, "xs" | "sm">;
  /** Shown in the first column's cell after its link, such as a copy button (a button can't sit inside the link). */
  after?: (row: T) => ReactNode;
}

interface Props<T> {
  rows: T[];
  rowKey: (row: T) => string;
  columns: Column<T>[];
  /** The phone version of a row: every table has a card list, never a sideways scroll. */
  card: (row: T) => { title: ReactNode; meta?: ReactNode; side?: ReactNode; leading?: ReactNode };
  href?: (row: T) => string;
  label: string;
  hasMore?: boolean;
  loadingMore?: boolean;
  onLoadMore?: () => void;
  total?: number;
  totalCapped?: boolean;
  /** Checkboxes for bulk actions (table only; phones act on one row at a time). */
  selection?: Selection<T>;
}

export interface Selection<T> {
  selected: ReadonlySet<string>;
  onChange: (next: Set<string>) => void;
  /** The checkbox's name for screen readers, e.g. "Select bill DT-1001". */
  rowLabel: (row: T) => string;
}

const ORDER: Breakpoint[] = ["xs", "sm", "md", "lg"];

/** A table at md and wider, and a card list below md (Phase 2, 3.1). */
export function DataView<T>({ rows, rowKey, columns, card, href, label, hasMore, loadingMore, onLoadMore, total, totalCapped, selection }: Props<T>) {
  const bp = useBreakpoint();
  const navigate = useNavigate();
  const wide = bp === "md" || bp === "lg";
  const cols = columns.filter((c) => !c.from || ORDER.indexOf(bp) >= ORDER.indexOf(c.from));
  return (
    <div className={s.wrap}>
      {wide ? (
        <div className={s.tableWrap}>
          <table className={s.table} aria-label={label}>
            <thead>
              <tr>
                {selection && (
                  <th scope="col" className={s.selectCell}>
                    <SelectAll rows={rows.map(rowKey)} selection={selection} />
                  </th>
                )}
                {cols.map((c) => (
                  <th key={c.key} scope="col" className={c.align === "right" ? s.right : undefined}>
                    {c.header}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const to = href?.(r);
                return (
                  <tr key={rowKey(r)} className={[to && s.rowLink, selection?.selected.has(rowKey(r)) && s.rowSelected].filter(Boolean).join(" ") || undefined}
                    onClick={to ? () => navigate(to) : undefined}>
                    {selection && (
                      <td className={s.selectCell} onClick={(e) => e.stopPropagation()}>
                        <label className={s.selectHit}>
                          <input type="checkbox" aria-label={selection.rowLabel(r)} checked={selection.selected.has(rowKey(r))}
                            onChange={(e) => {
                              const next = new Set(selection.selected);
                              if (e.target.checked) next.add(rowKey(r));
                              else next.delete(rowKey(r));
                              selection.onChange(next);
                            }} />
                        </label>
                      </td>
                    )}
                    {cols.map((c, i) => (
                      <td key={c.key} className={c.align === "right" ? s.right : undefined}>
                        {i === 0 && to ? (
                          <a href={to} onClick={(e) => { e.preventDefault(); navigate(to); }}>
                            {c.cell(r)}
                          </a>
                        ) : (
                          c.cell(r)
                        )}
                        {c.after?.(r)}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <CardList label={label}>
          {rows.map((r) => (
            <CardListItem key={rowKey(r)} to={href?.(r)} {...card(r)} />
          ))}
        </CardList>
      )}
      {(hasMore || total !== undefined) && (
        <div className={s.more}>
          {total !== undefined && (
            <span>
              {t(totalCapped ? "list.showing_capped" : "list.showing", {
                shown: new Intl.NumberFormat("en-IN").format(rows.length),
                total: new Intl.NumberFormat("en-IN").format(total),
              })}
            </span>
          )}
          {hasMore && (
            <Button variant="secondary" onClick={onLoadMore} loading={loadingMore} loadingLabel={t("common.loading")}>
              {t("list.load_more")}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

function SelectAll<T>({ rows, selection }: { rows: string[]; selection: Selection<T> }) {
  const ref = useRef<HTMLInputElement>(null);
  const picked = rows.filter((k) => selection.selected.has(k)).length;
  const all = rows.length > 0 && picked === rows.length;
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = picked > 0 && !all;
  }, [picked, all]);
  return (
    <label className={s.selectHit}>
      <input ref={ref} type="checkbox" aria-label={t("list.select_all")} checked={all} disabled={rows.length === 0}
        onChange={(e) => selection.onChange(e.target.checked ? new Set([...selection.selected, ...rows]) : new Set())} />
    </label>
  );
}
