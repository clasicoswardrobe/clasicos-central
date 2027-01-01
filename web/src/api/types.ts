/**
 * Response shapes the screens use. Request bodies and parameters can also be generated from the
 * API's OpenAPI document (`npm run api:types`); responses are written by hand because the API
 * filters fields by role, so many fields are optional: a staff response simply leaves them out.
 */

export type UUID = string;
export type Paise = number;
export type Qty = string;
export type ISODate = string;
export type ISODateTime = string;
export type Role = "owner" | "staff";

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
  total_estimate?: number;
  total_is_capped?: boolean;
}

export interface Me {
  id: UUID;
  username: string;
  full_name: string;
  role: Role;
  active: boolean;
  must_change_password: boolean;
  last_login_at: ISODateTime | null;
  draft_key: string;
}

export interface LoginResult {
  token: string;
  expires_at: ISODateTime;
  user: Omit<Me, "draft_key">;
}

export type LocationType = "godown" | "store" | "manufacturer" | "marketplace" | "damaged";
export interface Location {
  id: UUID;
  code: string;
  name: string;
  type: LocationType;
  state_code: string;
  gstin: string | null;
  address: string | null;
  active: boolean;
  gst_certificate_attachment_id: UUID | null;
}

export interface FieldDef {
  key: string;
  label: string;
  type: "text" | "number" | "enum" | "date";
  required?: boolean;
  options?: string[] | null;
}
export interface Category {
  id: UUID;
  code: string;
  name: string;
  field_definitions: FieldDef[];
  variant_axes: string[];
  hsn_default: string | null;
  gst_rate_default: string | null;
  qty_unit: "piece" | "metre";
  version: number;
}

/** Settings → Product page texts (docs/product-page-design.md, R-1). */
export interface ShopTexts {
  shipping: string | null;
  returns: string | null;
  disclaimer: string | null;
}

export interface Product {
  id: UUID;
  category_id: UUID;
  category_code?: string;
  name: string;
  description: string | null;
  hsn_code: string | null;
  gst_rate: string | null;
  attributes: Record<string, unknown>;
  status: "active" | "archived";
  variants?: Variant[];
  variant_count?: number;
}

/** A row of GET /products: the product with what the catalogue list shows. */
export interface ProductRow extends Product {
  category_name: string;
  variant_count: number;
  price_min_paise: Paise | null;
  price_max_paise: Paise | null;
  stock_qty: Qty;
  options: { axis: string; values: string[] }[];
  skus: string[];
  style_code: string | null;
  image_attachment_id: string | null;
}

export interface ProductSummary {
  total: number;
  active: number;
  archived: number;
  missing_hsn: number;
  active_variants: number;
  avg_price_paise: Paise | null;
  hsn_codes: { hsn_code: string; count: number }[];
}

export interface ImportJob {
  id: UUID;
  status: "dry_run" | "completed" | "failed";
  rows_total: number;
  rows_ok: number;
  rows_failed: number;
  rows_skipped: number;
  error_report: { row: number; handle?: string; sku?: string; reason: string }[] | null;
  result: { products?: number; warnings?: string[]; skipped?: { row: number; sku?: string; reason: string }[]; generated_skus?: unknown[];
    products_created?: number; variants_created?: number } | null;
}

export interface Variant {
  id: UUID;
  product_id: UUID;
  product_name?: string;
  sku: string;
  attributes: Record<string, unknown>;
  selling_price_paise: Paise;
  minimum_level: Qty | null;
  status: "active" | "archived";
  qty_on_hand?: Qty;
  stock_value_paise?: Paise;
  price_history?: { price_paise: Paise; effective_from: ISODateTime; changed_by: UUID | null }[];
  qty_unit?: "piece" | "metre";
}

export interface LookupResult {
  id: UUID;
  sku: string;
  status: string;
  attributes: Record<string, unknown>;
  selling_price_paise: Paise;
  product_id: UUID;
  product_name: string;
  hsn_code: string | null;
  gst_rate: string | null;
  slab: "below" | "above" | null;
  qty_unit: "piece" | "metre";
  available_qty: Qty;
  location_id: UUID;
}

