import { useQueryClient } from "@tanstack/react-query";
import {
  Archive, BadgeCheck, Box, Copy, ExternalLink, Eye, HandHeart, LayoutGrid, Layers, Pencil, Percent, Plus, Ruler, Scissors,
  Shapes, ShieldCheck, Shirt, Tag,
} from "lucide-react";
import { useState, useSyncExternalStore } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { api } from "../../api/client";
import type { Category, Page as P, Product, ProductCosts, ShopTexts, Variant } from "../../api/types";
import { useAuth } from "../../app/auth";
import { PageSkeleton } from "../../app/Layout";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, fieldErrors, saveErrorMessage } from "../../app/states";
import { RichTextView } from "../../design/rich/RichTextView";
import {
  AlertCard,
  Button,
  Card,
  ConfirmDialog,
  DataView,
  Dialog,
  MenuButton,
  MoneyField,
  NumberField,
  StatusChip,
  TextField,
  useToast,
  type Column,
  type MenuItem,
} from "../../design/components";
import { t } from "../../i18n";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import { methodFromText, productChoice } from "../costs/labels";
import { ProductForm } from "./ProductForm";
import { suggestSku } from "./AttributeFields";
import { formatOptions, formatOptionValue } from "../../lib/options";
import { copyText } from "../../lib/copy";
import s from "../screens.module.css";
import ls from "../common/list.module.css";
import cs from "./catalogue.module.css";

const ROOMY = "(min-width: 1500px)";
const subscribeRoomy = (cb: () => void) => {
  const m = window.matchMedia?.(ROOMY);
  m?.addEventListener("change", cb);
  return () => m?.removeEventListener("change", cb);
};
/** True on screens wide enough for every variant column beside the side cards. */
function useWideScreen(): boolean {
  return useSyncExternalStore(subscribeRoomy, () => window.matchMedia?.(ROOMY).matches ?? true, () => true);
}

/** Icons for the specifications; a category's own fields fall back to a tag. */
const SPEC_ICONS: Record<string, typeof Tag> = {
  category: Shapes, hsn: Layers, gst: Percent, fabric: Shirt, pattern: LayoutGrid, neck: Scissors, length: Ruler,
  care: HandHeart, brand: BadgeCheck, model: Box, warranty_months: ShieldCheck,
};

