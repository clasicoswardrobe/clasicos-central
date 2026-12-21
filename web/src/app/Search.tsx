import { FileText, Package, Search as SearchIcon, Tag, User } from "lucide-react";
import { useEffect, useId, useState, type KeyboardEvent, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { api } from "../api/client";
import type { SearchResult } from "../api/types";
import { Dialog } from "../design/components";
import { t } from "../i18n";
import { formatPaise } from "../lib/money";
import { formatQty } from "../lib/qty";
import { useDebounced, useDeviceLocation } from "./hooks";
import s from "./layout.module.css";

interface Hit {
  key: string;
  to: string;
  icon: ReactNode;
  title: string;
  sub: string;
  group: string;
}

const mac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

/** Flatten /search into one list, grouped: invoices, items (variants), customers, products. */
function hits(r: SearchResult | null): Hit[] {
  if (!r) return [];
  return [
    ...(r.invoices ?? []).map((i) => ({ key: `i${i.id}`, to: `/invoices/${i.id}`, icon: <FileText size={18} aria-hidden="true" />, group: t("search.invoices"),
      title: i.invoice_number, sub: [i.customer_name ?? t("invoice.walk_in"), formatPaise(i.total_paise)].join(" · ") })),
    ...(r.variants ?? []).map((v) => ({ key: `v${v.id}`, to: `/catalogue/variants/${v.id}`, icon: <Tag size={18} aria-hidden="true" />, group: t("search.items"),
      title: v.product_name, sub: [v.sku, formatPaise(v.selling_price_paise), t("search.in_stock", { qty: formatQty(v.qty_on_hand) })].join(" · ") })),
    ...(r.customers ?? []).map((c) => ({ key: `c${c.id}`, to: `/customers/${c.id}`, icon: <User size={18} aria-hidden="true" />, group: t("search.customers"),
      title: c.name, sub: c.phone_masked ?? "" })),
    ...(r.products ?? []).map((p) => ({ key: `p${p.id}`, to: `/catalogue/products/${p.id}`, icon: <Package size={18} aria-hidden="true" />, group: t("search.products"),
      title: p.name, sub: t("search.variants_n", { count: String(p.variant_count) }) })),
  ];
}

/**
 * Search everything from any screen: the field in the top bar (or ⌘K / Ctrl+K) opens a box that searches
 * invoices, items, customers and products as you type. Arrow keys move through the results; Enter opens one.
 */
export function GlobalSearch() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const on = (e: globalThis.KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen(true);
      }
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, []);
  return (
    <>
      <button type="button" className={s.searchButton} onClick={() => setOpen(true)} aria-label={t("search.open")} aria-keyshortcuts={mac ? "Meta+K" : "Control+K"}>
        <SearchIcon size={18} aria-hidden="true" />
        <span className={s.searchHint}>{t("search.placeholder")}</span>
        <kbd className={s.searchKey}>{mac ? t("search.key_mac") : t("search.key_other")}</kbd>
      </button>
      {open && <SearchDialog onClose={() => setOpen(false)} />}
    </>
  );
}

function SearchDialog({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const [deviceLoc] = useDeviceLocation();
  const [q, setQ] = useState("");
  const [result, setResult] = useState<SearchResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [active, setActive] = useState(0);
  const term = useDebounced(q.trim(), 200);
  const listId = useId();
  useEffect(() => {
    if (term.length < 2) {
      setResult(null);
      return;
    }
    let live = true;
    setBusy(true);
    setFailed(false);
    api.get<SearchResult>("/search", { q: term, limit: 5, location_id: deviceLoc ?? undefined })
      .then((r) => live && (setResult(r), setActive(0)))
      .catch(() => live && setFailed(true))
      .finally(() => live && setBusy(false));
    return () => { live = false; };
  }, [term, deviceLoc]);
  const list = hits(result);
  const go = (h: Hit | undefined) => {
    if (!h) return;
    onClose();
    navigate(h.to);
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (list.length) setActive((a) => (a + (e.key === "ArrowDown" ? 1 : -1) + list.length) % list.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      go(list[active]);
    }
  };
  const status = term.length < 2 ? t("search.type_more") : busy && !result ? t("common.loading") : failed ? t("search.failed")
    : list.length === 0 ? t("search.nothing", { q: term }) : t("search.found_n", { count: String(list.length) });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("search.title")}>
      <div className={s.searchBox}>
        <SearchIcon size={18} aria-hidden="true" className={s.searchBoxIcon} />
        <input autoFocus type="search" className={s.searchInput} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey}
          placeholder={t("search.placeholder")} aria-label={t("search.title")} role="combobox" aria-expanded={list.length > 0}
          aria-controls={listId} aria-autocomplete="list" aria-activedescendant={list[active] ? `${listId}-${active}` : undefined} />
      </div>
      <p className={s.searchStatus} role="status">{status}</p>
      <ul id={listId} role="listbox" aria-label={t("search.results")} className={s.searchResults}>
        {list.map((h, i) => (
          <li key={h.key} id={`${listId}-${i}`} role="option" aria-selected={i === active}
            className={`${s.searchHit} ${i === active ? s.searchHitActive : ""}`}
            onMouseEnter={() => setActive(i)} onClick={() => go(h)}>
            {(i === 0 || list[i - 1]!.group !== h.group) && <span className={s.searchGroup}>{h.group}</span>}
            <span className={s.searchRow}>
              <span className={s.searchIcon}>{h.icon}</span>
              <span className={s.searchText}>
                <span className={s.searchTitle}>{h.title}</span>
                <span className={s.searchSub}>{h.sub}</span>
              </span>
            </span>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