export interface Customer {
  id: UUID;
  name: string;
  phone_masked: string | null;
  phone?: string | null;
  email?: string | null;
  address?: string | null;
  state_code: string | null;
  marketing_consent: "yes" | "no" | "not_asked";
  marketing_consent_at: ISODateTime | null;
  created_at: ISODateTime;
  created_by: UUID | null;
  contact_masked: boolean;
  /** List only. Issued invoices, net of credit notes; total_spent_paise is owner-only. */
  orders_count?: number;
  total_spent_paise?: Paise;
  last_purchase_at?: ISODateTime | null;
  /** VIP once net spend reaches the shop's threshold. On lists and the detail, for everyone. */
  tier?: "vip" | "regular";
}

export type CustomerSegment = "all" | "active" | "new" | "opted_in" | "vip";

export interface CustomerSummary {
  total: number;
  new: number;
  active: number;
  opted_in: number;
  vip: number;
  vip_spend_paise: Paise;
  active_days: number;
  new_days: number;
  /** Owner only: average spend per customer who has bought. */
  avg_spent_paise?: Paise | null;
}

export type PaymentType = "cash" | "upi" | "card" | "cod";
export type PaymentStatus = "paid" | "cod_pending" | "cod_remitted" | "marketplace_settled";

export interface InvoiceLine {
  id: UUID;
  line_no: number;
  variant_id: UUID;
  product_name_snapshot: string;
  sku_snapshot: string;
  hsn_code: string | null;
  gst_rate: string;
  qty: Qty;
  unit_price_paise: Paise;
  line_discount_paise: Paise;
  invoice_discount_share_paise: Paise;
  gift_reason: string | null;
  taxable_paise: Paise;
  cgst_paise: Paise;
  sgst_paise: Paise;
  igst_paise: Paise;
  line_total_paise: Paise;
  cost_paise?: Paise;
  margin_paise?: Paise;
}

/** GET /invoices/summary: tab counts for everyone; the money for the owner only. */
export interface InvoiceSummary {
  all: number;
  issued: number;
  paid: number;
  cod_pending: number;
  cancelled: number;
  total_paise?: Paise;
  collected_paise?: Paise;
  cod_pending_paise?: Paise;
  cancelled_paise?: Paise;
}

export interface Invoice {
  id: UUID;
  invoice_number: string;
  financial_year: string;
  invoice_date: ISODate;
  location_id: UUID;
  location_code?: string;
  customer_id: UUID | null;
  customer_name?: string | null;
  channel: "store" | "online_other";
  channel_order_ref: string | null;
  place_of_supply_state: string;
  location_state?: string;
  seller_gstin: string;
  coupon_code: string | null;
  payment_type: PaymentType;
  payment_status: PaymentStatus;
  payment_received_at: ISODateTime | null;
  subtotal_paise: Paise;
  discount_paise: Paise;
  taxable_paise: Paise;
  cgst_paise: Paise;
  sgst_paise: Paise;
  igst_paise: Paise;
  total_paise: Paise;
  status: "issued" | "cancelled";
  cancel_reason: string | null;
  cancelled_at: ISODateTime | null;
  dispatched_at: ISODateTime | null;
  created_at: ISODateTime;
  created_by: UUID;
  lines?: InvoiceLine[];
  credit_notes?: { id: UUID; credit_note_number: string; credit_note_date: ISODate; total_paise: Paise; reason_code: string }[];
  credited_paise?: Paise;
  amount_due_paise?: Paise;
  cost_paise?: Paise;
  margin_paise?: Paise;
}

export interface InvoiceLineIn {
  variant_id: UUID;
  qty: string;
  unit_price_paise?: Paise;
  line_discount_paise?: Paise;
  gift_reason?: string;
}
export interface InvoiceIn {
  location_id: UUID;
  customer_id?: UUID | null;
  place_of_supply_state?: string | null;
  channel?: "store" | "online_other";
  channel_order_ref?: string | null;
  payment_type: PaymentType;
  discount_paise?: Paise;
  coupon_code?: string | null;
  lines: InvoiceLineIn[];
}