/** The product page (docs/product-page-design.md): variants, specifications, description and the shop's texts. */
export default function ProductDetailScreen() {
  const { id = "" } = useParams();
  const { isOwner } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const prod = useItem<Product>(`/products/${id}`);
  const cats = useItem<P<Category>>("/categories");
  const texts = useItem<ShopTexts>("/shop-settings");
  const costs = useItem<ProductCosts>(`/sku-costs/products/${id}`, undefined, { enabled: isOwner, staleTime: 0 });
  const [params] = useSearchParams();
  // "Edit" on the products list opens the details form straight away
  const [editing, setEditing] = useState(() => isOwner && params.get("edit") === "1");
  const [adding, setAdding] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [retiring, setRetiring] = useState<Variant | null>(null);
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const roomy = useWideScreen();
  if (prod.isPending) return <PageSkeleton />;
  if (prod.isError) return <ErrorPanel error={prod.error} retry={() => void prod.refetch()} />;
  const p = prod.data;
  const cat = cats.data?.items.find((c) => c.id === p.category_id);

  // R-6: editing is a full-width view of its own
  if (editing && cats.data) {
    return (
      <Page title={t("product.edit_named", { name: p.name })} back={`/catalogue/products/${p.id}`} onBack={() => setEditing(false)}>
        <Card>
          <ProductForm categories={cats.data.items} existing={p} onCancel={() => setEditing(false)} onSaved={() => {
            setEditing(false);
            invalidate(qc, "/products");
            toast({ message: t("product.saved_toast", { name: p.name }) });
          }} />
        </Card>
      </Page>
    );
  }

  const variants = p.variants ?? [];
  const q = search.trim().toLowerCase();
  const shown = q ? variants.filter((v) => `${v.sku} ${formatOptions(v.attributes)}`.toLowerCase().includes(q)) : variants;
  const outOfStock = (v: Variant) => v.status === "active" && Number(v.qty_on_hand) <= 0;
  const copySku = async (sku: string) => {
    const ok = await copyText(sku);
    toast(ok ? { message: t("product.sku_copied", { sku }) } : { message: t("product.sku_copy_failed"), tone: "danger" });
  };
  const menu = (v: Variant): MenuItem[] => [
    { label: t("product.variant_open"), to: `/catalogue/variants/${v.id}`, icon: <ExternalLink size={16} aria-hidden="true" /> },
    { label: t("product.copy_sku"), onSelect: () => void copySku(v.sku), icon: <Copy size={16} aria-hidden="true" /> },
    ...(isOwner && v.status === "active"
      ? [{ label: t("product.variant_archive"), onSelect: () => setRetiring(v), tone: "danger" as const, icon: <Archive size={16} aria-hidden="true" /> }]
      : []),
  ];
  const columns: Column<Variant>[] = [
    { key: "sku", header: t("variant.sku"), cell: (v) => <span className={s.mono}>{v.sku}</span>, after: (v) => (
      <button type="button" className={`${ls.iconAction} ${cs.copyButton}`} aria-label={t("product.copy_named", { sku: v.sku })} title={t("product.copy_sku")}
        onClick={(e) => { e.stopPropagation(); void copySku(v.sku); }}>
        <Copy size={16} aria-hidden="true" />
      </button>
    ) },
    { key: "attrs", header: t("variant.options"), cell: (v) => <span className={cs.optionTag}>{formatOptions(v.attributes)}</span> },
    { key: "price", header: t("variant.price"), align: "right", cell: (v) => formatPaise(v.selling_price_paise) },
    { key: "stock", header: t("variant.stock"), align: "right", cell: (v) => (
      <span className={cs.stockCell}>
        <span className="num">{formatQty(v.qty_on_hand)}</span>
        {outOfStock(v) && <StatusChip tone="warning">{t("stock.out_of_stock")}</StatusChip>}
      </span>
    ) },
    // Inventory value and status need a wide screen; each variant's own page always shows them
    ...(isOwner && roomy ? ([{ key: "value", header: t("stock.value"), align: "right", cell: (v: Variant) => formatPaise(v.stock_value_paise) }] as Column<Variant>[]) : []),
    ...(roomy ? ([{ key: "status", header: t("product.status"), cell: (v: Variant) => <StatusChip tone={v.status === "active" ? "success" : "neutral"}>{t(`enums.status.${v.status}`)}</StatusChip> }] as Column<Variant>[]) : []),
    { key: "actions", header: <span className="visually-hidden">{t("product.actions")}</span>, cell: (v) => (
      <span onClick={(e) => e.stopPropagation()}><MenuButton label={t("product.variant_more", { sku: v.sku })} items={menu(v)} /></span>
    ) },
  ];

  const specs: { key: string; label: string; value: string }[] = [
    { key: "category", label: t("product.category"), value: cat?.name ?? "—" },
    { key: "hsn", label: t("product.hsn"), value: p.hsn_code ?? t("product.no_hsn") },
    { key: "gst", label: t("product.gst_rate"), value: p.gst_rate ? `${Number(p.gst_rate)}%` : t("product.gst_from_rules") },
    ...(cat?.field_definitions ?? []).filter((d) => d.key !== "care")
      .map((d) => ({ key: d.key, label: d.label, value: String(p.attributes[d.key] ?? "—") })),
  ];
  const care = typeof p.attributes.care === "string" && p.attributes.care.trim() ? p.attributes.care : null;
  const shop = texts.data;
  const costMethod = costs.data && productChoice(costs.data.choices);

  return (
    <Page title={p.name} back="/catalogue" titleInBody
      actions={isOwner && (
        <>
          <Button icon={<Pencil size={18} aria-hidden="true" />} onClick={() => setEditing(true)}>{t("product.edit")}</Button>
          {p.status === "active" && <Button variant="secondary" icon={<Archive size={18} aria-hidden="true" />} onClick={() => setArchiving(true)}>{t("product.archive")}</Button>}
        </>
      )}>
      <div className={cs.heading}>
        <div className={cs.headingText}>
          <nav aria-label={t("product.breadcrumb")} className={cs.crumbs}>
            <Link to="/catalogue">{t("product.list_title")}</Link>
            {cat && <><span aria-hidden="true">/</span><Link to={`/catalogue?category=${cat.id}`}>{cat.name}</Link></>}
          </nav>
          <div className={cs.titleRow}>
            <h1>{p.name}</h1>
            <StatusChip tone={p.status === "active" ? "success" : "neutral"}>{t(`enums.status.${p.status}`)}</StatusChip>
          </div>
          {isOwner && costs.data && (
            <p className={s.muted}><Link to={`/product-costs/${p.id}`}>{costMethod ? t("costs.line", { method: methodFromText(costMethod) }) : t("costs.line_none")}</Link></p>
          )}
        </div>
        <Button variant="secondary" icon={<Eye size={18} aria-hidden="true" />} onClick={() => setPreviewing(true)}>{t("product.preview")}</Button>
      </div>
      {!p.hsn_code && (
        <AlertCard tone="warning" title={t("product.no_hsn_title")}><p>{t("product.no_hsn_body")}</p></AlertCard>
      )}
      <div className={cs.layout}>
        <div className={cs.main}>
          <Card title={t("product.variants_count", { count: variants.length })} action={
            <div className={cs.cardTools}>
              {variants.length > 5 && (
                <TextField label={t("product.search_variants")} hideLabel type="search" placeholder={t("product.search_variants")}
                  value={search} onChange={(e) => setSearch(e.target.value)} />
              )}
              {isOwner && p.status === "active" && <Button size="sm" icon={<Plus size={16} aria-hidden="true" />} onClick={() => setAdding(true)}>{t("variant.new")}</Button>}
            </div>
          }>
            {variants.length === 0 ? <p className={s.muted}>{t("product.no_variants")}</p> : (
              <DataView label={t("product.variants")} rows={shown} rowKey={(v) => v.id} columns={columns} href={(v) => `/catalogue/variants/${v.id}`}
                total={variants.length}
                card={(v) => ({ title: v.sku, meta: `${formatOptions(v.attributes)} · ${formatPaise(v.selling_price_paise)}`,
                  side: outOfStock(v) ? <StatusChip tone="warning">{t("stock.out_of_stock")}</StatusChip> : <span className="num">{t("variant.in_stock", { qty: formatQty(v.qty_on_hand) })}</span> })} />
            )}
          </Card>
          <div className={cs.specsPhone}><Specs specs={specs} /></div>
          {p.description && (
            <Card title={t("product.description_title")}><RichTextView html={p.description} /></Card>
          )}
        </div>
        <aside className={cs.side}>
          <div className={cs.specsWide}><Specs specs={specs} /></div>
          {(care || shop?.disclaimer) && (
            <Card title={t("product.care_title")}>
              {care && <TextBlock title={t("product.care")} text={care} />}
              {shop?.disclaimer && <TextBlock title={t("product.disclaimer")} text={shop.disclaimer} />}
            </Card>
          )}
          {(shop?.shipping || shop?.returns) && (
            <Card title={t("product.policy_title")}>
              {shop.shipping && <TextBlock title={t("product.shipping")} text={shop.shipping} />}
              {shop.returns && <TextBlock title={t("product.returns")} text={shop.returns} />}
            </Card>
          )}
          {isOwner && shop && !shop.shipping && !shop.returns && !shop.disclaimer && (
            <p className={s.muted}><Link to="/settings/product-page">{t("product.texts_hint")}</Link></p>
          )}
        </aside>
      </div>
      {previewing && <PreviewDialog product={p} axes={cat?.variant_axes ?? []} care={care} shop={shop} onClose={() => setPreviewing(false)} />}
      {adding && cat && <VariantDialog product={p} category={cat} onClose={() => setAdding(false)} />}
      <ConfirmDialog open={archiving} onOpenChange={setArchiving} title={t("product.archive_title", { name: p.name })} description={t("product.archive_body")}
        confirmLabel={t("product.archive")} busy={busy}
        onConfirm={async () => {
          setBusy(true);
          try {
            await api.post(`/products/${p.id}/archive`);
            invalidate(qc, "/products", "/variants");
            setArchiving(false);
          } catch (e) {
            toast({ message: saveErrorMessage(e), tone: "danger" });
          } finally {
            setBusy(false);
          }
        }} />
      <ConfirmDialog open={retiring !== null} onOpenChange={(o) => !o && setRetiring(null)}
        title={t("product.variant_archive_title", { sku: retiring?.sku ?? "" })} description={t("product.variant_archive_body")}
        confirmLabel={t("product.variant_archive")} busy={busy}
        onConfirm={async () => {
          if (!retiring) return;
          setBusy(true);
          try {
            await api.patch(`/variants/${retiring.id}`, { status: "archived" });
            invalidate(qc, "/products", "/variants");
            toast({ message: t("product.variant_archived", { sku: retiring.sku }) });
            setRetiring(null);
          } catch (e) {
            toast({ message: saveErrorMessage(e), tone: "danger" });
          } finally {
            setBusy(false);
          }
        }} />
    </Page>
  );
}

