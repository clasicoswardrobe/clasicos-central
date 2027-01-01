import * as RD from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";
import { t } from "../../i18n";
import { Button } from "./Button";
import s from "./overlay.module.css";

interface DialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  actions?: ReactNode;
  /** A wider dialog, for a preview. */
  wide?: boolean;
}

/** A centred dialog on tablets and desktops, a bottom sheet on phones. Focus is trapped and restored. */
export function Dialog({ open, onOpenChange, title, description, children, actions, wide }: DialogProps) {
  return (
    <RD.Root open={open} onOpenChange={onOpenChange}>
      <RD.Portal>
        <RD.Overlay className={s.overlay} />
        <RD.Content className={s.dialog} data-wide={wide || undefined} aria-describedby={description ? undefined : undefined}>
          <RD.Title className={s.title}>{title}</RD.Title>
          {description ? <RD.Description className={s.description}>{description}</RD.Description> : <RD.Description className="visually-hidden">{title}</RD.Description>}
          {children}
          {actions && <div className={s.actions}>{actions}</div>}
          <RD.Close asChild>
            <Button variant="text" className={s.close} aria-label={t("common.close")}>
              <X size={20} aria-hidden="true" />
            </Button>
          </RD.Close>
        </RD.Content>
      </RD.Portal>
    </RD.Root>
  );
}

/** Asks before something that cannot be undone, and says what will happen. */
export function ConfirmDialog({ open, onOpenChange, title, description, children, confirmLabel, onConfirm, busy, tone = "primary", confirmDisabled }: DialogProps & { confirmLabel: string; onConfirm: () => void; busy?: boolean; tone?: "primary" | "danger"; confirmDisabled?: boolean }) {
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !busy && onOpenChange(o)}
      title={title}
      description={description}
      actions={
        <>
          <Button variant="secondary" onClick={() => onOpenChange(false)} disabled={busy}>
            {t("common.cancel")}
          </Button>
          <Button variant={tone} onClick={onConfirm} loading={busy} disabled={confirmDisabled}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      {children}
    </Dialog>
  );
}
