import { useQueryClient } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router";
import type { Category, Page as P, Product } from "../../api/types";
import { PageSkeleton } from "../../app/Layout";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel } from "../../app/states";
import { AlertCard, Card, useToast } from "../../design/components";
import { t } from "../../i18n";
import { ProductForm } from "./ProductForm";

export default function ProductFormScreen() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const [params] = useSearchParams();
  const copyId = params.get("copy");
  const cats = useItem<P<Category>>("/categories");
  // "Duplicate" on the products list: the product's details, not its variants (each needs its own SKU)
  const source = useItem<Product>(`/products/${copyId ?? ""}`, undefined, { enabled: !!copyId });
  if (cats.isPending || (copyId && source.isPending)) return <PageSkeleton />;
  if (cats.isError) return <ErrorPanel error={cats.error} retry={() => void cats.refetch()} />;
  const from = copyId ? source.data : undefined;
  return (
    <Page title={t("product.new")} back="/catalogue">
      {from && <AlertCard tone="info"><p>{t("product.copy_note", { name: from.name })}</p></AlertCard>}
      <Card>
        <ProductForm categories={cats.data.items}
          initial={from && { ...from, name: t("product.copy_name", { name: from.name }) }} onSaved={(p) => {
          invalidate(qc, "/products");
          toast({ message: t("product.saved_toast", { name: p.name }) });
          nav(`/catalogue/products/${p.id}`, { replace: true });
        }} />
      </Card>
    </Page>
  );
}
