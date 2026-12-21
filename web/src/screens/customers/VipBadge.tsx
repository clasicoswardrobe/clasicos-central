import { Star } from "lucide-react";
import { StatusChip } from "../../design/components";
import { t } from "../../i18n";

/** VIP: a star and the word, never colour alone. */
export function VipBadge() {
  return <StatusChip tone="warning" icon={<Star size={12} aria-hidden="true" />}>{t("customer.vip")}</StatusChip>;
}
