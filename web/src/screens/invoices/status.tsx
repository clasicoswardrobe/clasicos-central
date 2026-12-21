import { Check, Clock, Info, X } from "lucide-react";
import type { Invoice, PaymentStatus } from "../../api/types";
import { StatusChip } from "../../design/components";
import { t } from "../../i18n";

export function paymentTone(p: PaymentStatus): "success" | "warning" | "info" {
  return p === "cod_pending" ? "warning" : p === "paid" || p === "cod_remitted" ? "success" : "info";
}

export function InvoiceStatus({ inv }: { inv: Pick<Invoice, "status" | "payment_status"> }) {
  if (inv.status === "cancelled")
    return <StatusChip tone="danger" icon={<X size={14} aria-hidden="true" />}>{t("enums.invoice_status.cancelled")}</StatusChip>;
  const tone = paymentTone(inv.payment_status);
  const Icon = tone === "success" ? Check : tone === "warning" ? Clock : Info;
  return <StatusChip tone={tone} icon={<Icon size={14} aria-hidden="true" />}>{t(`enums.payment_status.${inv.payment_status}`)}</StatusChip>;
}
