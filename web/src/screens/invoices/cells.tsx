import { Ban, Banknote, CreditCard, Download, Eye, IndianRupee, Printer, RotateCcw, Smartphone, Store, Truck, User } from "lucide-react";
import { useState } from "react";
import { sharePdf } from "../../api/client";
import type { Invoice } from "../../api/types";
import { initials } from "../../app/Layout";
import { MenuButton, type MenuItem } from "../../design/components";
import st from "../common/list.module.css";
import { t, tEnum } from "../../i18n";
import { formatTime } from "../../lib/dates";
import c from "./invoices.module.css";

/** "Today, 3:24 pm" for today's invoices, otherwise "18 Dec, 3:24 pm". */
export function formatWhen(iso: string): string {
  const d = new Date(iso);
  const day = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" });
  const time = formatTime(iso);
  if (day.format(d) === day.format(new Date())) return t("home.today_at", { time });
  const date = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" }).format(d);
  return `${date}, ${time}`;
}

/** Registered customers get initials; walk-ins get one quiet icon instead of a repeated name. */
export function CustomerCell({ name }: { name: string | null | undefined }) {
  return (
    <span className={c.customer}>
      <span className={`${c.custAvatar} ${name ? "" : c.walkIn}`} aria-hidden="true">
        {name ? initials(name) : <User size={16} />}
      </span>
      <span className={c.stack}>
        <span className={name ? undefined : c.sub}>{name ?? t("home.walk_in_short")}</span>
      </span>
    </span>
  );
}

const PAY_ICON = { cash: Banknote, card: CreditCard, upi: Smartphone, cod: Truck, marketplace: Store } as const;

/** The payment mode with its icon (cash, card, UPI, COD, marketplace). */
export function PaymentMode({ type }: { type: Invoice["payment_type"] }) {
  const Icon = PAY_ICON[type as keyof typeof PAY_ICON] ?? Banknote;
  return (
    <span className={c.payMode}>
      <Icon size={16} aria-hidden="true" />
      {type === "cod" ? t("invoice.cod_short") : tEnum("payment_type", type)}
    </span>
  );
}

/** Download (or share, on phones) the invoice PDF without opening the invoice. */
export function PdfButton({ inv }: { inv: Invoice }) {
  const [busy, setBusy] = useState(false);
  return (
    <button type="button" className={c.iconAction} disabled={busy}
      aria-label={t("home.download_pdf_for", { number: inv.invoice_number })} title={t("invoice.pdf")}
      onClick={(e) => {
        e.stopPropagation();
        setBusy(true);
        void sharePdf(`/invoices/${inv.id}/pdf`, `${inv.invoice_number}.pdf`).finally(() => setBusy(false));
      }}>
      <Download size={18} aria-hidden="true" />
    </button>
  );
}

/** What can be done to an invoice from a list: view it, record COD, return items or cancel (each opens the invoice with that dialog). */
export function invoiceMenu(i: Invoice, isOwner: boolean): MenuItem[] {
  return [
    { label: t("invoice.view"), icon: <Eye size={16} aria-hidden="true" />, to: `/invoices/${i.id}` },
    ...(isOwner && i.status === "issued" && i.payment_status === "cod_pending"
      ? [{ label: t("invoice.record_cod"), icon: <IndianRupee size={16} aria-hidden="true" />, to: `/invoices/${i.id}?action=paid` }] : []),
    ...(isOwner && i.status === "issued"
      ? [
          { label: t("invoice.return"), icon: <RotateCcw size={16} aria-hidden="true" />, to: `/invoices/${i.id}?action=return` },
          { label: t("invoice.cancel"), icon: <Ban size={16} aria-hidden="true" />, tone: "danger" as const, to: `/invoices/${i.id}?action=cancel` },
        ] : []),
  ];
}

/** Print, download and "•••" for one invoice row. */
export function InvoiceRowActions({ inv, isOwner }: { inv: Invoice; isOwner: boolean }) {
  return (
    <span className={st.rowActions} onClick={(e) => e.stopPropagation()}>
      <a className={c.iconAction} href={`/api/v1/invoices/${inv.id}/pdf`} target="_blank" rel="noopener"
        aria-label={t("invoice.print_named", { number: inv.invoice_number })} title={t("invoice.print")}>
        <Printer size={18} aria-hidden="true" />
      </a>
      <PdfButton inv={inv} />
      <MenuButton label={t("invoice.more_named", { number: inv.invoice_number })} items={invoiceMenu(inv, isOwner)} />
    </span>
  );
}
