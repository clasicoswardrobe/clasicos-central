import * as RP from "@radix-ui/react-popover";
import { MoreHorizontal } from "lucide-react";
import { useState, type KeyboardEvent, type ReactNode } from "react";
import { Link } from "react-router";
import s from "./overlay.module.css";

export interface MenuItem {
  label: string;
  icon?: ReactNode;
  /** A link in the app, a plain link (tel:, mailto:, a download), or an action. */
  to?: string;
  href?: string;
  onSelect?: () => void;
  tone?: "danger";
}

/** A "•••" button that opens a short list of actions. Arrow keys move between them; Escape closes it. */
export function MenuButton({ label, items }: { label: string; items: MenuItem[] }) {
  const [open, setOpen] = useState(false);
  const move = (e: KeyboardEvent<HTMLDivElement>) => {
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
    e.preventDefault();
    const all = [...e.currentTarget.querySelectorAll<HTMLElement>("[data-menu-item]")];
    const at = all.indexOf(document.activeElement as HTMLElement);
    const next = e.key === "Home" ? 0 : e.key === "End" ? all.length - 1
      : (at + (e.key === "ArrowDown" ? 1 : -1) + all.length) % all.length;
    all[next]?.focus();
  };
  return (
    <RP.Root open={open} onOpenChange={setOpen}>
      <RP.Trigger asChild>
        <button type="button" className={s.menuTrigger} aria-label={label} title={label}>
          <MoreHorizontal size={18} aria-hidden="true" />
        </button>
      </RP.Trigger>
      <RP.Portal>
        <RP.Content className={s.menu} align="end" sideOffset={4} aria-label={label} onKeyDown={move}
          onOpenAutoFocus={(e) => { e.preventDefault(); (e.currentTarget as HTMLElement | null)?.querySelector<HTMLElement>("[data-menu-item]")?.focus(); }}>
          <ul className={s.menuList}>
            {items.map((it) => (
              <li key={it.label}>
                {it.href ? (
                  <a data-menu-item className={s.menuItem} data-tone={it.tone} href={it.href} onClick={() => setOpen(false)}>{it.icon}{it.label}</a>
                ) : it.to ? (
                  <Link data-menu-item className={s.menuItem} data-tone={it.tone} to={it.to} onClick={() => setOpen(false)}>{it.icon}{it.label}</Link>
                ) : (
                  <button data-menu-item type="button" className={s.menuItem} data-tone={it.tone}
                    onClick={() => { setOpen(false); it.onSelect?.(); }}>{it.icon}{it.label}</button>
                )}
              </li>
            ))}
          </ul>
        </RP.Content>
      </RP.Portal>
    </RP.Root>
  );
}