export interface PreviewWarning {
  code: "stock_short" | "gst_rate_slab_changed" | "missing_hsn_code" | "missing_gst_rate" | string;
  message: string;
  line_no?: number;
  details?: { variant_id?: UUID; sku?: string; requested?: Qty; available?: Qty; [k: string]: unknown }[];
}
export interface PreviewLine {
  line_no: number;
  variant_id: UUID;
  sku: string;
  product_name: string;
  hsn_code: string | null;
  qty: Qty;
  unit_price_paise: Paise;
  list_price_paise: Paise;
  line_discount_paise: Paise;
  invoice_discount_share_paise: Paise;
  gst_rate: string | null;
  slab: "below" | "above" | null;
  taxable_paise: Paise | null;
  cgst_paise: Paise | null;
  sgst_paise: Paise | null;
  igst_paise: Paise | null;
  line_total_paise: Paise | null;
}
export interface Preview {
  invoice_date: ISODate;
  place_of_supply_state: string;
  tax_type: "intra_state" | "inter_state";
  payment_status: PaymentStatus;
  subtotal_paise: Paise;
  discount_paise: Paise;
  taxable_paise: Paise;
  cgst_paise: Paise;
  sgst_paise: Paise;
  igst_paise: Paise;
  total_paise: Paise;
  lines: PreviewLine[];
  warnings: PreviewWarning[];
  can_save: boolean;
}

export type CreditReason =
  | "size_issue"
  | "damaged_in_transit"
  | "defective"
  | "colour_mismatch"
  | "not_as_described"
  | "customer_changed_mind"
  | "delivery_failed"
  | "other";

export interface CreditNote {
  id: UUID;
  credit_note_number: string;
  credit_note_date: ISODate;
  invoice_id: UUID;
  invoice_number?: string;
  reason_code: CreditReason;
  total_paise: Paise;
  taxable_paise: Paise;
}

export interface StockRow {
  variant_id: UUID;
  location_id: UUID;
  qty_on_hand: Qty;
  updated_at: ISODateTime;
  sku: string;
  minimum_level: Qty | null;
  product_name: string;
  location_code: string;
  location_type: LocationType;
  stock_value_paise?: Paise;
  product_id?: UUID;
  category_id?: UUID;
  category_name?: string;
  /** The product's first photo, served by GET /images/{id}. */
  image_attachment_id?: UUID | null;
}

export interface StockSummary {
  skus: number;
  units: Qty;
  /** Owner only. */
  stock_value_paise?: Paise;
  in: number;
  low: number;
  out: number;
  movements_today: number;
  last_count: { id: UUID; period: string; status: string; submitted_at: ISODateTime | null; created_at: ISODateTime; location_code: string } | null;
}

export interface ReorderLine {
  variant_id: UUID;
  sku: string;
  product_name: string;
  qty_on_hand: Qty;
  minimum_level: Qty | null;
  suggested_qty: Qty;
  last_unit_price_paise: Paise | null;
  last_gst_rate: string | null;
  last_supplier_id: UUID | null;
}

export interface Movement {
  id: UUID;
  variant_id: UUID;
  location_id: UUID;
  qty_delta: Qty;
  movement_type: string;
  unit_cost_paise?: Paise;
  ref_type: string | null;
  ref_id: UUID | null;
  reason: string | null;
  created_at: ISODateTime;
  sku?: string;
  location_code?: string;
}

export interface Supplier {
  id: UUID;
  name: string;
  gstin: string | null;
  state_code: string | null;
  phone?: string | null;
  email?: string | null;
  contact_name?: string | null;
  city?: string | null;
  active: boolean;
  /** List rows only: purchase figures (money is owner-only). */
  bills_count?: number;
  total_purchases_paise?: number;
  last_purchase_date?: ISODate | null;
  payable_paise?: number;
  unpaid_bills?: number;
  overdue_bills?: number;
  next_due_date?: ISODate | null;
  payable_state?: "settled" | "due" | "overdue";
  /** What was bought from them, biggest spend first. */
  categories?: { id: UUID; name: string }[];
}