function Specs({ specs }: { specs: { key: string; label: string; value: string }[] }) {
  return (
    <Card title={t("product.specs_title")}>
      <dl className={cs.specs}>
        {specs.map((x) => {
          const Icon = SPEC_ICONS[x.key] ?? Tag;
          return (
            <div key={x.key} className={cs.spec}>
              <dt><Icon size={18} aria-hidden="true" className={cs.specIcon} />{x.label}</dt>
              <dd>{x.value}</dd>
            </div>
          );
        })}
      </dl>
    </Card>
  );
}

/** A plain text with its line breaks kept. */
function TextBlock({ title, text }: { title: string; text: string }) {
  return (
    <div className={cs.textBlock}>
      <h3>{title}</h3>
      <p>{text}</p>
    </div>
  );
}

/** R-2: the product as a customer would see it. For checking only; nothing is published. */
function PreviewDialog({ product: p, axes, care, shop, onClose }: {
  product: Product; axes: string[]; care: string | null; shop?: ShopTexts; onClose: () => void;
}) {
  const live = (p.variants ?? []).filter((v) => v.status === "active");
  const prices = live.map((v) => v.selling_price_paise).filter((x): x is number => x != null);
  const low = prices.length ? Math.min(...prices) : null;
  const high = prices.length ? Math.max(...prices) : null;
  const options = axes.map((a) => ({ axis: a, values: [...new Set(live.map((v) => v.attributes[a]).filter((x) => x != null && x !== "").map(formatOptionValue))] }))
    .filter((o) => o.values.length > 1 || (o.values.length === 1 && live.length > 1));
  return (
    <Dialog open wide onOpenChange={(o) => !o && onClose()} title={t("product.preview_title")} description={t("product.preview_body")}
      actions={<Button variant="secondary" onClick={onClose}>{t("common.close")}</Button>}>
      <article className={cs.preview}>
        <h2>{p.name}</h2>
        {low !== null && (
          <p className={cs.previewPrice}>{low === high ? formatPaise(low) : t("product.price_range", { low: formatPaise(low), high: formatPaise(high) })}</p>
        )}
        {options.map((o) => (
          <div key={o.axis} className={cs.previewOption}>
            <span className={s.muted}>{o.axis.replace(/_/g, " ")}</span>
            <div className={cs.chips}>{o.values.map((x) => <span key={x} className={cs.optionTag}>{x}</span>)}</div>
          </div>
        ))}
        {p.description && <RichTextView html={p.description} />}
        {care && <TextBlock title={t("product.care")} text={care} />}
        {shop?.shipping && <TextBlock title={t("product.shipping")} text={shop.shipping} />}
        {shop?.returns && <TextBlock title={t("product.returns")} text={shop.returns} />}
        {shop?.disclaimer && <TextBlock title={t("product.disclaimer")} text={shop.disclaimer} />}
      </article>
    </Dialog>
  );
}

