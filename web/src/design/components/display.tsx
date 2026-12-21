import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";
import type { CSSProperties, ElementType, HTMLAttributes, ReactNode } from "react";
import { Link } from "react-router";
import s from "./display.module.css";

export function Card({ children, title, action, as: As = "section", flat, className, ...rest }: HTMLAttributes<HTMLElement> & { title?: ReactNode; action?: ReactNode; as?: ElementType; flat?: boolean }) {
  return (
    <As {...rest} className={[s.card, flat && s.cardFlat, className].filter(Boolean).join(" ")}>
      {(title || action) && (
        <div className={s.cardHeader}>
          {title && <h2>{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </As>
  );
}

export function CardLink({ to, children, label }: { to: string; children: ReactNode; label?: string }) {
  return (
    <Link to={to} className={s.card} aria-label={label}>
      {children}
    </Link>
  );
}

/** One row of a card list: what phones see instead of a table. */
export function CardListItem({ title, meta, side, to, onClick, leading }: { title: ReactNode; meta?: ReactNode; side?: ReactNode; to?: string; onClick?: () => void; leading?: ReactNode }) {
  const body = (
    <>
      {leading}
      <div className={s.listMain}>
        <span className={s.listTitle}>{title}</span>
        {meta && <span className={s.listMeta}>{meta}</span>}
      </div>
      {side && <div className={s.listSide}>{side}</div>}
    </>
  );
  const inner = to ? (
    <Link to={to} className={s.listItem}>
      {body}
    </Link>
  ) : onClick ? (
    <button type="button" onClick={onClick} className={s.listItem} style={{ width: "100%", border: 0, textAlign: "left", font: "inherit", cursor: "pointer" }}>
      {body}
    </button>
  ) : (
    <div className={s.listItem}>{body}</div>
  );
  return (
    <div role="listitem" className={s.listRow}>
      {inner}
    </div>
  );
}

export function CardList({ children, label }: { children: ReactNode; label?: string }) {
  return (
    <div className={s.list} role="list" aria-label={label}>
      {children}
    </div>
  );
}

export function StatTile({ label, value, sub }: { label: ReactNode; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className={s.stat}>
      <span className={s.statLabel}>{label}</span>
      <span className={s.statValue}>{value}</span>
      {sub && <span className={s.statSub}>{sub}</span>}
    </div>
  );
}

export type Tone = "neutral" | "success" | "warning" | "danger" | "info";

/** Status is never colour alone: the chip always carries its word. */
export function StatusChip({ tone = "neutral", children, icon }: { tone?: Tone; children: ReactNode; icon?: ReactNode }) {
  return (
    <span className={`${s.chip} ${s[tone]}`}>
      {icon}
      {children}
    </span>
  );
}

const ALERT_ICONS = { success: CheckCircle2, warning: AlertTriangle, danger: XCircle, info: Info, neutral: Info };

export function AlertCard({ tone = "info", title, children, action, role }: { tone?: Tone; title?: ReactNode; children?: ReactNode; action?: ReactNode; role?: "alert" | "status" }) {
  const Icon = ALERT_ICONS[tone];
  return (
    <div className={`${s.alert} ${s[tone]}`} role={role}>
      <Icon size={20} aria-hidden="true" />
      <div className={s.alertBody}>
        {title && <strong>{title}</strong>}
        {children}
      </div>
      {action}
    </div>
  );
}

export function EmptyState({ icon, title, children, action }: { icon?: ReactNode; title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className={s.empty}>
      {icon}
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function Skeleton({ width = "100%", height = 16, style }: { width?: number | string; height?: number | string; style?: CSSProperties }) {
  return <span className={s.skeleton} style={{ width, height, ...style }} aria-hidden="true" />;
}

/** Placeholder rows while a list loads: skeletons, not spinners (Phase 2, 7.3). */
export function SkeletonList({ rows = 6, label }: { rows?: number; label: string }) {
  return (
    <div className={s.list} aria-busy="true" aria-label={label} role="status">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className={s.listItem}>
          <div className={s.listMain}>
            <Skeleton width="55%" />
            <Skeleton width="35%" height={12} />
          </div>
          <Skeleton width={72} />
        </div>
      ))}
    </div>
  );
}

export function FormSection({ title, children, grid, description }: { title?: ReactNode; children: ReactNode; grid?: boolean; description?: ReactNode }) {
  return (
    <fieldset className={s.section}>
      {title && <legend className={s.sectionTitle}>{title}</legend>}
      {description && <p className={s.statSub}>{description}</p>}
      {grid ? <div className={s.sectionGrid}>{children}</div> : children}
    </fieldset>
  );
}

export function StickyBar({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={[s.stickyBar, className].filter(Boolean).join(" ")}>{children}</div>;
}

export function Badge({ count, label }: { count: number; label: string }) {
  if (!count) return null;
  return (
    <span className={s.badge} aria-label={label}>
      {count > 99 ? "99+" : count}
    </span>
  );
}

export function DefinitionList({ items }: { items: [ReactNode, ReactNode][] }) {
  return (
    <dl className={s.dl}>
      {items.map(([k, v], i) => (
        <div key={i} style={{ display: "contents" }}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}