export interface SupplierSummary {
  total: number;
  active: number;
  inactive: number;
  pending: number;
  unpaid_bills: number;
  overdue_bills: number;
  payable_total_paise?: number;
  month_bills: number;
  month_purchases_paise?: number;
  top_category?: { name: string; paise: number; share: number } | null;
  categories: { id: UUID; name: string }[];
  states: string[];
}

export interface PurchaseLine {
  id: UUID;
  variant_id: UUID;
  sku: string;
  qty: Qty;
  unit_price_paise?: Paise;
  gst_rate: string;
  line_total_paise?: Paise;
  landed_unit_cost_paise?: Paise;
  qty_remaining?: Qty;
}
export interface Purchase {
  id: UUID;
  supplier_id: UUID;
  supplier_name?: string;
  location_id: UUID;
  bill_number: string;
  bill_date: ISODate;
  transport_paise?: Paise;
  other_charges_paise?: Paise;
  gst_paise?: Paise;
  total_paise?: Paise;
  notes: string | null;
  status: "recorded" | "reversed" | string;
  reversed_at: ISODateTime | null;
  reverse_reason: string | null;
  created_at: ISODateTime;
  lines?: PurchaseLine[];
  /** Supplier payment. Bills from before payments were tracked are "paid" with no mode. */
  payment_status: "paid" | "unpaid";
  payment_mode: PurchasePaymentMode | null;
  paid_on: ISODate | null;
  due_date: ISODate | null;
  bill_attachment_id: UUID | null;
  bill_file_name?: string | null;
  /** List only. */
  location_code?: string;
  supplier_gstin?: string | null;
  lines_count?: number;
  items_qty?: string;
  categories?: string[];
}

export type PurchasePaymentMode = "cash" | "upi" | "bank_transfer" | "card" | "cheque";

/** An unfinished purchase kept on the server; ``data`` is the New purchase form as it was. */
export interface PurchaseDraft {
  id: UUID;
  supplier_name: string | null;
  location_code: string | null;
  bill_number: string | null;
  bill_date: ISODate | null;
  total_paise: Paise;
  lines_count: number;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  data?: unknown;
}

export interface PurchaseSummary {
  bills: number;
  reversed: number;
  items_qty: string;
  suppliers: number;
  /** Owner only. */
  total_paise?: Paise;
  previous_total_paise?: Paise | null;
  top_supplier: { id: UUID; name: string; bills: number; total_paise?: Paise } | null;
  unpaid_count: number;
  /** Owner only. */
  unpaid_paise?: Paise;
  overdue_count: number;
}

export type CountReason = "damaged" | "lost" | "miscount" | "found" | "other";
export interface CountLine {
  id: UUID;
  variant_id: UUID;
  sku: string;
  product_name: string;
  counted_qty: Qty;
  reason: CountReason | null;
  system_qty?: Qty;
  gap_qty?: Qty;
}
export interface Count {
  id: UUID;
  location_id: UUID;
  location_code: string;
  period: string;
  status: "open" | "submitted";
  submitted_at: ISODateTime | null;
  lines: CountLine[];
  not_counted: { variant_id: UUID; sku: string; qty_on_hand?: Qty }[];
  adjustments?: { variant_id: UUID; reason: CountReason; gap_qty?: Qty }[];
}
export interface CountSummary {
  id: UUID;
  location_id: UUID;
  location_code: string;
  period: string;
  status: "open" | "submitted";
  created_at: ISODateTime;
}
export interface NextLine {
  variant_id: UUID;
  sku: string;
  attributes: Record<string, unknown>;
  product_name: string;
  qty_unit: "piece" | "metre";
  counted_qty: Qty | null;
  system_qty?: Qty;
}
export interface NextLines {
  count_id: UUID;
  status: "open" | "submitted";
  items: NextLine[];
  total: number;
  counted: number;
  next_after: string | null;
}