function VariantDialog({ product, category, onClose }: { product: Product; category: Category; onClose: () => void }) {
  const qc = useQueryClient();
  const [attrs, setAttrs] = useState<Record<string, string>>({});
  const [sku, setSku] = useState("");
  const [skuEdited, setSkuEdited] = useState(false);
  const [price, setPrice] = useState<number | null>(null);
  const [min, setMin] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const fe = fieldErrors(error);
  const shownSku = skuEdited ? sku : suggestSku(product.name, attrs, category.variant_axes);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/products/${product.id}/variants`, { sku: shownSku, attributes: attrs, selling_price_paise: price ?? 0, minimum_level: min || null });
      invalidate(qc, "/products", "/variants");
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t("variant.new_for", { name: product.name })}
      actions={<><Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button>
        <Button onClick={() => void save()} loading={busy} disabled={!shownSku || price === null || category.variant_axes.some((a) => !attrs[a]?.trim())}>{t("variant.create")}</Button></>}>
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
      <div className={s.formGrid}>
        {category.variant_axes.map((a) => (
          <TextField key={a} label={a.replace(/_/g, " ")} required value={attrs[a] ?? ""} onChange={(e) => setAttrs({ ...attrs, [a]: e.target.value })} error={fe[`attributes.${a}`]} />
        ))}
        <TextField className={s.full} label={t("variant.sku")} required value={shownSku} onChange={(e) => { setSku(e.target.value.toUpperCase()); setSkuEdited(true); }}
          hint={t("variant.sku_hint")} error={fe.sku} />
        <MoneyField label={t("variant.price")} required value={price} onChange={setPrice} hint={t("variant.price_hint")} error={fe.selling_price_paise} />
        <NumberField label={t("variant.minimum")} decimals={category.qty_unit === "metre" ? 3 : 0} value={min} onChange={setMin} hint={t("variant.minimum_hint")} error={fe.minimum_level} />
      </div>
    </Dialog>
  );
}
