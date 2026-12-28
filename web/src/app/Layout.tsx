import { ChevronDown, LogOut, Menu, Plus, Store } from "lucide-react";
import { Suspense, useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { AlertCard, Badge, Button, ButtonLink, CardList, CardListItem, Skeleton } from "../design/components";
import { t } from "../i18n";
import { useAlerts } from "./alerts";
import { useAuth } from "./auth";
import { useClockWarning, useDeviceLocation, useOnline } from "./hooks";
import { Page } from "./Page";
import { BOTTOM, NAV, visible } from "./nav";
import { useWorkCounts } from "./workCounts";
import { reportPageView } from "./telemetry";
import { setDeviceLocation } from "../lib/device";
import s from "./layout.module.css";

function useUpdateReady(): [boolean, () => void] {
  const [ready, setReady] = useState(false);
  const [apply, setApply] = useState<() => void>(() => () => window.location.reload());
  useEffect(() => {
    if (import.meta.env.DEV || !("serviceWorker" in navigator)) return;
    let cancelled = false;
    void import("virtual:pwa-register").then(({ registerSW }) => {
      if (cancelled) return;
      const update = registerSW({
        immediate: true,
        onNeedRefresh: () => setReady(true),
        // Check for a new version on each launch.
        onRegisteredSW: (_url, reg) => void reg?.update(),
      });
      setApply(() => () => void update(true));
    });
    return () => {
      cancelled = true;
    };
  }, []);
  return [ready, apply];
}

export function Banners() {
  const online = useOnline();
  const clockOff = useClockWarning();
  const [updateReady, applyUpdate] = useUpdateReady();
  if (online && !clockOff && !updateReady) return null;
  return (
    <div className={s.banners} aria-live="polite">
      {!online && (
        <AlertCard tone="warning" role="status" title={t("offline.title")}>
          <p>{t("offline.body")}</p>
        </AlertCard>
      )}
      {clockOff && (
        <AlertCard tone="warning" role="status" title={t("clock.title")}>
          <p>{t("clock.body")}</p>
        </AlertCard>
      )}
      {updateReady && (
        <AlertCard tone="info" role="status" title={t("update.title")}
          action={<Button variant="secondary" onClick={applyUpdate}>{t("update.reload")}</Button>}>
          <p>{t("update.body")}</p>
        </AlertCard>
      )}
    </div>
  );
}

/** Initials for the avatar: "Asha (store staff)" -> "AS", "Owner" -> "OW". */
export function initials(name: string | undefined): string {
  const words = (name ?? "").replace(/\(.*?\)/g, "").trim().split(/\s+/).filter(Boolean);
  if (words.length >= 2) return (words[0]![0]! + words[1]![0]!).toUpperCase();
  return (words[0] ?? "?").slice(0, 2).toUpperCase();
}

/** The mark from the app icon, drawn inline so the rail needs no image request. */
function Mark() {
  return (
    <svg viewBox="0 0 64 64" width="36" height="36" aria-hidden="true" className={s.mark}>
      <rect width="64" height="64" rx="14" fill="#fff" />
      <path d="M47 20.5A17 17 0 1 0 47 43.5" fill="none" stroke="var(--colour-nav-bg)" strokeWidth="8" />
    </svg>
  );
}

/**
 * Where this device sells from. The owner can switch it here (the same setting as Settings → This device);
 * staff see it but can't change it.
 */
function LocationSwitch() {
  const { isOwner } = useAuth();
  const [deviceLoc, selling] = useDeviceLocation();
  const here = selling.find((l) => l.id === deviceLoc);
  if (!here) return null;
  return (
    <div className={s.locSwitch}>
      <Store size={18} aria-hidden="true" className={s.locIcon} />
      {isOwner && selling.length > 1 ? (
        <>
          <label htmlFor="rail-location" className="visually-hidden">{t("nav.location_label")}</label>
          <select id="rail-location" className={s.locSelect} value={here.id} onChange={(e) => setDeviceLocation(e.target.value)}>
            {selling.map((l) => <option key={l.id} value={l.id}>{t("nav.selling_from", { code: l.code, name: l.name })}</option>)}
          </select>
          <ChevronDown size={16} aria-hidden="true" className={s.locChevron} />
        </>
      ) : (
        <span className={s.locText}>{t("nav.selling_from", { code: here.code, name: here.name })}</span>
      )}
    </div>
  );
}

/** The app shell: dark rail at md and up, bottom bar on phones (Phase 2, section 6). */
export function Layout() {
  const { isOwner, user, signOut } = useAuth();
  const { count } = useAlerts();
  const loc = useLocation();
  const { open } = useAlerts();
  const stockLow = isOwner && open.some((a) => a.alert_type === "low_stock" || a.alert_type === "out_of_stock");
  useEffect(() => reportPageView(loc.pathname), [loc.pathname]);
  const bottom = visible(BOTTOM, isOwner);
  const work = useWorkCounts();
  const showFab = loc.pathname === "/invoices"; // Home has its own New invoice button
  return (
    <div className={s.shell}>
      <a href="#main" className={s.skip}>
        {t("nav.skip")}
      </a>
      <nav className={s.rail} aria-label={t("nav.main")}>
        <div className={s.brandBlock}>
          <Mark />
          <div className={s.brandText}>
            <span className={s.brand}>{t("app.name")}</span>
          </div>
        </div>
        <LocationSwitch />
        <div className={s.railScroll}>
          {NAV.map((g, gi) => {
            const items = visible(g.items, isOwner);
            if (!items.length) return null;
            return (
              <div className={s.group} key={gi}>
                <span className={s.groupLabel}>{t(g.label ?? "nav.group_overview")}</span>
                {items.map((it) => (
                  <NavLink key={it.to} to={it.to} end={it.to === "/"} className={s.railItem}>
                    <it.icon size={20} aria-hidden="true" />
                    <span className={s.grow}>{t(it.label)}</span>
                    {it.to === "/alerts" && <Badge count={count} label={t("alerts.badge", { count })} />}
                    {work[it.to] ? <Badge count={work[it.to]!} label={t("nav.waiting", { count: work[it.to]! })} /> : null}
                    {it.to === "/stock" && stockLow && <span className={s.navTag}>{t("nav.stock_low")}</span>}
                  </NavLink>
                ))}
              </div>
            );
          })}
        </div>
        <div className={s.railFoot}>
          <span className={s.avatar} aria-hidden="true">{initials(user?.full_name)}</span>
          <div className={s.brandText}>
            <span className={s.footName}>{user?.full_name}</span>
            <span className={s.brandSub}>{user ? t(`enums.role.${user.role}`) : ""}</span>
          </div>
          <button type="button" className={s.footButton} aria-label={t("profile.sign_out")} title={t("profile.sign_out")} onClick={() => void signOut()}>
            <LogOut size={20} aria-hidden="true" />
          </button>
        </div>
      </nav>
      <main id="main" className={s.main} tabIndex={-1}>
        <Suspense fallback={<PageSkeleton />}>
          <Outlet />
        </Suspense>
      </main>
      {showFab && (
        <ButtonLink to="/invoices/new" size="lg" className={s.fab} icon={<Plus size={22} aria-hidden="true" />}>
          {t("invoice.new")}
        </ButtonLink>
      )}
      <nav className={s.bottom} aria-label={t("nav.main")}>
        {bottom.map((it) => (
          <NavLink key={it.to} to={it.to} end={it.to === "/"} className={s.bottomItem}>
            <it.icon size={22} aria-hidden="true" />
            <span>{t(it.label)}</span>
          </NavLink>
        ))}
        <NavLink to="/more" className={s.bottomItem}>
          <Menu size={22} aria-hidden="true" />
          <span>{t("nav.more")}</span>
        </NavLink>
      </nav>
    </div>
  );
}

export function PageSkeleton() {
  return (
    <div aria-busy="true" role="status" aria-label={t("common.loading")} style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <Skeleton width="40%" height={28} />
      <Skeleton height={120} />
      <Skeleton height={120} />
    </div>
  );
}

/** "More" on phones: everything that is not in the bottom bar. */
export function MoreScreen() {
  const { isOwner, signOut } = useAuth();
  const bottomPaths = new Set(BOTTOM.map((b) => b.to));
  const work = useWorkCounts();
  return (
    <Page title={t("nav.more")}>
      {NAV.map((g, gi) => {
        const items = visible(g.items, isOwner).filter((i) => !bottomPaths.has(i.to));
        if (!items.length) return null;
        return (
          <section key={gi} className={s.moreGroup}>
            {g.label && <h2 className={s.moreLabel}>{t(g.label)}</h2>}
            <CardList>
              {items.map((it) => (
                <CardListItem key={it.to} to={it.to} leading={<it.icon size={22} aria-hidden="true" />} title={t(it.label)}
                  side={work[it.to] ? <Badge count={work[it.to]!} label={t("nav.waiting", { count: work[it.to]! })} /> : undefined} />
              ))}
            </CardList>
          </section>
        );
      })}
      <Button variant="secondary" icon={<LogOut size={18} aria-hidden="true" />} onClick={() => void signOut()}>
        {t("profile.sign_out")}
      </Button>
    </Page>
  );
}
