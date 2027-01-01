import { Lock, SearchX, WifiOff } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { ApiError } from "../api/client";
import { AlertCard, Button, EmptyState } from "../design/components";
import { t } from "../i18n";

/** What went wrong, what to do, and a retry (Phase 2, 7.3 and 8.8). */
export function ErrorPanel({ error, retry }: { error: unknown; retry?: () => void }) {
  const e = error instanceof ApiError ? error : null;
  if (e?.code === "forbidden") return <Forbidden />;
  if (e?.code === "not_found") return <NotFound />;
  const msg =
    e?.code === "network"
      ? t("errors.network")
      : e?.code === "server"
        ? t("errors.server")
        : (e?.message ?? t("errors.unknown"));
  return (
    <AlertCard tone="danger" title={t("errors.title")} role="alert"
      action={retry && <Button variant="secondary" onClick={retry}>{t("common.retry")}</Button>}>
      <p>{msg}</p>
    </AlertCard>
  );
}

export function Forbidden() {
  return (
    <EmptyState icon={<Lock size={40} aria-hidden="true" />} title={t("errors.forbidden_title")}
      action={<Link to="/">{t("errors.back_home")}</Link>}>
      {t("errors.forbidden_body")}
    </EmptyState>
  );
}

export function NotFound() {
  return (
    <EmptyState icon={<SearchX size={40} aria-hidden="true" />} title={t("errors.not_found_title")}
      action={<Link to="/">{t("errors.back_home")}</Link>}>
      {t("errors.not_found_body")}
    </EmptyState>
  );
}

export function OfflineNotice({ children }: { children?: ReactNode }) {
  return (
    <AlertCard tone="warning" role="status" title={t("offline.title")}>
      <p>
        <WifiOff size={16} aria-hidden="true" style={{ verticalAlign: "-3px", marginRight: 4 }} />
        {children ?? t("offline.body")}
      </p>
    </AlertCard>
  );
}

/** Field errors from a 422, keyed by the server's field path ("lines[0].qty"). */
export function fieldErrors(error: unknown): Record<string, string> {
  return error instanceof ApiError && error.code === "validation_failed" ? error.fieldErrors : {};
}

/**
 * A short line for a failed save, following 8.8. Pass the fields the form shows: a problem with any other
 * field is said in full, since nothing on screen would be highlighted.
 */
export function saveErrorMessage(error: unknown, shownFields?: string[]): string {
  if (!(error instanceof ApiError)) return t("errors.unknown");
  switch (error.code) {
    case "network":
      return t("errors.save_network");
    case "validation_failed":
    {
      const fields = Object.keys(error.fieldErrors);
      const hidden = shownFields ? fields.find((f) => !shownFields.includes(f)) : undefined;
      if (hidden) return error.fieldErrors[hidden] ?? error.message;
      return fields.length ? t("errors.fix_fields") : error.message;
    }
    case "rate_limited":
      return t("errors.rate_limited", { s: error.retryAfterS ?? 60 });
    case "server":
      return t("errors.server");
    default:
      return error.message;
  }
}