export type WriteOffReason = "damaged" | "lost" | "expired" | "other";
export interface WriteOff {
  id: UUID;
  variant_id: UUID;
  location_id: UUID;
  sku: string;
  product_name?: string;
  location_code: string;
  qty: Qty;
  reason: WriteOffReason;
  reason_text: string | null;
  status: "pending" | "approved" | "rejected";
  requested_by: UUID;
  decided_at: ISODateTime | null;
  decision_note: string | null;
  cost_paise?: Paise | null;
  estimated_cost_paise?: Paise | null;
  created_at: ISODateTime;
}

export type Scope = "channel" | "store" | "business";
export type Channel = "store" | "shopify" | "meesho" | "amazon" | "myntra" | "online_other";
export interface ExpenseCategory {
  id: UUID;
  name: string;
  type: "expense" | "income";
  scope: Scope;
  channel: Channel | null;
  cost_kind: "direct" | "shared";
  is_marketing: boolean;
  active: boolean;
}
export interface Expense {
  id: UUID;
  category_id: UUID;
  category_name?: string;
  category_type?: "expense" | "income";
  expense_date: ISODate;
  amount_paise: Paise;
  gst_paise: Paise;
  total_paise: Paise;
  scope: Scope;
  channel: Channel | null;
  location_id: UUID | null;
  shared_rule_code: string | null;
  vendor_name: string | null;
  bill_attachment_id: UUID | null;
  notes: string | null;
  created_at: ISODateTime;
}

export type AlertType = "new_order" | "low_stock" | "out_of_stock" | "system_check";
export interface Alert {
  id: UUID;
  alert_type: AlertType;
  alert_key: string;
  variant_id: UUID | null;
  location_id: UUID | null;
  message: string;
  payload: Record<string, unknown>;
  status: "open" | "seen" | "cleared";
  created_at: ISODateTime;
  updated_at: ISODateTime;
}
export interface AlertPage extends Page<Alert> {
  server_time: ISODateTime;
}

export interface User {
  id: UUID;
  username: string;
  full_name: string;
  role: Role;
  active: boolean;
  must_change_password: boolean;
  last_login_at: ISODateTime | null;
  created_at: ISODateTime;
}

export interface Home {
  today: { date: ISODate; invoices_created: number; items_sent: Qty; sales_paise?: Paise };
  owner_only?: {
    open_alerts: number;
    pending_write_offs: number;
    open_counts: { id: UUID; location_code: string; period: string }[];
    cod_pending_count: number;
    cod_pending_paise: Paise;
    sales_by_hour: { hour: number; sales_paise: Paise }[];
    sales_by_day: { date: ISODate; sales_paise: Paise }[];
    yesterday_sales_paise: Paise;
    store_sales_paise: Paise;
    online_sales_paise: Paise;
    expenses_today_count: number;
    expenses_today_paise: Paise;
    expense_categories_today: { name: string; count: number; total_paise: Paise }[];
    /** null when no daily budget is set. */
    daily_expense_budget_paise: Paise | null;
    cod_orders: { id: UUID; invoice_number: string; invoice_date: ISODate; dispatched_at: ISODateTime | null; due_paise: Paise; customer_name: string | null }[];
    top_items_today: { variant_id: UUID; sku: string; product_name: string; qty: Qty; sales_paise: Paise }[];
  };
}

export interface SearchResult {
  q: string;
  products?: { id: UUID; name: string; status: string; hsn_code: string | null; variant_count: number }[];
  variants?: {
    id: UUID;
    sku: string;
    attributes: Record<string, unknown>;
    selling_price_paise: Paise;
    product_id: UUID;
    product_name: string;
    qty_on_hand: Qty;
  }[];
  customers?: Customer[];
  invoices?: {
    id: UUID;
    invoice_number: string;
    invoice_date: ISODate;
    status: string;
    total_paise: Paise;
    payment_status: PaymentStatus;
    customer_name: string | null;
  }[];
}

export interface DailySummary {
  date: ISODate;
  user_id: UUID;
  items_sent: Qty;
  invoices_created: number;
  total_items_by_category: Record<string, Qty>;
}

