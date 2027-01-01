import {
  Bell,
  Boxes,
  ClipboardList,
  FileCheck,
  FileText,
  FileType,
  Home,
  Layers,
  MapPin,
  Package,
  ReceiptIndianRupee,
  Settings2,
  ShoppingCart,
  Smartphone,
  Tags,
  Trash2,
  User,
  Users,
  Wallet,
  CalendarCheck,
  BookOpen,
  Calculator,
  Hourglass,
  Percent,
  RotateCcw,
  Upload,
  type LucideIcon,
} from "lucide-react";
import type { MessageKey } from "../i18n";

export interface NavItem {
  to: string;
  label: MessageKey;
  icon: LucideIcon;
  owner?: boolean;
  staffOnly?: boolean;
}
export interface NavGroup {
  label: MessageKey | null;
  items: NavItem[];
}

/** Left rail groups (Phase 2, section 6). Owner-only items are not rendered for staff. */
export const NAV: NavGroup[] = [
  {
    label: "nav.group_overview",
    items: [
      { to: "/", label: "nav.home", icon: Home },
      { to: "/alerts", label: "nav.alerts", icon: Bell, owner: true },
      { to: "/me/today", label: "nav.my_day", icon: CalendarCheck, staffOnly: true },
    ],
  },
  {
    label: "nav.group_sell",
    items: [
      { to: "/invoices", label: "nav.invoices", icon: FileText },
      { to: "/customers", label: "nav.customers", icon: Users },
    ],
  },
  {
    label: "nav.group_stock",
    items: [
      { to: "/stock", label: "nav.stock", icon: Boxes },
      { to: "/counts", label: "nav.counts", icon: ClipboardList },
      { to: "/write-offs", label: "nav.write_offs", icon: Trash2 },
      { to: "/purchases", label: "nav.purchases", icon: ShoppingCart },
    ],
  },
  {
    label: "nav.group_catalogue",
    items: [
      { to: "/catalogue", label: "nav.products", icon: Package },
      { to: "/settings/categories", label: "nav.categories", icon: Tags, owner: true },
      { to: "/catalogue/gst-rates", label: "nav.gst_rates", icon: Percent, owner: true },
    ],
  },
  {
    // Phase 1b money screens (batch 1); profit and reports join them in batch 2.
    label: "nav.group_money",
    items: [
      { to: "/expenses", label: "nav.expenses", icon: Wallet, owner: true },
      { to: "/sales-ledger", label: "nav.sales_ledger", icon: BookOpen, owner: true },
      { to: "/product-costs", label: "nav.product_costs", icon: Calculator, owner: true },
      { to: "/shopify-imports", label: "nav.shopify_imports", icon: Upload, owner: true },
      { to: "/held-items", label: "nav.held_items", icon: Hourglass, owner: true },
      { to: "/refund-reminders", label: "nav.refund_reminders", icon: RotateCcw, owner: true },
      { to: "/gst-filings", label: "nav.gst_filings", icon: FileCheck, owner: true },
    ],
  },
  {
    label: "nav.group_settings",
    items: [
      { to: "/settings/locations", label: "nav.locations", icon: MapPin, owner: true },
      { to: "/settings/users", label: "nav.users", icon: User, owner: true },
      { to: "/settings/expense-categories", label: "nav.expense_categories", icon: ReceiptIndianRupee, owner: true },
      { to: "/settings/product-page", label: "nav.shop_texts", icon: FileType, owner: true },
      { to: "/suppliers", label: "nav.suppliers", icon: Layers },
      { to: "/settings/device", label: "nav.this_device", icon: Smartphone, owner: true },
      { to: "/profile", label: "nav.profile", icon: Settings2 },
    ],
  },
];

/** Bottom bar on phones: five items, the rest under More. */
export const BOTTOM: NavItem[] = [
  { to: "/", label: "nav.home", icon: Home },
  { to: "/invoices", label: "nav.invoices", icon: FileText },
  { to: "/stock", label: "nav.stock", icon: Boxes },
  { to: "/counts", label: "nav.counts", icon: ClipboardList },
];

export function visible(items: NavItem[], isOwner: boolean): NavItem[] {
  return items.filter((i) => (i.owner ? isOwner : i.staffOnly ? !isOwner : true));
}
