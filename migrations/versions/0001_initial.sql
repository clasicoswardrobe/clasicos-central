CREATE TABLE login_failures (
	id BIGSERIAL NOT NULL, 
	username TEXT NOT NULL, 
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_login_failures PRIMARY KEY (id)
);

CREATE INDEX ix_login_failures_username_at ON login_failures (username, at);

CREATE TABLE number_series (
	series_code TEXT NOT NULL, 
	financial_year VARCHAR(7) NOT NULL, 
	prefix TEXT NOT NULL, 
	next_value INTEGER DEFAULT 1 NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_number_series PRIMARY KEY (series_code, financial_year)
);

CREATE TABLE users (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	username VARCHAR(40) NOT NULL, 
	full_name TEXT NOT NULL, 
	role TEXT NOT NULL, 
	password_hash TEXT NOT NULL, 
	active BOOLEAN DEFAULT true NOT NULL, 
	must_change_password BOOLEAN DEFAULT false NOT NULL, 
	last_login_at TIMESTAMP WITH TIME ZONE, 
	failed_login_count INTEGER DEFAULT 0 NOT NULL, 
	locked_until TIMESTAMP WITH TIME ZONE, 
	CONSTRAINT pk_users PRIMARY KEY (id), 
	CONSTRAINT ck_users_role_enum CHECK (role IN ('owner', 'staff')), 
	CONSTRAINT ck_users_username_format CHECK (username = lower(username) AND length(username) BETWEEN 3 AND 40), 
	CONSTRAINT uq_users_username UNIQUE (username)
);

CREATE UNIQUE INDEX uq_users_single_owner ON users (role) WHERE role = 'owner';

CREATE TABLE attachments (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	file_name TEXT NOT NULL, 
	content_type TEXT NOT NULL, 
	size_bytes BIGINT NOT NULL, 
	storage_key TEXT NOT NULL, 
	sha256 VARCHAR(64) NOT NULL, 
	purpose TEXT DEFAULT 'expense_bill' NOT NULL, 
	CONSTRAINT pk_attachments PRIMARY KEY (id), 
	CONSTRAINT fk_attachments_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT uq_attachments_storage_key UNIQUE (storage_key)
);