// ---------------------------------------------------------------------------------------------------------------
// Phase 1b, screens batch 1 (docs/phase-1b-screens-batch-1-design.md). Owner only.

export interface GstRule {
  id: UUID;
  category_id: UUID | null;
  category_code?: string | null;
  hsn_prefix: string | null;
  threshold_paise: Paise | null;
  rate_below: string;
  rate_above: string | null;
  threshold_basis: "price_incl_gst" | "taxable_value" | null;
  threshold_after_discount: boolean | null;
  effective_from: ISODate;
  notes: string | null;
  used_by_invoice_lines: boolean;
}

export interface GstResolved {
  variant_id: UUID;
  hsn_code: string | null;
  unit_price_paise: Paise;
  gst_rate: string | null;
  rule_id: UUID | null;
  source: "hsn_rule" | "category_rule" | "product" | "none";
  test_value_paise: Paise | null;
}

export type ImportStatus = "dry_run" | "running" | "completed" | "failed" | "cancelled";

/** A Phase 1b import (Shopify orders). Lists leave out error_report and result. */
export interface OrdersImport {
  id: UUID;
  type: string;
  status: ImportStatus;
  rows_total: number;
  rows_ok: number;
  rows_failed: number;
  rows_skipped: number;
  rows_duplicate: number;
  rows_held: number;
  period_start: ISODate | null;
  period_end: ISODate | null;
  summary: { skipped?: Record<string, number>; rows_refreshed?: number; removed?: Record<string, number> } | null;
  cancel_reason: string | null;
  cancelled_at: ISODateTime | null;
  created_at: ISODateTime;
  created_by_name?: string | null;
}

export interface ImportProblem {
  row: number;
  column?: string | null;
  message: string;
}

export type HeldReason = "unmapped" | "unknown_sku" | "shipping_charged";

export interface HeldProduct {
  variant_id: UUID;
  sku: string;
  product_name: string | null;
}

export interface HeldRow {
  id: UUID;
  import_job_id: UUID;
  row_key: string;
  reason: HeldReason;
  line_name: string | null;
  sku: string | null;
  business_date: ISODate | null;
  status: "held" | "released";
  released_at: ISODateTime | null;
  data: { order_name?: string; qty?: Qty; price_paise?: Paise; after_paise?: Paise };
  suggested: HeldProduct | null;
  matched: HeldProduct | null;
  same_name_waiting: number;
  created_at: ISODateTime;
}

export type LedgerSource = "invoice" | "credit_note" | "import" | "return" | string;

export interface LedgerRow {
  id: UUID;
  source: LedgerSource;
  source_ref: string;
  channel: string;
  sale_date: ISODate;
  order_date: ISODate | null;
  variant_id: UUID | null;
  product_id: UUID | null;
  product_name: string | null;
  sku_snapshot: string | null;
  item_name: string | null;
  qty: Qty;
  sale_taxable_paise: Paise;
  /** Cost of the quantity; minus on a return that can be sold again. 0 when cogs_basis is "unknown" (no cost). */
  cogs_paise: Paise;
  /** On a damaged return: the cost booked as a loss. */
  returns_cost_paise: Paise;
  cogs_basis: "fifo_batch" | "sku_cost" | "unknown";
  cost_method: CostMethod | null;
  delivery_state_code: string | null;
  delivery_city: string | null;
  return_flag: boolean;
  return_reason_code: CreditReason | null;
  resellable: boolean | null;
  import_job_id: UUID | null;
  invoice_id: UUID | null;
  reverses_id: UUID | null;
  review_flags: string[];
  created_at: ISODateTime;
}

export interface LedgerRowDetail extends LedgerRow {
  returns: LedgerRow[];
  reverses: LedgerRow | null;
}

// Product costs (docs/phase-1b-screens-product-costs-design.md)
export type CostMethod = "latest_batch" | "average_batch" | "entered" | "follow_product";
/** Why there is no cost. */
export type CostMissing = "no_choice" | "no_stock" | "unclear_bill" | "average_off";

