import { ArrowLeft, Bell } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { t } from "../i18n";
import { useAlerts } from "./alerts";
import { useAuth } from "./auth";
import { useDocumentTitle } from "./hooks";
import { Banners, initials } from "./Layout";
import { GlobalSearch } from "./Search";
import s from "./layout.module.css";

/**
 * Every screen's frame: a white header bar with the title, an optional subtitle and actions, and,
 * on the right, the owner's alert bell and the profile avatar. Status banners sit under it.
 */
export function Page({ title, subtitle, actions, back, onBack, children, meta, titleInBody }: {
  title: string;
  /** The screen shows its own heading (h1) in the page body; the bar keeps the back arrow and actions. */
  titleInBody?: boolean;
  subtitle?: ReactNode;
  actions?: ReactNode;
  back?: string;
  /** Also runs when the back arrow is used, for a view that closes without leaving its address. */
  onBack?: () => void;
  children: ReactNode;
  meta?: ReactNode;
}) {
  useDocumentTitle(title);
  const { isOwner, user } = useAuth();
  const { count } = useAlerts();
  return (
    <>
      <header className={s.topBar}>
        <div className={s.pageTitle}>
          {back && (
            <Link to={back} onClick={onBack} aria-label={t("common.back")} className={s.back}>
              <ArrowLeft size={22} aria-hidden="true" />
            </Link>
          )}
          {!titleInBody && <div className={s.titles}>
            <div className={s.titleRow}>
              <h1>{title}</h1>
              {meta}
            </div>
            {subtitle && <p className={s.subtitle}>{subtitle}</p>}
          </div>}
        </div>
        {actions && <div className={s.pageActions}>{actions}</div>}
        <div className={s.topIcons}>
          <GlobalSearch />
          {isOwner && (
            <Link to="/alerts" className={s.iconButton} aria-label={count ? t("alerts.badge", { count }) : t("nav.alerts")}>
              <Bell size={22} aria-hidden="true" />
              {count > 0 && <span className={s.dot} aria-hidden="true" />}
            </Link>
          )}
          <Link to="/profile" className={s.avatarLink} aria-label={t("nav.profile")}>
            <span className={`${s.avatar} ${s.avatarDrawn}`} aria-hidden="true" data-initials={initials(user?.full_name)} />
          </Link>
        </div>
      </header>
      <Banners />
      {children}
    </>
  );
}
