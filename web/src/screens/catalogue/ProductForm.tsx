import { useState } from "react";
import { api } from "../../api/client";
import type { Category, Product } from "../../api/types";
import { fieldErrors, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, FormSection, NumberField, SelectField, TextField } from "../../design/components";
import { t } from "../../i18n";
import { RichTextEditor } from "../../design/rich/RichTextEditor";
import { AttributeFields } from "./AttributeFields";
import s from "../screens.module.css";

/** The fields this form shows, besides the category's own. */
const SHOWN_FIELDS = ["category_id", "name", "description", "hsn_code", "gst_rate"];

/** Category first; its fields then appear. HSN is needed before the product can be invoiced. */
export function ProductForm({ categories, existing, initial, onSaved, onCancel }: {
  categories: Category[]; existing?: Product; onSaved: (p: Product) => void; onCancel?: () => void;
  /** Values to start a new product from (a duplicate); saving creates a new product. */
  initial?: Pick<Product, "category_id" | "name" | "description" | "hsn_code" | "gst_rate" | "attributes">;
}) {
  const start = existing ?? initial;
  const [categoryId, setCategoryId] = useState(start?.category_id ?? "");
  const cat = categories.find((c) => c.id === categoryId);
  const [name, setName] = useState(start?.name ?? "");
  const [description, setDescription] = useState(start?.description ?? "");
  const [hsn, setHsn] = useState(start?.hsn_code ?? "");
  const [gst, setGst] = useState(start?.gst_rate ? String(Number(start.gst_rate)) : "");
  const [attrs, setAttrs] = useState<Record<string, unknown>>(start?.attributes ?? {});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const fe = fieldErrors(error);
  const hsnBad = hsn !== "" && !/^(\d{4}|\d{6}|\d{8})$/.test(hsn);

  const save = async () => {
    setBusy(true);
    setError(null);
    const body = {
      category_id: categoryId,
      name: name.trim(),
      description: description.trim() || null,
      hsn_code: hsn || null,
      gst_rate: gst === "" ? null : gst,
      attributes: Object.fromEntries(Object.entries(attrs).filter(([, v]) => v !== null && v !== "")),
    };
    try {
      onSaved(existing ? await api.patch<Product>(`/products/${existing.id}`, body) : await api.post<Product>("/products", body));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className={s.stack} onSubmit={(e) => { e.preventDefault(); void save(); }} noValidate>
      {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error, [...SHOWN_FIELDS, ...(cat?.field_definitions ?? []).map((d) => `attributes.${d.key}`)])}</p></AlertCard>}
      <FormSection title={t("product.basics")}>
        <div className={s.formGrid}>
          <SelectField label={t("product.category")} required value={categoryId} placeholder={t("common.choose")}
            onChange={(e) => {
              setCategoryId(e.target.value);
              const c = categories.find((x) => x.id === e.target.value);
              if (c && !existing) {
                if (!hsn && c.hsn_default) setHsn(c.hsn_default);
                if (!gst && c.gst_rate_default) setGst(String(Number(c.gst_rate_default)));
              }
            }}
            options={categories.map((c) => ({ value: c.id, label: c.name }))} error={fe.category_id} />
          <TextField label={t("product.name")} required value={name} onChange={(e) => setName(e.target.value)} error={fe.name} />
          <div className={s.full}>
            <RichTextEditor label={t("product.description")} value={description} onChange={setDescription} hint={t("product.description_hint")} error={fe.description} />
          </div>
        </div>
      </FormSection>
      <FormSection title={t("product.tax")} description={t("product.tax_hint")}>
        <div className={s.formGrid}>
          <TextField label={t("product.hsn")} inputMode="numeric" value={hsn} onChange={(e) => setHsn(e.target.value.replace(/\D/g, "").slice(0, 8))}
            error={hsnBad ? t("product.hsn_invalid") : fe.hsn_code} hint={!hsn ? t("product.hsn_needed") : undefined} />
          <NumberField label={t("product.gst_rate")} unit="%" decimals={2} value={gst} onChange={setGst} error={fe.gst_rate} hint={t("product.gst_rate_hint")} />
        </div>
      </FormSection>
      {cat && cat.field_definitions.length > 0 && (
        <FormSection title={t("product.fields", { category: cat.name })}>
          <div className={s.formGrid}>
            <AttributeFields defs={cat.field_definitions} value={attrs} onChange={setAttrs} errors={fe} />
          </div>
        </FormSection>
      )}
      <div className={s.actions}>
        <Button type="submit" loading={busy} disabled={!categoryId || !name.trim() || hsnBad}>
          {existing ? t("common.save") : t("product.create")}
        </Button>
        {onCancel && <Button variant="secondary" onClick={onCancel} disabled={busy}>{t("common.cancel")}</Button>}
      </div>
    </form>
  );
}