export interface CostChoice {
  id: UUID;
  product_id: UUID;
  variant_id: UUID | null;
  start_date: ISODate;
  method: CostMethod;
  unit_cost_paise: Paise | null;
  created_at: ISODateTime;
  replaced_at: ISODateTime | null;
  replaced_reason: string | null;
  /** The choice that took its place; null when it was removed. */
  replacement_id: UUID | null;
}

export interface ProductCostRow {
  id: UUID;
  name: string;
  status: string;
  sales_without_cost: number;
  choice: CostChoice | null;
}

export interface ProductCostPage extends Page<ProductCostRow> {
  average_cost_enabled: boolean;
}

export interface SkuCost {
  variant_id: UUID;
  sku: string;
  status: string;
  choice_id: UUID | null;
  method: CostMethod | null;
  own_choice: boolean;
  unit_cost_paise: Paise | null;
  missing: CostMissing | null;
}

export interface ProductCosts {
  product_id: UUID;
  name: string;
  average_cost_enabled: boolean;
  choices: CostChoice[];
  replaced: CostChoice[];
  skus: SkuCost[];
}

export interface CostedSale {
  ledger_row_id: UUID;
  source_ref: string;
  sale_date: ISODate;
  sku: string | null;
  item_name: string | null;
  qty: Qty;
  cost_paise: Paise | null;
}

export interface FillPreview {
  sales: number;
  cost_paise: Paise;
  still_without_cost: number;
  still_without_cost_by_reason: Partial<Record<CostMissing, number>>;
  items: CostedSale[];
}

export interface ChangePreview {
  sales: number;
  old_cost_paise: Paise;
  new_cost_paise: Paise;
  left_without_cost: number;
  items: (CostedSale & { old_cost_paise: Paise; missing: CostMissing | null })[];
}

export interface CostChange {
  id: UUID;
  source_ref: string;
  sale_date: ISODate;
  variant_id: UUID | null;
  old_cogs_paise: Paise;
  old_returns_cost_paise: Paise;
  new_cogs_paise: Paise;
  new_returns_cost_paise: Paise;
  new_cogs_basis: string;
  reason: string;
  created_at: ISODateTime;
}

/** One method for several products: those that get it, and those left alone because they have one. */
export interface SeveralChoices {
  product_ids: UUID[];
  left_alone: { product_id: UUID; name: string }[];
}

export interface ReturnPreview {
  qty_sold: Qty;
  qty_returned_before: Qty;
  qty: Qty;
  sale_taxable_paise: Paise;
}

// GST filings (docs/gst-filings-design.md)
export type GstFilingStatus = "filed" | "partly_filed" | "not_filed" | "not_recorded";
export type GstDocumentKind = "gstr1" | "gstr3b" | "challan" | "other";

export interface GstFilingMonth {
  period: string; // YYYY-MM
  started: boolean;
  status: GstFilingStatus;
  id: string | null;
  tax_paid_paise: number | null;
  late_fee_paise: number | null;
  documents_count: number;
}

export interface GstFilingYear {
  fy: string;
  months: GstFilingMonth[];
}

export interface GstFilingDocument {
  id: string;
  kind: GstDocumentKind;
  attachment_id: string;
  file_name: string;
  content_type: string;
  size_bytes: number;
  created_at: string;
  replaced_by_id: string | null;
  replaced_reason: string | null;
  replaced_at: string | null;
}

export interface GstFiling {
  id: string;
  period: string;
  status: GstFilingStatus;
  gstr1_filed_on: string | null;
  gstr1_arn: string | null;
  gstr3b_filed_on: string | null;
  gstr3b_arn: string | null;
  tax_paid_paise: number;
  cgst_paise: number | null;
  sgst_paise: number | null;
  igst_paise: number | null;
  paid_on: string | null;
  challan_number: string | null;
  late_fee_paise: number;
  late_fee_expense_id: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
  documents: GstFilingDocument[];
}

export interface GstFilingDetail {
  period: string;
  filing: GstFiling | null;
}
