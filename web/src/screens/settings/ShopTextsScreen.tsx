import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { ShopTexts } from "../../api/types";
import { PageSkeleton } from "../../app/Layout";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, fieldErrors, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, Card, TextArea, useToast } from "../../design/components";
import { t } from "../../i18n";
import s from "../screens.module.css";

const KEYS = ["shipping", "returns", "disclaimer"] as const;

/** Settings → Product page texts (docs/product-page-design.md, R-1): written once, shown on every product. */
export default function ShopTextsScreen() {
  const qc = useQueryClient();
  const toast = useToast();
  const got = useItem<ShopTexts>("/shop-settings");
  const [texts, setTexts] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    if (got.data) setTexts(Object.fromEntries(KEYS.map((k) => [k, got.data[k] ?? ""])));
  }, [got.data]);
  if (got.isPending) return <PageSkeleton />;
  if (got.isError) return <ErrorPanel error={got.error} retry={() => void got.refetch()} />;
  const fe = fieldErrors(error);
  const changed = KEYS.some((k) => (texts[k] ?? "").trim() !== (got.data[k] ?? ""));
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.put("/shop-settings", Object.fromEntries(KEYS.map((k) => [k, (texts[k] ?? "").trim() || null])));
      invalidate(qc, "/shop-settings");
      toast({ message: t("shop_texts.saved_toast") });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Page title={t("shop_texts.title")} back="/more">
      <Card>
        <p className={s.muted}>{t("shop_texts.body")}</p>
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error, [...KEYS])}</p></AlertCard>}
        {KEYS.map((k) => (
          <TextArea key={k} label={t(`shop_texts.${k}`)} hint={t(`shop_texts.${k}_hint`)} maxLength={2000} rows={4}
            value={texts[k] ?? ""} onChange={(e) => setTexts({ ...texts, [k]: e.target.value })} error={fe[k]} />
        ))}
        <div className={s.actions}>
          <Button onClick={() => void save()} disabled={!changed} loading={busy}>{t("common.save")}</Button>
        </div>
      </Card>
    </Page>
  );
}