CREATE TABLE audit_events (
	id BIGSERIAL NOT NULL, 
	user_id UUID, 
	action TEXT NOT NULL, 
	entity TEXT, 
	entity_id TEXT, 
	details JSONB, 
	at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_audit_events PRIMARY KEY (id), 
	CONSTRAINT fk_audit_events_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_audit_events_at ON audit_events (at);

CREATE TABLE backup_runs (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	kind TEXT NOT NULL, 
	status TEXT NOT NULL, 
	started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	finished_at TIMESTAMP WITH TIME ZONE, 
	size_bytes BIGINT, 
	location TEXT, 
	details JSONB DEFAULT '{}'::jsonb NOT NULL, 
	CONSTRAINT pk_backup_runs PRIMARY KEY (id), 
	CONSTRAINT ck_backup_runs_kind_enum CHECK (kind IN ('backup', 'verify')), 
	CONSTRAINT ck_backup_runs_status_enum CHECK (status IN ('running', 'ok', 'failed')), 
	CONSTRAINT fk_backup_runs_created_by_users FOREIGN KEY(created_by) REFERENCES users (id)
);

CREATE TABLE categories (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	code TEXT NOT NULL, 
	name TEXT NOT NULL, 
	field_definitions JSONB DEFAULT '[]'::jsonb NOT NULL, 
	variant_axes JSONB DEFAULT '[]'::jsonb NOT NULL, 
	hsn_default VARCHAR(8), 
	gst_rate_default NUMERIC(5, 2), 
	qty_unit TEXT DEFAULT 'piece' NOT NULL, 
	version INTEGER DEFAULT 1 NOT NULL, 
	CONSTRAINT pk_categories PRIMARY KEY (id), 
	CONSTRAINT ck_categories_qty_unit_enum CHECK (qty_unit IN ('piece', 'metre')), 
	CONSTRAINT fk_categories_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT uq_categories_code UNIQUE (code)
);

CREATE TABLE customers (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	name TEXT NOT NULL, 
	phone_encrypted BYTEA NOT NULL, 
	phone_hash BYTEA NOT NULL, 
	email_encrypted BYTEA, 
	address_encrypted BYTEA, 
	state_code VARCHAR(2), 
	marketing_consent TEXT DEFAULT 'not_asked' NOT NULL, 
	marketing_consent_at TIMESTAMP WITH TIME ZONE, 
	CONSTRAINT pk_customers PRIMARY KEY (id), 
	CONSTRAINT ck_customers_marketing_consent_enum CHECK (marketing_consent IN ('yes', 'no', 'not_asked')), 
	CONSTRAINT fk_customers_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT uq_customers_phone_hash UNIQUE (phone_hash)
);

CREATE TABLE expense_categories (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	name TEXT NOT NULL, 
	type TEXT NOT NULL, 
	scope TEXT NOT NULL, 
	channel TEXT, 
	cost_kind TEXT NOT NULL, 
	is_marketing BOOLEAN DEFAULT false NOT NULL, 
	active BOOLEAN DEFAULT true NOT NULL, 
	CONSTRAINT pk_expense_categories PRIMARY KEY (id), 
	CONSTRAINT ck_expense_categories_type_enum CHECK (type IN ('expense', 'income')), 
	CONSTRAINT ck_expense_categories_scope_enum CHECK (scope IN ('channel', 'store', 'business')), 
	CONSTRAINT ck_expense_categories_cost_kind_enum CHECK (cost_kind IN ('direct', 'shared')), 
	CONSTRAINT ck_expense_categories_channel_required CHECK (scope <> 'channel' OR channel IS NOT NULL), 
	CONSTRAINT uq_expense_categories_name_type UNIQUE (name, type), 
	CONSTRAINT fk_expense_categories_created_by_users FOREIGN KEY(created_by) REFERENCES users (id)
);

CREATE TABLE idempotency_keys (
	user_id UUID NOT NULL, 
	key TEXT NOT NULL, 
	endpoint TEXT NOT NULL, 
	request_hash VARCHAR(64) NOT NULL, 
	status_code INTEGER, 
	response_body JSONB, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_idempotency_keys PRIMARY KEY (user_id, key), 
	CONSTRAINT fk_idempotency_keys_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE TABLE locations (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	code TEXT NOT NULL, 
	name TEXT NOT NULL, 
	type TEXT NOT NULL, 
	state_code VARCHAR(2) NOT NULL, 
	gstin VARCHAR(15), 
	address TEXT, 
	active BOOLEAN DEFAULT true NOT NULL, 
	CONSTRAINT pk_locations PRIMARY KEY (id), 
	CONSTRAINT ck_locations_type_enum CHECK (type IN ('godown', 'store', 'manufacturer', 'marketplace', 'damaged')), 
	CONSTRAINT ck_locations_store_needs_gstin CHECK (type <> 'store' OR gstin IS NOT NULL), 
	CONSTRAINT fk_locations_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT uq_locations_code UNIQUE (code)
);

CREATE TABLE sessions (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	user_id UUID NOT NULL, 
	token_hash TEXT NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	max_expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	last_used_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	CONSTRAINT pk_sessions PRIMARY KEY (id), 
	CONSTRAINT fk_sessions_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_sessions_user_id_users FOREIGN KEY(user_id) REFERENCES users (id), 
	CONSTRAINT uq_sessions_token_hash UNIQUE (token_hash)
);

CREATE INDEX ix_sessions_user_id ON sessions (user_id);

CREATE TABLE suppliers (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	name TEXT NOT NULL, 
	gstin VARCHAR(15), 
	state_code VARCHAR(2), 
	phone_encrypted BYTEA, 
	active BOOLEAN DEFAULT true NOT NULL, 
	CONSTRAINT pk_suppliers PRIMARY KEY (id), 
	CONSTRAINT fk_suppliers_created_by_users FOREIGN KEY(created_by) REFERENCES users (id)
);

CREATE TABLE counts (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	location_id UUID NOT NULL, 
	period VARCHAR(7) NOT NULL, 
	status TEXT DEFAULT 'open' NOT NULL, 
	opened_by UUID, 
	submitted_by UUID, 
	submitted_at TIMESTAMP WITH TIME ZONE, 
	CONSTRAINT pk_counts PRIMARY KEY (id), 
	CONSTRAINT ck_counts_status_enum CHECK (status IN ('open', 'submitted')), 
	CONSTRAINT uq_counts_location_period UNIQUE (location_id, period), 
	CONSTRAINT fk_counts_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_counts_location_id_locations FOREIGN KEY(location_id) REFERENCES locations (id), 
	CONSTRAINT fk_counts_opened_by_users FOREIGN KEY(opened_by) REFERENCES users (id), 
	CONSTRAINT fk_counts_submitted_by_users FOREIGN KEY(submitted_by) REFERENCES users (id)
);

CREATE TABLE expenses (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	category_id UUID NOT NULL, 
	expense_date DATE NOT NULL, 
	amount_paise BIGINT NOT NULL, 
	gst_paise BIGINT DEFAULT 0 NOT NULL, 
	total_paise BIGINT NOT NULL, 
	scope TEXT NOT NULL, 
	channel TEXT, 
	location_id UUID, 
	shared_rule_code TEXT, 
	vendor_name TEXT, 
	bill_attachment_id UUID, 
	notes TEXT, 
	idempotency_key TEXT, 
	CONSTRAINT pk_expenses PRIMARY KEY (id), 
	CONSTRAINT ck_expenses_scope_enum CHECK (scope IN ('channel', 'store', 'business')), 
	CONSTRAINT fk_expenses_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_expenses_category_id_expense_categories FOREIGN KEY(category_id) REFERENCES expense_categories (id), 
	CONSTRAINT fk_expenses_location_id_locations FOREIGN KEY(location_id) REFERENCES locations (id), 
	CONSTRAINT fk_expenses_bill_attachment_id_attachments FOREIGN KEY(bill_attachment_id) REFERENCES attachments (id), 
	CONSTRAINT uq_expenses_idempotency_key UNIQUE (idempotency_key)
);

CREATE INDEX ix_expenses_date ON expenses (expense_date);

CREATE TABLE import_jobs (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	type TEXT NOT NULL, 
	status TEXT NOT NULL, 
	file_attachment_id UUID, 
	images_attachment_id UUID, 
	options JSONB DEFAULT '{}'::jsonb NOT NULL, 
	rows_total INTEGER DEFAULT 0 NOT NULL, 
	rows_ok INTEGER DEFAULT 0 NOT NULL, 
	rows_failed INTEGER DEFAULT 0 NOT NULL, 
	rows_skipped INTEGER DEFAULT 0 NOT NULL, 
	error_report JSONB DEFAULT '[]'::jsonb NOT NULL, 
	result JSONB DEFAULT '{}'::jsonb NOT NULL, 
	CONSTRAINT pk_import_jobs PRIMARY KEY (id), 
	CONSTRAINT ck_import_jobs_type_enum CHECK (type IN ('shopify_products')), 
	CONSTRAINT ck_import_jobs_status_enum CHECK (status IN ('dry_run', 'running', 'completed', 'failed')), 
	CONSTRAINT fk_import_jobs_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_import_jobs_file_attachment_id_attachments FOREIGN KEY(file_attachment_id) REFERENCES attachments (id), 
	CONSTRAINT fk_import_jobs_images_attachment_id_attachments FOREIGN KEY(images_attachment_id) REFERENCES attachments (id)
);

CREATE TABLE invoices (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	invoice_number TEXT, 
	financial_year VARCHAR(7) NOT NULL, 
	invoice_date DATE NOT NULL, 
	location_id UUID NOT NULL, 
	customer_id UUID, 
	channel TEXT NOT NULL, 
	channel_order_ref TEXT, 
	place_of_supply_state VARCHAR(2) NOT NULL, 
	coupon_code TEXT, 
	payment_type TEXT NOT NULL, 
	payment_status TEXT NOT NULL, 
	payment_received_at TIMESTAMP WITH TIME ZONE, 
	subtotal_paise BIGINT NOT NULL, 
	discount_paise BIGINT NOT NULL, 
	taxable_paise BIGINT NOT NULL, 
	cgst_paise BIGINT NOT NULL, 
	sgst_paise BIGINT NOT NULL, 
	igst_paise BIGINT NOT NULL, 
	total_paise BIGINT NOT NULL, 
	status TEXT DEFAULT 'issued' NOT NULL, 
	cancel_reason TEXT, 
	cancelled_at TIMESTAMP WITH TIME ZONE, 
	idempotency_key TEXT, 
	dispatched_at TIMESTAMP WITH TIME ZONE, 
	CONSTRAINT pk_invoices PRIMARY KEY (id), 
	CONSTRAINT ck_invoices_channel_enum CHECK (channel IN ('store', 'shopify', 'meesho', 'amazon', 'myntra', 'online_other')), 
	CONSTRAINT ck_invoices_payment_type_enum CHECK (payment_type IN ('cash', 'upi', 'card', 'cod', 'marketplace')), 
	CONSTRAINT ck_invoices_payment_status_enum CHECK (payment_status IN ('paid', 'cod_pending', 'cod_remitted', 'marketplace_settled')), 
	CONSTRAINT ck_invoices_status_enum CHECK (status IN ('issued', 'cancelled')), 
	CONSTRAINT ck_invoices_cancel_reason_required CHECK (status <> 'cancelled' OR cancel_reason IS NOT NULL), 
	CONSTRAINT fk_invoices_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT uq_invoices_invoice_number UNIQUE (invoice_number), 
	CONSTRAINT fk_invoices_location_id_locations FOREIGN KEY(location_id) REFERENCES locations (id), 
	CONSTRAINT fk_invoices_customer_id_customers FOREIGN KEY(customer_id) REFERENCES customers (id), 
	CONSTRAINT uq_invoices_idempotency_key UNIQUE (idempotency_key)
);

CREATE INDEX ix_invoices_created_by ON invoices (created_by, invoice_date);

CREATE INDEX ix_invoices_date ON invoices (invoice_date);

CREATE TABLE products (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	category_id UUID NOT NULL, 
	name TEXT NOT NULL, 
	description TEXT, 
	hsn_code VARCHAR(8), 
	gst_rate NUMERIC(5, 2), 
	attributes JSONB DEFAULT '{}'::jsonb NOT NULL, 
	images JSONB DEFAULT '[]'::jsonb NOT NULL, 
	shopify_product_id TEXT, 
	status TEXT DEFAULT 'active' NOT NULL, 
	CONSTRAINT pk_products PRIMARY KEY (id), 
	CONSTRAINT ck_products_status_enum CHECK (status IN ('active', 'archived')), 
	CONSTRAINT fk_products_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_products_category_id_categories FOREIGN KEY(category_id) REFERENCES categories (id), 
	CONSTRAINT uq_products_shopify_product_id UNIQUE (shopify_product_id)
);

CREATE INDEX ix_products_category_id ON products (category_id);

CREATE TABLE purchases (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	supplier_id UUID NOT NULL, 
	location_id UUID NOT NULL, 
	bill_number TEXT NOT NULL, 
	bill_date DATE NOT NULL, 
	transport_paise BIGINT DEFAULT 0 NOT NULL, 
	other_charges_paise BIGINT DEFAULT 0 NOT NULL, 
	gst_paise BIGINT DEFAULT 0 NOT NULL, 
	total_paise BIGINT NOT NULL, 
	notes TEXT, 
	idempotency_key TEXT, 
	status TEXT DEFAULT 'active' NOT NULL, 
	reversed_at TIMESTAMP WITH TIME ZONE, 
	reverse_reason TEXT, 
	CONSTRAINT pk_purchases PRIMARY KEY (id), 
	CONSTRAINT ck_purchases_status_enum CHECK (status IN ('active', 'reversed')), 
	CONSTRAINT uq_purchases_supplier_bill UNIQUE (supplier_id, bill_number), 
	CONSTRAINT fk_purchases_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_purchases_supplier_id_suppliers FOREIGN KEY(supplier_id) REFERENCES suppliers (id), 
	CONSTRAINT fk_purchases_location_id_locations FOREIGN KEY(location_id) REFERENCES locations (id), 
	CONSTRAINT uq_purchases_idempotency_key UNIQUE (idempotency_key)
);

CREATE TABLE credit_notes (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	credit_note_number TEXT NOT NULL, 
	financial_year VARCHAR(7) NOT NULL, 
	credit_note_date DATE NOT NULL, 
	invoice_id UUID NOT NULL, 
	reason_code TEXT NOT NULL, 
	reason_text TEXT, 
	subtotal_paise BIGINT NOT NULL, 
	taxable_paise BIGINT NOT NULL, 
	cgst_paise BIGINT NOT NULL, 
	sgst_paise BIGINT NOT NULL, 
	igst_paise BIGINT NOT NULL, 
	total_paise BIGINT NOT NULL, 
	idempotency_key TEXT, 
	CONSTRAINT pk_credit_notes PRIMARY KEY (id), 
	CONSTRAINT ck_credit_notes_reason_code_enum CHECK (reason_code IN ('size_issue', 'damaged_in_transit', 'defective', 'colour_mismatch', 'not_as_described', 'customer_changed_mind', 'delivery_failed', 'other')), 
	CONSTRAINT fk_credit_notes_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT uq_credit_notes_credit_note_number UNIQUE (credit_note_number), 
	CONSTRAINT fk_credit_notes_invoice_id_invoices FOREIGN KEY(invoice_id) REFERENCES invoices (id), 
	CONSTRAINT uq_credit_notes_idempotency_key UNIQUE (idempotency_key)
);

CREATE INDEX ix_credit_notes_invoice_id ON credit_notes (invoice_id);

CREATE TABLE variants (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	product_id UUID NOT NULL, 
	sku TEXT NOT NULL, 
	attributes JSONB DEFAULT '{}'::jsonb NOT NULL, 
	selling_price_paise BIGINT NOT NULL, 
	minimum_level NUMERIC(14, 3), 
	shopify_variant_id TEXT, 
	status TEXT DEFAULT 'active' NOT NULL, 
	CONSTRAINT pk_variants PRIMARY KEY (id), 
	CONSTRAINT ck_variants_status_enum CHECK (status IN ('active', 'archived')), 
	CONSTRAINT ck_variants_price_nonneg CHECK (selling_price_paise >= 0), 
	CONSTRAINT fk_variants_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_variants_product_id_products FOREIGN KEY(product_id) REFERENCES products (id), 
	CONSTRAINT uq_variants_sku UNIQUE (sku)
);

CREATE INDEX ix_variants_product_id ON variants (product_id);

CREATE TABLE alerts (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	alert_type TEXT NOT NULL, 
	alert_key TEXT NOT NULL, 
	variant_id UUID, 
	location_id UUID, 
	message TEXT NOT NULL, 
	payload JSONB DEFAULT '{}'::jsonb NOT NULL, 
	status TEXT DEFAULT 'open' NOT NULL, 
	seen_by UUID, 
	seen_at TIMESTAMP WITH TIME ZONE, 
	cleared_at TIMESTAMP WITH TIME ZONE, 
	CONSTRAINT pk_alerts PRIMARY KEY (id), 
	CONSTRAINT ck_alerts_alert_type_enum CHECK (alert_type IN ('new_order', 'low_stock', 'out_of_stock', 'system_check')), 
	CONSTRAINT ck_alerts_status_enum CHECK (status IN ('open', 'seen', 'cleared')), 
	CONSTRAINT fk_alerts_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_alerts_variant_id_variants FOREIGN KEY(variant_id) REFERENCES variants (id), 
	CONSTRAINT fk_alerts_location_id_locations FOREIGN KEY(location_id) REFERENCES locations (id), 
	CONSTRAINT fk_alerts_seen_by_users FOREIGN KEY(seen_by) REFERENCES users (id)
);

CREATE UNIQUE INDEX uq_alerts_live ON alerts (alert_type, alert_key) WHERE status IN ('open','seen');

CREATE TABLE price_history (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	variant_id UUID NOT NULL, 
	price_paise BIGINT NOT NULL, 
	effective_from TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	changed_by UUID, 
	CONSTRAINT pk_price_history PRIMARY KEY (id), 
	CONSTRAINT fk_price_history_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_price_history_variant_id_variants FOREIGN KEY(variant_id) REFERENCES variants (id), 
	CONSTRAINT fk_price_history_changed_by_users FOREIGN KEY(changed_by) REFERENCES users (id)
);

CREATE INDEX ix_price_history_variant_id ON price_history (variant_id);

CREATE TABLE purchase_lines (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	purchase_id UUID NOT NULL, 
	variant_id UUID NOT NULL, 
	qty NUMERIC(14, 3) NOT NULL, 
	unit_price_paise BIGINT NOT NULL, 
	gst_rate NUMERIC(5, 2) NOT NULL, 
	line_total_paise BIGINT NOT NULL, 
	landed_unit_cost_paise BIGINT NOT NULL, 
	CONSTRAINT pk_purchase_lines PRIMARY KEY (id), 
	CONSTRAINT ck_purchase_lines_qty_pos CHECK (qty > 0), 
	CONSTRAINT fk_purchase_lines_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_purchase_lines_purchase_id_purchases FOREIGN KEY(purchase_id) REFERENCES purchases (id), 
	CONSTRAINT fk_purchase_lines_variant_id_variants FOREIGN KEY(variant_id) REFERENCES variants (id)
);

CREATE INDEX ix_purchase_lines_purchase_id ON purchase_lines (purchase_id);

CREATE TABLE stock_balances (
	variant_id UUID NOT NULL, 
	location_id UUID NOT NULL, 
	qty_on_hand NUMERIC(14, 3) DEFAULT 0 NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_stock_balances PRIMARY KEY (variant_id, location_id), 
	CONSTRAINT ck_stock_balances_nonneg CHECK (qty_on_hand >= 0), 
	CONSTRAINT fk_stock_balances_variant_id_variants FOREIGN KEY(variant_id) REFERENCES variants (id), 
	CONSTRAINT fk_stock_balances_location_id_locations FOREIGN KEY(location_id) REFERENCES locations (id)
);

CREATE TABLE batches (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	variant_id UUID NOT NULL, 
	location_id UUID NOT NULL, 
	purchase_line_id UUID, 
	source_batch_id UUID, 
	origin TEXT NOT NULL, 
	qty_received NUMERIC(14, 3) NOT NULL, 
	qty_remaining NUMERIC(14, 3) NOT NULL, 
	unit_cost_paise BIGINT NOT NULL, 
	received_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	CONSTRAINT pk_batches PRIMARY KEY (id), 
	CONSTRAINT ck_batches_remaining_nonneg CHECK (qty_remaining >= 0), 
	CONSTRAINT ck_batches_cost_nonneg CHECK (unit_cost_paise >= 0), 
	CONSTRAINT ck_batches_origin_enum CHECK (origin IN ('purchase', 'opening', 'damaged_move', 'return_damaged', 'adjustment')), 
	CONSTRAINT fk_batches_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_batches_variant_id_variants FOREIGN KEY(variant_id) REFERENCES variants (id), 
	CONSTRAINT fk_batches_location_id_locations FOREIGN KEY(location_id) REFERENCES locations (id), 
	CONSTRAINT fk_batches_purchase_line_id_purchase_lines FOREIGN KEY(purchase_line_id) REFERENCES purchase_lines (id), 
	CONSTRAINT fk_batches_source_batch_id_batches FOREIGN KEY(source_batch_id) REFERENCES batches (id)
);

CREATE INDEX ix_batches_fifo ON batches (variant_id, location_id, received_at);

CREATE TABLE invoice_lines (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	invoice_id UUID NOT NULL, 
	line_no INTEGER NOT NULL, 
	variant_id UUID NOT NULL, 
	product_name_snapshot TEXT NOT NULL, 
	sku_snapshot TEXT NOT NULL, 
	hsn_code VARCHAR(8) NOT NULL, 
	gst_rate NUMERIC(5, 2) NOT NULL, 
	qty NUMERIC(14, 3) NOT NULL, 
	unit_price_paise BIGINT NOT NULL, 
	line_discount_paise BIGINT DEFAULT 0 NOT NULL, 
	invoice_discount_share_paise BIGINT DEFAULT 0 NOT NULL, 
	gift_reason TEXT, 
	taxable_paise BIGINT NOT NULL, 
	cgst_paise BIGINT NOT NULL, 
	sgst_paise BIGINT NOT NULL, 
	igst_paise BIGINT NOT NULL, 
	line_total_paise BIGINT NOT NULL, 
	cost_paise BIGINT NOT NULL, 
	batch_id UUID, 
	CONSTRAINT pk_invoice_lines PRIMARY KEY (id), 
	CONSTRAINT fk_invoice_lines_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_invoice_lines_invoice_id_invoices FOREIGN KEY(invoice_id) REFERENCES invoices (id), 
	CONSTRAINT fk_invoice_lines_variant_id_variants FOREIGN KEY(variant_id) REFERENCES variants (id), 
	CONSTRAINT fk_invoice_lines_batch_id_batches FOREIGN KEY(batch_id) REFERENCES batches (id)
);

CREATE INDEX ix_invoice_lines_invoice_id ON invoice_lines (invoice_id);

CREATE TABLE stock_movements (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	variant_id UUID NOT NULL, 
	location_id UUID NOT NULL, 
	qty_delta NUMERIC(14, 3) NOT NULL, 
	movement_type TEXT NOT NULL, 
	batch_id UUID, 
	unit_cost_paise BIGINT, 
	ref_type TEXT, 
	ref_id UUID, 
	reason TEXT, 
	CONSTRAINT pk_stock_movements PRIMARY KEY (id), 
	CONSTRAINT ck_stock_movements_movement_type_enum CHECK (movement_type IN ('opening', 'purchase_in', 'sale_out', 'return_in', 'return_damaged', 'adjustment', 'write_off', 'damaged_mark', 'cancel_reversal')), 
	CONSTRAINT ck_stock_movements_delta_nonzero CHECK (qty_delta <> 0), 
	CONSTRAINT ck_stock_movements_reason_required CHECK (movement_type NOT IN ('adjustment','write_off','damaged_mark') OR reason IS NOT NULL), 
	CONSTRAINT fk_stock_movements_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_stock_movements_variant_id_variants FOREIGN KEY(variant_id) REFERENCES variants (id), 
	CONSTRAINT fk_stock_movements_location_id_locations FOREIGN KEY(location_id) REFERENCES locations (id), 
	CONSTRAINT fk_stock_movements_batch_id_batches FOREIGN KEY(batch_id) REFERENCES batches (id)
);

CREATE INDEX ix_stock_movements_ref ON stock_movements (ref_type, ref_id);

CREATE INDEX ix_stock_movements_variant_location ON stock_movements (variant_id, location_id, created_at);

CREATE TABLE count_lines (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	count_id UUID NOT NULL, 
	variant_id UUID NOT NULL, 
	system_qty_at_submit NUMERIC(14, 3), 
	counted_qty NUMERIC(14, 3) NOT NULL, 
	gap_qty NUMERIC(14, 3), 
	reason TEXT, 
	adjustment_movement_id UUID, 
	CONSTRAINT pk_count_lines PRIMARY KEY (id), 
	CONSTRAINT uq_count_lines_count_variant UNIQUE (count_id, variant_id), 
	CONSTRAINT ck_count_lines_counted_nonneg CHECK (counted_qty >= 0), 
	CONSTRAINT fk_count_lines_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_count_lines_count_id_counts FOREIGN KEY(count_id) REFERENCES counts (id), 
	CONSTRAINT fk_count_lines_variant_id_variants FOREIGN KEY(variant_id) REFERENCES variants (id), 
	CONSTRAINT fk_count_lines_adjustment_movement_id_stock_movements FOREIGN KEY(adjustment_movement_id) REFERENCES stock_movements (id)
);

CREATE INDEX ix_count_lines_count_id ON count_lines (count_id);

CREATE TABLE credit_note_lines (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	credit_note_id UUID NOT NULL, 
	invoice_line_id UUID NOT NULL, 
	variant_id UUID NOT NULL, 
	kind TEXT DEFAULT 'return' NOT NULL, 
	qty NUMERIC(14, 3) NOT NULL, 
	resellable BOOLEAN, 
	reason_code TEXT NOT NULL, 
	reason_text TEXT, 
	taxable_paise BIGINT NOT NULL, 
	cgst_paise BIGINT NOT NULL, 
	sgst_paise BIGINT NOT NULL, 
	igst_paise BIGINT NOT NULL, 
	total_paise BIGINT NOT NULL, 
	cost_paise BIGINT DEFAULT 0 NOT NULL, 
	CONSTRAINT pk_credit_note_lines PRIMARY KEY (id), 
	CONSTRAINT ck_credit_note_lines_kind_enum CHECK (kind IN ('return', 'discount')), 
	CONSTRAINT ck_credit_note_lines_reason_code_enum CHECK (reason_code IN ('size_issue', 'damaged_in_transit', 'defective', 'colour_mismatch', 'not_as_described', 'customer_changed_mind', 'delivery_failed', 'other')), 
	CONSTRAINT fk_credit_note_lines_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_credit_note_lines_credit_note_id_credit_notes FOREIGN KEY(credit_note_id) REFERENCES credit_notes (id), 
	CONSTRAINT fk_credit_note_lines_invoice_line_id_invoice_lines FOREIGN KEY(invoice_line_id) REFERENCES invoice_lines (id), 
	CONSTRAINT fk_credit_note_lines_variant_id_variants FOREIGN KEY(variant_id) REFERENCES variants (id)
);

CREATE INDEX ix_credit_note_lines_credit_note_id ON credit_note_lines (credit_note_id);

CREATE INDEX ix_credit_note_lines_invoice_line_id ON credit_note_lines (invoice_line_id);

CREATE TABLE invoice_line_batches (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	invoice_line_id UUID NOT NULL, 
	batch_id UUID NOT NULL, 
	qty NUMERIC(14, 3) NOT NULL, 
	qty_returned NUMERIC(14, 3) DEFAULT 0 NOT NULL, 
	unit_cost_paise BIGINT NOT NULL, 
	CONSTRAINT pk_invoice_line_batches PRIMARY KEY (id), 
	CONSTRAINT ck_invoice_line_batches_returned_le_qty CHECK (qty_returned >= 0 AND qty_returned <= qty), 
	CONSTRAINT fk_invoice_line_batches_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_invoice_line_batches_invoice_line_id_invoice_lines FOREIGN KEY(invoice_line_id) REFERENCES invoice_lines (id), 
	CONSTRAINT fk_invoice_line_batches_batch_id_batches FOREIGN KEY(batch_id) REFERENCES batches (id)
);

CREATE INDEX ix_invoice_line_batches_invoice_line_id ON invoice_line_batches (invoice_line_id);

CREATE TABLE write_offs (
	id UUID DEFAULT gen_random_uuid() NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	created_by UUID, 
	variant_id UUID NOT NULL, 
	location_id UUID NOT NULL, 
	qty NUMERIC(14, 3) NOT NULL, 
	reason TEXT NOT NULL, 
	reason_text TEXT, 
	cost_paise BIGINT, 
	status TEXT DEFAULT 'pending' NOT NULL, 
	requested_by UUID NOT NULL, 
	decided_by UUID, 
	decided_at TIMESTAMP WITH TIME ZONE, 
	decision_note TEXT, 
	movement_id UUID, 
	CONSTRAINT pk_write_offs PRIMARY KEY (id), 
	CONSTRAINT ck_write_offs_reason_enum CHECK (reason IN ('damaged', 'lost', 'expired', 'other')), 
	CONSTRAINT ck_write_offs_status_enum CHECK (status IN ('pending', 'approved', 'rejected')), 
	CONSTRAINT fk_write_offs_created_by_users FOREIGN KEY(created_by) REFERENCES users (id), 
	CONSTRAINT fk_write_offs_variant_id_variants FOREIGN KEY(variant_id) REFERENCES variants (id), 
	CONSTRAINT fk_write_offs_location_id_locations FOREIGN KEY(location_id) REFERENCES locations (id), 
	CONSTRAINT fk_write_offs_requested_by_users FOREIGN KEY(requested_by) REFERENCES users (id), 
	CONSTRAINT fk_write_offs_decided_by_users FOREIGN KEY(decided_by) REFERENCES users (id), 
	CONSTRAINT fk_write_offs_movement_id_stock_movements FOREIGN KEY(movement_id) REFERENCES stock_movements (id)
);

CREATE OR REPLACE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'restrict_violation';
    END $$;

CREATE TRIGGER stock_movements_append_only BEFORE UPDATE OR DELETE ON stock_movements
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

CREATE TRIGGER credit_notes_append_only BEFORE UPDATE OR DELETE ON credit_notes
    FOR EACH ROW EXECUTE FUNCTION forbid_change();

CREATE TRIGGER credit_note_lines_append_only BEFORE UPDATE OR DELETE ON credit_note_lines
    FOR EACH ROW EXECUTE FUNCTION forbid_change();
