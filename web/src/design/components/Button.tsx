import type { ButtonHTMLAttributes, ReactNode, Ref } from "react";
import { Link } from "react-router";
import { t } from "../../i18n";
import s from "./controls.module.css";

export type ButtonVariant = "primary" | "secondary" | "danger" | "text";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: "sm" | "md" | "lg";
  block?: boolean;
  /** Shows progress and blocks clicks; the label can change to say what is happening. */
  loading?: boolean;
  loadingLabel?: string;
  icon?: ReactNode;
  ref?: Ref<HTMLButtonElement>;
}

export function Button({
  variant = "primary",
  size = "md",
  block,
  loading,
  loadingLabel,
  icon,
  children,
  className,
  disabled,
  type = "button",
  ...rest
}: ButtonProps) {
  const cls = [s.button, s[variant], size !== "md" && s[size], block && s.block, className].filter(Boolean).join(" ");
  return (
    <button {...rest} type={type} className={cls} disabled={disabled || loading} aria-busy={loading || undefined}>
      {loading ? <span className={s.spinner} aria-hidden="true" /> : icon}
      <span>{loading ? (loadingLabel ?? t("common.saving")) : children}</span>
    </button>
  );
}

/** A link styled as a button, for navigation actions (New invoice, Start count). */
export function ButtonLink({ to, variant = "primary", size = "md", block, icon, children, className, ...rest }: { to: string; variant?: ButtonVariant; size?: "sm" | "md" | "lg"; block?: boolean; icon?: ReactNode; children: ReactNode; className?: string; "aria-label"?: string; title?: string }) {
  const cls = [s.button, s[variant], size !== "md" && s[size], block && s.block, className].filter(Boolean).join(" ");
  return (
    <Link to={to} className={cls} {...rest}>
      {icon}
      <span>{children}</span>
    </Link>
  );
}
