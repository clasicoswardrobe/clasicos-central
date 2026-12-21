import { useQueryClient } from "@tanstack/react-query";
import { Archive, Plus } from "lucide-react";
import { useState } from "react";
import { useParams, useSearchParams } from "react-router";
import { api } from "../../api/client";
import type { Category, Page as P, Product, Variant } from "../../api/types";
import { useAuth } from "../../app/auth";
import { PageSkeleton } from "../../app/Layout";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, fieldErrors, saveErrorMessage } from "../../app/states";
import {
  AlertCard,
  Button,
  Card,
  ConfirmDialog,
  DataView,
  DefinitionList,
  Dialog,
  MoneyField,
  NumberField,
  StatusChip,
  TextField,
  useToast,
  type Column,
} from "../../design/components";
import { t } from "../../i18n";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import { ProductForm } from "./ProductForm";
import { suggestSku } from "./AttributeFields";
import { formatOptions } from "../../lib/options";
import s from "../screens.module.css";

/** Product with its variants; list and detail side by side on desktop (Phase 2, 5.6). */
export default function ProductDetailScreen() {
  const { id = "" } = useParams();
  const { isOwner } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const prod = useItem<Product>(`/products/${id}`);
  const cats = useItem<P<Category>>("/categories");
  const [params] = useSearchParams();
  // "Edit" on the products list opens the details form straight away
  const [editing, setEditing] = useState(() => isOwner && params.get("edit") === "1");
  const [adding, setAdding] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [busy, setBusy] = useState(false);
  if (prod.isPending) return <PageSkeleton />;
  if (prod.isError) return <ErrorPanel error={prod.error} retry={() => void prod.refetch()} />;
  const p = prod.data;
  const cat = cats.data?.items.find((c) => c.id === p.category_id);
  const variants = p.variants ?? [];
  const columns: Column<Variant>[] = [
    { key: "sku", header: t("variant.sku"), cell: (v) => <span className={s.mono}>{v.sku}</span> },
    { key: "attrs", header: t("variant.options"), cell: (v) => formatOptions(v.attributes) },
    { key: "price", header: t("variant.price"), align: "right", cell: (v) => formatPaise(v.selling_price_paise) },
    { key: "stock", header: t("variant.stock"), align: "right", cell: (v) => formatQty(v.qty_on_hand) },
    ...(isOwner ? ([{ key: "value", header: t("stock.value"), align: "right", cell: (v: Variant) => formatPaise(v.stock_value_paise), from: "lg" }] as Column<Variant>[]) : []),
    { key: "status", header: t("product.status"), cell: (v) => <StatusChip tone={v.status === "active" ? "success" : "neutral"}>{t(`enums.status.${v.status}`)}</StatusChip>, from: "lg" },
  ];
  return (
    <Page title={p.name} back="/catalogue" meta={p.status === "archived" && <StatusChip>{t("enums.status.archived")}</StatusChip>}
      actions={isOwner && !editing && (
        <>
          <Button variant="secondary" onClick={() => setEditing(true)}>{t("common.edit")}</Button>
          {p.status === "active" && <Button variant="secondary" icon={<Archive size={18} aria-hidden="true" />} onClick={() => setArchiving(true)}>{t("product.archive")}</Button>}
        </>
      )}>
      {!p.hsn_code && (
        <AlertCard tone="warning" title={t("product.no_hsn_title")}><p>{t("product.no_hsn_body")}</p></AlertCard>
      )}
      <div className={s.split}>
        <Card title={t("product.variants")} action={isOwner && p.status === "active" && <Button variant="secondary" size="sm" icon={<Plus size={16} aria-hidden="true" />} onClick={() => setAdding(true)}>{t("variant.new")}</Button>}>
          <DataView label={t("product.variants")} rows={variants} rowKey={(v) => v.id} columns={columns} href={(v) => `/catalogue/variants/${v.id}`}
            card={(v) => ({ title: v.sku, meta: `${formatOptions(v.attributes)} · ${formatPaise(v.selling_price_paise)}`, side: <span className="num">{t("variant.in_stock", { qty: formatQty(v.qty_on_hand) })}</span> })} />
        </Card>
        <Card title={t("product.details")}>
          {editing && cats.data ? (
            <ProductForm categories={cats.data.items} existing={p} onSaved={() => {
              setEditing(false);
              invalidate(qc, "/products");
              toast({ message: t("product.saved_toast", { name: p.name }) });
            }} />
          ) : (
            <DefinitionList items={[
              [t("product.category"), cat?.name ?? "—"],
              [t("product.hsn"), p.hsn_code ?? t("product.no_hsn")],
              [t("product.gst_rate"), p.gst_rate ? `${Number(p.gst_rate)}%` : t("product.gst_from_rules")],
              ...(cat?.field_definitions ?? []).map((d) => [d.label, String(p.attributes[d.key] ?? "—")] as [string, string]),
              ...(p.description ? ([[t("product.description"), p.description]] as [string, string][]) : []),
            ]} />
          )}
        </Card>
      </div>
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
    </Page>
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
