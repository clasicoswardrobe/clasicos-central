import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api } from "../../api/client";
import type { Page as P, StockRow, Variant } from "../../api/types";
import { useAuth } from "../../app/auth";
import { PageSkeleton } from "../../app/Layout";
import { Page } from "../../app/Page";
import { invalidate, STALE, useItem } from "../../app/query";
import { ErrorPanel, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, Card, CardList, CardListItem, DefinitionList, MoneyField, NumberField, StatusChip, useToast } from "../../design/components";
import { t } from "../../i18n";
import { formatDateTime } from "../../lib/dates";
import { formatPaise } from "../../lib/money";
import { formatQty } from "../../lib/qty";
import { MarkDamagedButton } from "../stock/MarkDamaged";
import { formatOptions } from "../../lib/options";
import s from "../screens.module.css";

export default function VariantDetailScreen() {
  const { id = "" } = useParams();
  const { isOwner } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const v = useItem<Variant>(`/variants/${id}`);
  const stock = useItem<P<StockRow>>("/stock", { variant_id: id, limit: 50 }, { staleTime: STALE.stock });
  const [price, setPrice] = useState<number | null>(null);
  const [min, setMin] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (v.isPending) return <PageSkeleton />;
  if (v.isError) return <ErrorPanel error={v.error} retry={() => void v.refetch()} />;
  const va = v.data;
  const dirty = (price !== null && price !== va.selling_price_paise) || (min !== null && min !== formatQty(va.minimum_level ?? ""));
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const body: Record<string, unknown> = {};
      if (price !== null && price !== va.selling_price_paise) body.selling_price_paise = price;
      if (min !== null) body.minimum_level = min === "" ? null : min;
      await api.patch(`/variants/${va.id}`, body);
      invalidate(qc, "/variants", "/products", "/stock");
      setPrice(null);
      setMin(null);
      toast({ message: t("variant.saved_toast", { sku: va.sku }) });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Page title={va.sku} back={`/catalogue/products/${va.product_id}`} meta={va.status === "archived" && <StatusChip>{t("enums.status.archived")}</StatusChip>}>
      <p className={s.muted}>{va.product_name} · {formatOptions(va.attributes)}</p>
      <div className={s.split}>
        <div className={s.stack}>
          <Card title={t("variant.stock_by_location")} action={<Link to={`/stock/movements?variant_id=${va.id}`}>{t("stock.movements")}</Link>}>
            <CardList>
              {(stock.data?.items ?? []).map((r) => (
                <CardListItem key={r.location_id} title={r.location_code} meta={isOwner && r.stock_value_paise !== undefined ? t("stock.value_of", { value: formatPaise(r.stock_value_paise) }) : undefined}
                  side={<span className={s.big}>{formatQty(r.qty_on_hand)}</span>} />
              ))}
              {stock.data?.items.length === 0 && <CardListItem title={t("stock.none_anywhere")} />}
            </CardList>
            <MarkDamagedButton variantId={va.id} sku={va.sku} />
          </Card>
        </div>
        <Card title={t("variant.price_and_level")}>
          {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
          {isOwner ? (
            <>
              <MoneyField label={t("variant.price")} value={price ?? va.selling_price_paise} onChange={setPrice} hint={t("variant.price_change_hint")} />
              <NumberField label={t("variant.minimum")} decimals={va.qty_unit === "metre" ? 3 : 0} value={min ?? formatQty(va.minimum_level ?? "").replace("—", "")} onChange={setMin} hint={t("variant.minimum_hint")} />
              <div><Button onClick={() => void save()} loading={busy} disabled={!dirty}>{t("common.save")}</Button></div>
            </>
          ) : (
            <DefinitionList items={[[t("variant.price"), formatPaise(va.selling_price_paise)], [t("variant.minimum"), formatQty(va.minimum_level)]]} />
          )}
          {(va.price_history?.length ?? 0) > 0 && (
            <>
              <h3>{t("variant.price_history")}</h3>
              <CardList>
                {va.price_history!.map((h, i) => (
                  <CardListItem key={i} title={formatPaise(h.price_paise)} meta={t("variant.from", { when: formatDateTime(h.effective_from) })} />
                ))}
              </CardList>
            </>
          )}
        </Card>
      </div>
    </Page>
  );
}
