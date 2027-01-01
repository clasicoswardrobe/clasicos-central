"""Database schema (spec section 4) as SQLAlchemy Core tables.

Enums are stored as text with CHECK constraints (easy to extend in later phases).
Every table has id, created_at, created_by and updated_at.
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    PrimaryKeyConstraint,
    String,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TIMESTAMP, UUID

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)

TS = TIMESTAMP(timezone=True)
QTY = Numeric(14, 3)
RATE = Numeric(5, 2)


def enum_check(col: str, values: list[str], name: str | None = None) -> CheckConstraint:
    vals = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{col} IN ({vals})", name=name or f"{col}_enum")


def base_cols(with_created_by: bool = True) -> list[Column]:
    cols = [
        Column("id", UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")),
        Column("created_at", TS, nullable=False, server_default=text("now()")),
        Column("updated_at", TS, nullable=False, server_default=text("now()")),
    ]
    if with_created_by:
        cols.append(Column("created_by", UUID(as_uuid=True), ForeignKey("users.id"), nullable=True))
    return cols


ROLES = ["owner", "staff"]
LOCATION_TYPES = ["godown", "store", "manufacturer", "marketplace", "damaged"]
STATUS_ACTIVE = ["active", "archived"]
MOVEMENT_TYPES = [
    "opening",
    "purchase_in",
    "sale_out",
    "return_in",
    "return_damaged",
    "adjustment",
    "write_off",
    "damaged_mark",
    "cancel_reversal",
]
CHANNELS = ["store", "shopify", "meesho", "amazon", "myntra", "online_other"]
PAYMENT_TYPES = ["cash", "upi", "card", "cod", "marketplace"]
PAYMENT_STATUSES = ["paid", "cod_pending", "cod_remitted", "marketplace_settled"]
CN_REASONS = [
    "size_issue",
    "damaged_in_transit",
    "defective",
    "colour_mismatch",
    "not_as_described",
    "customer_changed_mind",
    "delivery_failed",
    "other",
]
COUNT_REASONS = ["damaged", "lost", "miscount", "found", "other"]
WRITE_OFF_REASONS = ["damaged", "lost", "expired", "other"]
ALERT_TYPES = ["new_order", "low_stock", "out_of_stock", "system_check"]

users = Table(
    "users",
    metadata,
    *base_cols(with_created_by=False),
    Column("created_by", UUID(as_uuid=True), nullable=True),
    Column("username", String(40), nullable=False, unique=True),
    Column("full_name", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("active", Boolean, nullable=False, server_default=text("true")),
    Column("must_change_password", Boolean, nullable=False, server_default=text("false")),
    Column("last_login_at", TS),
    Column("failed_login_count", Integer, nullable=False, server_default=text("0")),
    Column("locked_until", TS),
    Column("draft_key_encrypted", LargeBinary),
    enum_check("role", ROLES),
    CheckConstraint("username = lower(username) AND length(username) BETWEEN 3 AND 40", name="username_format"),
    Index("uq_users_single_owner", "role", unique=True, postgresql_where=text("role = 'owner'")),
)

sessions = Table(
    "sessions",
    metadata,
    *base_cols(),
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True),
    Column("token_hash", Text, nullable=False, unique=True),
    Column("expires_at", TS, nullable=False),
    Column("max_expires_at", TS, nullable=False),
    Column("last_used_at", TS, nullable=False, server_default=text("now()")),
    Column("revoked_at", TS),
)

login_failures = Table(
    "login_failures",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("username", Text, nullable=False),
    Column("at", TS, nullable=False, server_default=text("now()")),
    Index("ix_login_failures_username_at", "username", "at"),
)

locations = Table(
    "locations",
    metadata,
    *base_cols(),
    Column("code", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("type", Text, nullable=False),
    Column("state_code", String(2), nullable=False),
    Column("gstin", String(15)),
    Column("address", Text),
    Column("active", Boolean, nullable=False, server_default=text("true")),
    # GST registration certificate for this GSTIN (cleared when the GSTIN changes).
    Column("gst_certificate_attachment_id", UUID(as_uuid=True), ForeignKey("attachments.id")),
    enum_check("type", LOCATION_TYPES),
)

attachments = Table(
    "attachments",
    metadata,
    *base_cols(),
    Column("file_name", Text, nullable=False),
    Column("content_type", Text, nullable=False),
    Column("size_bytes", BigInteger, nullable=False),
    Column("storage_key", Text, nullable=False, unique=True),
    Column("sha256", String(64), nullable=False),
    Column("purpose", Text, nullable=False, server_default=text("'expense_bill'")),
)

categories = Table(
    "categories",
    metadata,
    *base_cols(),
    Column("code", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("field_definitions", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("variant_axes", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("hsn_default", String(8)),
    Column("gst_rate_default", RATE),
    Column("qty_unit", Text, nullable=False, server_default=text("'piece'")),
    Column("version", Integer, nullable=False, server_default=text("1")),
    enum_check("qty_unit", ["piece", "metre"]),
)

products = Table(
    "products",
    metadata,
    *base_cols(),
    Column("category_id", UUID(as_uuid=True), ForeignKey("categories.id"), nullable=False, index=True),
    Column("name", Text, nullable=False),
    Column("description", Text),
    Column("hsn_code", String(8)),
    Column("gst_rate", RATE),
    Column("attributes", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("images", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("shopify_product_id", Text, unique=True),
    Column("status", Text, nullable=False, server_default=text("'active'")),
    enum_check("status", STATUS_ACTIVE),
)

variants = Table(
    "variants",
    metadata,
    *base_cols(),
    Column("product_id", UUID(as_uuid=True), ForeignKey("products.id"), nullable=False, index=True),
    Column("sku", Text, nullable=False, unique=True),
    Column("attributes", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("selling_price_paise", BigInteger, nullable=False),
    Column("minimum_level", QTY),
    Column("shopify_variant_id", Text),
    Column("status", Text, nullable=False, server_default=text("'active'")),
    enum_check("status", STATUS_ACTIVE),
    CheckConstraint("selling_price_paise >= 0", name="price_nonneg"),
)

price_history = Table(
    "price_history",
    metadata,
    *base_cols(),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False, index=True),
    Column("price_paise", BigInteger, nullable=False),
    Column("effective_from", TS, nullable=False, server_default=text("now()")),
    Column("changed_by", UUID(as_uuid=True), ForeignKey("users.id")),
)

suppliers = Table(
    "suppliers",
    metadata,
    *base_cols(),
    Column("name", Text, nullable=False),
    Column("gstin", String(15)),
    Column("state_code", String(2)),
    Column("phone_encrypted", LargeBinary),
    Column("active", Boolean, nullable=False, server_default=text("true")),
    Column("contact_name", Text),
    Column("email_encrypted", LargeBinary),
    Column("city", Text),
)

purchases = Table(
    "purchases",
    metadata,
    *base_cols(),
    Column("supplier_id", UUID(as_uuid=True), ForeignKey("suppliers.id"), nullable=False),
    Column("location_id", UUID(as_uuid=True), ForeignKey("locations.id"), nullable=False),
    Column("bill_number", Text, nullable=False),
    Column("bill_date", Date, nullable=False),
    Column("transport_paise", BigInteger, nullable=False, server_default=text("0")),
    Column("other_charges_paise", BigInteger, nullable=False, server_default=text("0")),
    Column("gst_paise", BigInteger, nullable=False, server_default=text("0")),
    Column("total_paise", BigInteger, nullable=False),
    Column("notes", Text),
    Column("idempotency_key", Text, unique=True),
    Column("status", Text, nullable=False, server_default=text("'active'")),
    Column("reversed_at", TS),
    Column("reverse_reason", Text),
    # Supplier payment (migration 0004). Older bills are taken as paid with no mode.
    Column("payment_status", Text, nullable=False, server_default=text("'paid'"), index=True),
    Column("payment_mode", Text),
    Column("paid_on", Date),
    Column("due_date", Date),
    Column("bill_attachment_id", UUID(as_uuid=True), ForeignKey("attachments.id")),
    enum_check("status", ["active", "reversed"]),
    UniqueConstraint("supplier_id", "bill_number", name="uq_purchases_supplier_bill"),
)

# Unfinished purchases kept on the server (migration 0004); recording one deletes it.
purchase_drafts = Table(
    "purchase_drafts",
    metadata,
    *base_cols(),
    Column("supplier_id", UUID(as_uuid=True), ForeignKey("suppliers.id")),
    Column("location_id", UUID(as_uuid=True), ForeignKey("locations.id")),
    Column("bill_number", Text),
    Column("bill_date", Date),
    Column("total_paise", BigInteger, nullable=False, server_default=text("0")),
    Column("lines_count", Integer, nullable=False, server_default=text("0")),
    Column("data", JSONB, nullable=False),
)

purchase_lines = Table(
    "purchase_lines",
    metadata,
    *base_cols(),
    Column("purchase_id", UUID(as_uuid=True), ForeignKey("purchases.id"), nullable=False, index=True),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False),
    Column("qty", QTY, nullable=False),
    Column("unit_price_paise", BigInteger, nullable=False),
    Column("gst_rate", RATE, nullable=False),
    Column("line_total_paise", BigInteger, nullable=False),
    Column("landed_unit_cost_paise", BigInteger, nullable=False),
    CheckConstraint("qty > 0", name="qty_pos"),
)

batches = Table(
    "batches",
    metadata,
    *base_cols(),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False),
    Column("location_id", UUID(as_uuid=True), ForeignKey("locations.id"), nullable=False),
    Column("purchase_line_id", UUID(as_uuid=True), ForeignKey("purchase_lines.id")),
    Column("source_batch_id", UUID(as_uuid=True), ForeignKey("batches.id")),
    Column("origin", Text, nullable=False),
    Column("qty_received", QTY, nullable=False),
    Column("qty_remaining", QTY, nullable=False),
    Column("unit_cost_paise", BigInteger, nullable=False),
    Column("received_at", TS, nullable=False, server_default=text("now()")),
    CheckConstraint("qty_remaining >= 0", name="remaining_nonneg"),
    CheckConstraint("unit_cost_paise >= 0", name="cost_nonneg"),
    enum_check("origin", ["purchase", "opening", "damaged_move", "return_damaged", "adjustment"]),
    Index("ix_batches_fifo", "variant_id", "location_id", "received_at"),
)

stock_movements = Table(
    "stock_movements",
    metadata,
    *base_cols(),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False),
    Column("location_id", UUID(as_uuid=True), ForeignKey("locations.id"), nullable=False),
    Column("qty_delta", QTY, nullable=False),
    Column("movement_type", Text, nullable=False),
    Column("batch_id", UUID(as_uuid=True), ForeignKey("batches.id")),
    Column("unit_cost_paise", BigInteger),
    Column("ref_type", Text),
    Column("ref_id", UUID(as_uuid=True)),
    Column("reason", Text),
    enum_check("movement_type", MOVEMENT_TYPES),
    CheckConstraint("qty_delta <> 0", name="delta_nonzero"),
    CheckConstraint(
        "movement_type NOT IN ('adjustment','write_off','damaged_mark') OR reason IS NOT NULL",
        name="reason_required",
    ),
    Index("ix_stock_movements_variant_location", "variant_id", "location_id", "created_at"),
    Index("ix_stock_movements_ref", "ref_type", "ref_id"),
)

stock_balances = Table(
    "stock_balances",
    metadata,
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False),
    Column("location_id", UUID(as_uuid=True), ForeignKey("locations.id"), nullable=False),
    Column("qty_on_hand", QTY, nullable=False, server_default=text("0")),
    Column("updated_at", TS, nullable=False, server_default=text("now()")),
    PrimaryKeyConstraint("variant_id", "location_id"),
    CheckConstraint("qty_on_hand >= 0", name="nonneg"),
)

number_series = Table(
    "number_series",
    metadata,
    Column("series_code", Text, nullable=False),
    Column("financial_year", String(7), nullable=False),
    Column("prefix", Text, nullable=False),
    Column("next_value", Integer, nullable=False, server_default=text("1")),
    Column("created_at", TS, nullable=False, server_default=text("now()")),
    Column("updated_at", TS, nullable=False, server_default=text("now()")),
    PrimaryKeyConstraint("series_code", "financial_year"),
)

# Versioned GST rates (e.g. apparel: 5% up to Rs 2,500 a piece, 18% above). A new rate is a new
# row with a later effective_from; rows are never edited, so old invoices keep the rate they used.
gst_rate_rules = Table(
    "gst_rate_rules",
    metadata,
    *base_cols(),
    Column("category_id", UUID(as_uuid=True), ForeignKey("categories.id")),
    Column("hsn_prefix", String(8)),  # 2, 4, 6 or 8 digits; matches product HSN codes that start with it
    Column("threshold_paise", BigInteger),  # NULL: flat rate (rate_below)
    Column("rate_below", RATE, nullable=False),  # applies when the value is at or below the threshold
    Column("rate_above", RATE),
    Column("threshold_basis", Text),  # 'price_incl_gst' or 'taxable_value' (CA to confirm)
    Column("threshold_after_discount", Boolean),  # test the price after discounts? (CA to confirm)
    Column("effective_from", Date, nullable=False),
    Column("notes", Text),
    CheckConstraint("(category_id IS NULL) <> (hsn_prefix IS NULL)", name="one_target"),
    CheckConstraint("hsn_prefix IS NULL OR hsn_prefix ~ '^([0-9]{2}){1,4}$'", name="hsn_prefix_digits"),
    CheckConstraint(
        "(threshold_paise IS NULL AND rate_above IS NULL AND threshold_basis IS NULL"
        " AND threshold_after_discount IS NULL)"
        " OR (threshold_paise > 0 AND rate_above IS NOT NULL AND threshold_basis IS NOT NULL"
        " AND threshold_after_discount IS NOT NULL)",
        name="threshold_complete",
    ),
    CheckConstraint(
        "threshold_basis IS NULL OR threshold_basis IN ('price_incl_gst', 'taxable_value')", name="threshold_basis_enum"
    ),
    Index(
        "uq_gst_rate_rules_category_from",
        "category_id",
        "effective_from",
        unique=True,
        postgresql_where=text("category_id IS NOT NULL"),
    ),
    Index(
        "uq_gst_rate_rules_hsn_from",
        "hsn_prefix",
        "effective_from",
        unique=True,
        postgresql_where=text("hsn_prefix IS NOT NULL"),
    ),
)

customers = Table(
    "customers",
    metadata,
    *base_cols(),
    Column("name", Text, nullable=False),
    Column("phone_encrypted", LargeBinary, nullable=False),
    Column("phone_hash", LargeBinary, nullable=False, unique=True),
    Column("email_encrypted", LargeBinary),
    Column("address_encrypted", LargeBinary),
    Column("state_code", String(2)),
    Column("marketing_consent", Text, nullable=False, server_default=text("'not_asked'")),
    Column("marketing_consent_at", TS),
    enum_check("marketing_consent", ["yes", "no", "not_asked"]),
)

invoices = Table(
    "invoices",
    metadata,
    *base_cols(),
    Column("invoice_number", Text, unique=True),
    Column("financial_year", String(7), nullable=False),
    Column("invoice_date", Date, nullable=False),
    Column("location_id", UUID(as_uuid=True), ForeignKey("locations.id"), nullable=False),
    Column("customer_id", UUID(as_uuid=True), ForeignKey("customers.id")),
    Column("channel", Text, nullable=False),
    Column("channel_order_ref", Text),
    Column("place_of_supply_state", String(2), nullable=False),
    Column("seller_gstin", String(15), nullable=False),  # the location's GSTIN when the invoice was issued
    Column("coupon_code", Text),
    Column("payment_type", Text, nullable=False),
    Column("payment_status", Text, nullable=False),
    Column("payment_received_at", TS),
    Column("subtotal_paise", BigInteger, nullable=False),
    Column("discount_paise", BigInteger, nullable=False),
    Column("taxable_paise", BigInteger, nullable=False),
    Column("cgst_paise", BigInteger, nullable=False),
    Column("sgst_paise", BigInteger, nullable=False),
    Column("igst_paise", BigInteger, nullable=False),
    Column("total_paise", BigInteger, nullable=False),
    Column("status", Text, nullable=False, server_default=text("'issued'")),
    Column("cancel_reason", Text),
    Column("cancelled_at", TS),
    Column("idempotency_key", Text, unique=True),
    Column("dispatched_at", TS),
    enum_check("channel", CHANNELS),
    enum_check("payment_type", PAYMENT_TYPES),
    enum_check("payment_status", PAYMENT_STATUSES),
    enum_check("status", ["issued", "cancelled"]),
    CheckConstraint("status <> 'cancelled' OR cancel_reason IS NOT NULL", name="cancel_reason_required"),
    Index("ix_invoices_date", "invoice_date"),
    Index("ix_invoices_created_by", "created_by", "invoice_date"),
)

invoice_lines = Table(
    "invoice_lines",
    metadata,
    *base_cols(),
    Column("invoice_id", UUID(as_uuid=True), ForeignKey("invoices.id"), nullable=False, index=True),
    Column("line_no", Integer, nullable=False),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False),
    Column("product_name_snapshot", Text, nullable=False),
    Column("sku_snapshot", Text, nullable=False),
    Column("hsn_code", String(8), nullable=False),
    Column("gst_rate", RATE, nullable=False),
    Column("gst_rate_rule_id", UUID(as_uuid=True), ForeignKey("gst_rate_rules.id")),  # NULL: product rate used
    Column("rate_test_value_paise", BigInteger),  # per-unit value compared with the rule's threshold
    Column("qty", QTY, nullable=False),
    Column("unit_price_paise", BigInteger, nullable=False),
    Column("line_discount_paise", BigInteger, nullable=False, server_default=text("0")),
    Column("invoice_discount_share_paise", BigInteger, nullable=False, server_default=text("0")),
    Column("gift_reason", Text),
    Column("taxable_paise", BigInteger, nullable=False),
    Column("cgst_paise", BigInteger, nullable=False),
    Column("sgst_paise", BigInteger, nullable=False),
    Column("igst_paise", BigInteger, nullable=False),
    Column("line_total_paise", BigInteger, nullable=False),
    Column("cost_paise", BigInteger, nullable=False),
    Column("batch_id", UUID(as_uuid=True), ForeignKey("batches.id")),
)

# A line may consume several batches (FIFO split); this keeps each part so that a
# cancellation or return can restore exactly the batches the sale took from.
invoice_line_batches = Table(
    "invoice_line_batches",
    metadata,
    *base_cols(),
    Column("invoice_line_id", UUID(as_uuid=True), ForeignKey("invoice_lines.id"), nullable=False, index=True),
    Column("batch_id", UUID(as_uuid=True), ForeignKey("batches.id"), nullable=False),
    Column("qty", QTY, nullable=False),
    Column("qty_returned", QTY, nullable=False, server_default=text("0")),
    Column("unit_cost_paise", BigInteger, nullable=False),
    CheckConstraint("qty_returned >= 0 AND qty_returned <= qty", name="returned_le_qty"),
)

credit_notes = Table(
    "credit_notes",
    metadata,
    *base_cols(),
    Column("credit_note_number", Text, nullable=False, unique=True),
    Column("financial_year", String(7), nullable=False),
    Column("credit_note_date", Date, nullable=False),
    Column("invoice_id", UUID(as_uuid=True), ForeignKey("invoices.id"), nullable=False, index=True),
    Column("reason_code", Text, nullable=False),
    Column("reason_text", Text),
    Column("subtotal_paise", BigInteger, nullable=False),
    Column("taxable_paise", BigInteger, nullable=False),
    Column("cgst_paise", BigInteger, nullable=False),
    Column("sgst_paise", BigInteger, nullable=False),
    Column("igst_paise", BigInteger, nullable=False),
    Column("total_paise", BigInteger, nullable=False),
    Column("idempotency_key", Text, unique=True),
    enum_check("reason_code", CN_REASONS),
)

credit_note_lines = Table(
    "credit_note_lines",
    metadata,
    *base_cols(),
    Column("credit_note_id", UUID(as_uuid=True), ForeignKey("credit_notes.id"), nullable=False, index=True),
    Column("invoice_line_id", UUID(as_uuid=True), ForeignKey("invoice_lines.id"), nullable=False, index=True),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False),
    Column("kind", Text, nullable=False, server_default=text("'return'")),
    Column("qty", QTY, nullable=False),
    Column("resellable", Boolean),
    Column("reason_code", Text, nullable=False),
    Column("reason_text", Text),
    Column("taxable_paise", BigInteger, nullable=False),
    Column("cgst_paise", BigInteger, nullable=False),
    Column("sgst_paise", BigInteger, nullable=False),
    Column("igst_paise", BigInteger, nullable=False),
    Column("total_paise", BigInteger, nullable=False),
    Column("cost_paise", BigInteger, nullable=False, server_default=text("0")),
    enum_check("kind", ["return", "discount"]),
    enum_check("reason_code", CN_REASONS),
)

expense_categories = Table(
    "expense_categories",
    metadata,
    *base_cols(),
    Column("name", Text, nullable=False),
    Column("type", Text, nullable=False),
    Column("scope", Text, nullable=False),
    Column("channel", Text),
    Column("cost_kind", Text, nullable=False),
    Column("is_marketing", Boolean, nullable=False, server_default=text("false")),
    Column("active", Boolean, nullable=False, server_default=text("true")),
    Column("system_code", Text, unique=True),  # a fixed tag the system looks up, e.g. gst_late_fee (0010)
    enum_check("type", ["expense", "income"]),
    enum_check("scope", ["channel", "store", "business"]),
    enum_check("cost_kind", ["direct", "shared"]),
    CheckConstraint("scope <> 'channel' OR channel IS NOT NULL", name="channel_required"),
    UniqueConstraint("name", "type", name="uq_expense_categories_name_type"),
)

expenses = Table(
    "expenses",
    metadata,
    *base_cols(),
    Column("category_id", UUID(as_uuid=True), ForeignKey("expense_categories.id"), nullable=False),
    Column("expense_date", Date, nullable=False),
    Column("amount_paise", BigInteger, nullable=False),
    Column("gst_paise", BigInteger, nullable=False, server_default=text("0")),
    Column("total_paise", BigInteger, nullable=False),
    Column("scope", Text, nullable=False),
    Column("channel", Text),
    Column("location_id", UUID(as_uuid=True), ForeignKey("locations.id")),
    Column("shared_rule_code", Text),
    Column("vendor_name", Text),
    Column("bill_attachment_id", UUID(as_uuid=True), ForeignKey("attachments.id")),
    Column("notes", Text),
    Column("idempotency_key", Text, unique=True),
    enum_check("scope", ["channel", "store", "business"]),
    Index("ix_expenses_date", "expense_date"),
)

write_offs = Table(
    "write_offs",
    metadata,
    *base_cols(),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False),
    Column("location_id", UUID(as_uuid=True), ForeignKey("locations.id"), nullable=False),
    Column("qty", QTY, nullable=False),
    Column("reason", Text, nullable=False),
    Column("reason_text", Text),
    Column("cost_paise", BigInteger),
    Column("status", Text, nullable=False, server_default=text("'pending'")),
    Column("requested_by", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False),
    Column("decided_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("decided_at", TS),
    Column("decision_note", Text),
    Column("movement_id", UUID(as_uuid=True), ForeignKey("stock_movements.id")),
    enum_check("reason", WRITE_OFF_REASONS),
    enum_check("status", ["pending", "approved", "rejected"]),
)

counts = Table(
    "counts",
    metadata,
    *base_cols(),
    Column("location_id", UUID(as_uuid=True), ForeignKey("locations.id"), nullable=False),
    Column("period", String(7), nullable=False),
    Column("status", Text, nullable=False, server_default=text("'open'")),
    Column("opened_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("submitted_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("submitted_at", TS),
    enum_check("status", ["open", "submitted"]),
    UniqueConstraint("location_id", "period", name="uq_counts_location_period"),
)

count_lines = Table(
    "count_lines",
    metadata,
    *base_cols(),
    Column("count_id", UUID(as_uuid=True), ForeignKey("counts.id"), nullable=False, index=True),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False),
    Column("system_qty_at_submit", QTY),
    Column("counted_qty", QTY, nullable=False),
    Column("gap_qty", QTY),
    Column("reason", Text),
    Column("adjustment_movement_id", UUID(as_uuid=True), ForeignKey("stock_movements.id")),
    UniqueConstraint("count_id", "variant_id", name="uq_count_lines_count_variant"),
    CheckConstraint("counted_qty >= 0", name="counted_nonneg"),
)

alerts = Table(
    "alerts",
    metadata,
    *base_cols(),
    Column("alert_type", Text, nullable=False),
    Column("alert_key", Text, nullable=False),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id")),
    Column("location_id", UUID(as_uuid=True), ForeignKey("locations.id")),
    Column("message", Text, nullable=False),
    Column("payload", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("status", Text, nullable=False, server_default=text("'open'")),
    Column("seen_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("seen_at", TS),
    Column("cleared_at", TS),
    enum_check("alert_type", ALERT_TYPES),
    enum_check("status", ["open", "seen", "cleared"]),
    # One live (open or seen) alert per type and key (variant+location for stock alerts).
    Index(
        "uq_alerts_live",
        "alert_type",
        "alert_key",
        unique=True,
        postgresql_where=text("status IN ('open','seen')"),
    ),
    Index("ix_alerts_updated_at", "updated_at"),
)

audit_events = Table(
    "audit_events",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("action", Text, nullable=False),
    Column("entity", Text),
    Column("entity_id", Text),
    Column("details", JSONB),
    Column("at", TS, nullable=False, server_default=text("now()")),
    Index("ix_audit_events_at", "at"),
)

# The Shopify products import (Phase 1a) and the five Phase 1b imports (design note P1).
IMPORT_TYPES = ["shopify_products", "shopify_orders", "razorpay", "meta_ads", "daily_totals", "sales_history"]
IMPORT_STATUSES = ["dry_run", "running", "completed", "failed", "cancelled"]

import_jobs = Table(
    "import_jobs",
    metadata,
    *base_cols(),
    Column("type", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("file_attachment_id", UUID(as_uuid=True), ForeignKey("attachments.id")),
    Column("images_attachment_id", UUID(as_uuid=True), ForeignKey("attachments.id")),
    Column("options", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("rows_total", Integer, nullable=False, server_default=text("0")),
    Column("rows_ok", Integer, nullable=False, server_default=text("0")),
    Column("rows_failed", Integer, nullable=False, server_default=text("0")),
    Column("rows_skipped", Integer, nullable=False, server_default=text("0")),
    Column("error_report", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("result", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    # Phase 1b (migration 0007, design note P1 to P13)
    Column("channel", Text),
    Column("period_start", Date),
    Column("period_end", Date),
    Column("rows_duplicate", Integer, nullable=False, server_default=text("0")),
    Column("rows_held", Integer, nullable=False, server_default=text("0")),
    Column("summary", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("chunks_committed", Integer, nullable=False, server_default=text("0")),
    Column("source_sha256", String(64)),
    Column("delete_after", Date),
    Column("cancel_reason", Text),
    Column("cancelled_at", TS),
    Column("cancelled_by", UUID(as_uuid=True), ForeignKey("users.id")),
    enum_check("type", IMPORT_TYPES),
    enum_check("status", IMPORT_STATUSES),
    enum_check("channel", CHANNELS),
    Index("ix_import_jobs_type_source_sha256", "type", "source_sha256"),
    Index("ix_import_jobs_created_at", "created_at"),
)

# Phase 1b sales ledger (migration 0006, spec 4.1): one row per sold line, from invoices and imports.
# Rows with source 'invoice' are append-only (trigger); import rows may get their cost set later.
LEDGER_SOURCES = ["invoice", "import", "history", "return"]
COGS_BASES = ["fifo_batch", "sku_cost", "unknown"]

sales_ledger = Table(
    "sales_ledger",
    metadata,
    *base_cols(),
    Column("source", Text, nullable=False),
    Column("source_ref", Text, nullable=False),
    Column("invoice_line_id", UUID(as_uuid=True), ForeignKey("invoice_lines.id"), index=True),
    Column("channel", Text, nullable=False),
    Column("location_id", UUID(as_uuid=True), ForeignKey("locations.id")),
    Column("sale_date", Date, nullable=False),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id")),
    Column("product_id", UUID(as_uuid=True), ForeignKey("products.id")),
    Column("category_id", UUID(as_uuid=True), ForeignKey("categories.id")),
    Column("sku_snapshot", Text),
    Column("item_name", Text),  # the item's name as the channel wrote it (Shopify rows)
    Column("qty", QTY, nullable=False),
    Column("sale_taxable_paise", BigInteger, nullable=False),
    Column("cogs_paise", BigInteger, nullable=False, server_default=text("0")),
    Column("returns_cost_paise", BigInteger, nullable=False, server_default=text("0")),
    Column("cogs_basis", Text, nullable=False),
    Column("delivery_state_code", String(2)),
    Column("delivery_city", Text),
    Column("return_flag", Boolean, nullable=False, server_default=text("false")),
    Column("return_reason_code", Text),
    Column("resellable", Boolean),
    Column("import_job_id", UUID(as_uuid=True), ForeignKey("import_jobs.id"), index=True),
    Column("external_invoice_no", Text),
    Column("review_flags", ARRAY(Text), nullable=False, server_default=text("'{}'")),
    # Phase 1b increment 3 (migration 0008)
    Column("order_date", Date),
    Column("reverses_id", UUID(as_uuid=True), ForeignKey("sales_ledger.id"), index=True),
    Column("cost_choice_id", UUID(as_uuid=True), ForeignKey("sku_cost_choices.id")),  # increment 4 (migration 0013)
    UniqueConstraint("source", "source_ref", name="uq_sales_ledger_source_source_ref"),
    enum_check("source", LEDGER_SOURCES),
    enum_check("channel", CHANNELS),
    enum_check("cogs_basis", COGS_BASES),
    CheckConstraint("source <> 'invoice' OR invoice_line_id IS NOT NULL", name="invoice_line_required"),
    CheckConstraint("(source = 'return') = (reverses_id IS NOT NULL)", name="return_links_a_row"),
    Index("ix_sales_ledger_channel_sale_date", "channel", "sale_date"),
    Index("ix_sales_ledger_variant_id_sale_date", "variant_id", "sale_date"),
    Index("ix_sales_ledger_location_id_sale_date", "location_id", "sale_date"),
)

# Phase 1b increment 4 (migration 0013): how an imported sale's cost is worked out, per product or SKU, from a date.
COST_METHODS = ["latest_batch", "average_batch", "entered", "follow_product"]

sku_cost_choices = Table(
    "sku_cost_choices",
    metadata,
    *base_cols(),
    Column("product_id", UUID(as_uuid=True), ForeignKey("products.id"), nullable=False, index=True),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id")),  # NULL: the whole product
    Column("start_date", Date, nullable=False),
    Column("method", Text, nullable=False),
    Column("unit_cost_paise", BigInteger),
    Column("replaced_at", TS),
    Column("replaced_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("replaced_reason", Text),
    # the choice that took its place; NULL with replaced_at set: removed
    Column("replacement_id", UUID(as_uuid=True), ForeignKey("sku_cost_choices.id")),
    enum_check("method", COST_METHODS),
    CheckConstraint("(method = 'entered') = (unit_cost_paise IS NOT NULL)", name="entered_has_cost"),
    CheckConstraint("unit_cost_paise > 0", name="cost_pos"),
    CheckConstraint("method <> 'follow_product' OR variant_id IS NOT NULL", name="follow_is_for_a_sku"),
    CheckConstraint("(replaced_at IS NULL) = (replaced_reason IS NULL)", name="replaced_has_reason"),
    CheckConstraint("replacement_id IS NULL OR replaced_at IS NOT NULL", name="replacement_is_replaced"),
    Index(
        "uq_sku_cost_choices_in_force",
        "product_id",
        "variant_id",
        "start_date",
        unique=True,
        postgresql_where=text("replaced_at IS NULL"),
        postgresql_nulls_not_distinct=True,
    ),
)

# Each change of a saved cost. Append-only (trigger). No foreign key to the ledger row: the history outlives an undo.
sku_cost_changes = Table(
    "sku_cost_changes",
    metadata,
    *base_cols(),
    Column("ledger_row_id", UUID(as_uuid=True), nullable=False, index=True),
    Column("source_ref", Text, nullable=False),
    Column("sale_date", Date, nullable=False),
    Column("product_id", UUID(as_uuid=True), ForeignKey("products.id"), nullable=False, index=True),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False),
    Column("old_cogs_paise", BigInteger, nullable=False),
    Column("old_returns_cost_paise", BigInteger, nullable=False),
    Column("new_cogs_paise", BigInteger, nullable=False),
    Column("new_returns_cost_paise", BigInteger, nullable=False),
    Column("new_cogs_basis", Text, nullable=False),
    Column("old_choice_id", UUID(as_uuid=True), ForeignKey("sku_cost_choices.id")),
    Column("new_choice_id", UUID(as_uuid=True), ForeignKey("sku_cost_choices.id")),
    Column("reason", Text, nullable=False),
)

# Phase 1b increment 3 (migration 0008): Shopify item name -> variant, set once by the owner (decision 38).
shopify_line_map = Table(
    "shopify_line_map",
    metadata,
    *base_cols(),
    Column("line_name", Text, nullable=False),
    Column("name_key", Text, nullable=False, unique=True),
    Column("variant_id", UUID(as_uuid=True), ForeignKey("variants.id"), nullable=False),
)

HELD_REASONS = ["unmapped", "unknown_sku", "shipping_charged"]

# Import rows waiting for the owner. ``data`` holds only the parsed figures needed to write the row later.
held_rows = Table(
    "held_rows",
    metadata,
    *base_cols(),
    Column("import_job_id", UUID(as_uuid=True), ForeignKey("import_jobs.id"), nullable=False, index=True),
    Column("type", Text, nullable=False),
    Column("row_key", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("line_name", Text),
    Column("sku", Text),
    Column("business_date", Date),
    Column("data", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("status", Text, nullable=False, server_default=text("'held'")),
    Column("released_at", TS),
    Column("released_by", UUID(as_uuid=True), ForeignKey("users.id")),
    Column("ledger_row_id", UUID(as_uuid=True), ForeignKey("sales_ledger.id")),
    UniqueConstraint("type", "row_key", name="uq_held_rows_type_row_key"),
    enum_check("type", ["shopify_orders"]),
    enum_check("reason", HELD_REASONS),
    enum_check("status", ["held", "released"]),
    Index("ix_held_rows_status_line_name", "status", "line_name"),
)

idempotency_keys = Table(
    "idempotency_keys",
    metadata,
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.id"), nullable=False),
    Column("key", Text, nullable=False),
    Column("endpoint", Text, nullable=False),
    Column("request_hash", String(64), nullable=False),
    Column("status_code", Integer),
    Column("response_body", JSONB),
    Column("created_at", TS, nullable=False, server_default=text("now()")),
    PrimaryKeyConstraint("user_id", "key"),
)

backup_runs = Table(
    "backup_runs",
    metadata,
    *base_cols(),
    Column("kind", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("started_at", TS, nullable=False, server_default=text("now()")),
    Column("finished_at", TS),
    Column("size_bytes", BigInteger),
    Column("location", Text),
    Column("details", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    enum_check("kind", ["backup", "verify"]),
    enum_check("status", ["running", "ok", "failed"]),
)

# Raw DDL applied after the tables (append-only ledger, updated_at trigger).
POST_DDL = [
    """
    CREATE OR REPLACE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'restrict_violation';
    END $$;
    """,
    """
    CREATE TRIGGER stock_movements_append_only BEFORE UPDATE OR DELETE ON stock_movements
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
    """,
    """
    CREATE TRIGGER gst_rate_rules_no_update BEFORE UPDATE ON gst_rate_rules
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
    """,
    """
    CREATE TRIGGER credit_notes_append_only BEFORE UPDATE OR DELETE ON credit_notes
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
    """,
    """
    CREATE TRIGGER credit_note_lines_append_only BEFORE UPDATE OR DELETE ON credit_note_lines
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
    """,
]


# GST filings (docs/gst-filings-design.md). Nothing is deleted: both tables refuse DELETE (0010).
GST_DOCUMENT_KINDS = ["gstr1", "gstr3b", "challan", "other"]

gst_filings = Table(
    "gst_filings",
    metadata,
    *base_cols(),
    Column("period", Date, nullable=False, unique=True),
    Column("gstr1_filed_on", Date),
    Column("gstr1_arn", Text),
    Column("gstr3b_filed_on", Date),
    Column("gstr3b_arn", Text),
    Column("tax_paid_paise", BigInteger, nullable=False, server_default=text("0")),
    Column("cgst_paise", BigInteger),
    Column("sgst_paise", BigInteger),
    Column("igst_paise", BigInteger),
    Column("paid_on", Date),
    Column("challan_number", Text),
    Column("late_fee_paise", BigInteger, nullable=False, server_default=text("0")),
    Column("late_fee_expense_id", UUID(as_uuid=True), ForeignKey("expenses.id")),
    Column("notes", Text),
    Column("idempotency_key", Text, unique=True),
    CheckConstraint("EXTRACT(DAY FROM period) = 1", name="period_first_day"),
    CheckConstraint(
        "tax_paid_paise >= 0 AND late_fee_paise >= 0 AND coalesce(cgst_paise, 0) >= 0 "
        "AND coalesce(sgst_paise, 0) >= 0 AND coalesce(igst_paise, 0) >= 0",
        name="amounts_nonneg",
    ),
)

gst_filing_documents = Table(
    "gst_filing_documents",
    metadata,
    *base_cols(),
    Column("filing_id", UUID(as_uuid=True), ForeignKey("gst_filings.id"), nullable=False, index=True),
    Column("kind", Text, nullable=False),
    Column("attachment_id", UUID(as_uuid=True), ForeignKey("attachments.id"), nullable=False),
    Column("replaced_by_id", UUID(as_uuid=True), ForeignKey("gst_filing_documents.id")),
    Column("replaced_reason", Text),
    Column("replaced_at", TS),
    enum_check("kind", GST_DOCUMENT_KINDS),
    CheckConstraint("replaced_by_id IS NULL OR replaced_reason IS NOT NULL", name="replaced_reason"),
)


# Texts written once for every product page (docs/product-page-design.md, R-1): one row per text.
SHOP_TEXT_KEYS = ["shipping", "returns", "disclaimer"]

shop_settings = Table(
    "shop_settings",
    metadata,
    Column("key", Text, primary_key=True),
    Column("value", Text),
    Column("updated_at", TS, nullable=False, server_default=text("now()")),
    Column("updated_by", UUID(as_uuid=True), ForeignKey("users.id")),
    enum_check("key", SHOP_TEXT_KEYS),
)
