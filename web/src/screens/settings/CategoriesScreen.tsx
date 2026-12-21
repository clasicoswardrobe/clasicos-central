import { useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import type { Category, FieldDef, Page as P } from "../../api/types";
import { Page } from "../../app/Page";
import { invalidate, useItem } from "../../app/query";
import { ErrorPanel, fieldErrors, saveErrorMessage } from "../../app/states";
import { AlertCard, Button, Card, Checkbox, DataView, Dialog, NumberField, SegmentedControl, SelectField, SkeletonList, TextField, type Column } from "../../design/components";
import { t } from "../../i18n";
import s from "../screens.module.css";

const TYPES: FieldDef["type"][] = ["text", "number", "enum", "date"];

/** Categories and their field editor (Phase 2, 5.7). Owner only. */
export default function CategoriesScreen() {
  const list = useItem<P<Category>>("/categories");
  const [editing, setEditing] = useState<Category | "new" | null>(null);
  const columns: Column<Category>[] = [
    { key: "name", header: t("category.name"), cell: (c) => c.name },
    { key: "code", header: t("category.code"), cell: (c) => <span className={s.mono}>{c.code}</span> },
    { key: "fields", header: t("category.fields"), cell: (c) => c.field_definitions.map((f) => f.label).join(", ") || "—", from: "lg" },
    { key: "axes", header: t("category.axes"), cell: (c) => c.variant_axes.join(", ") || "—" },
    { key: "unit", header: t("category.unit"), cell: (c) => t(`enums.qty_unit.${c.qty_unit}`) },
    { key: "edit", header: <span className="visually-hidden">{t("common.edit")}</span>, cell: (c) => <Button variant="text" size="sm" onClick={() => setEditing(c)}>{t("common.edit")}</Button> },
  ];
  return (
    <Page title={t("category.title")} back="/more" actions={<Button icon={<Plus size={18} aria-hidden="true" />} onClick={() => setEditing("new")}>{t("category.new")}</Button>}>
      {list.isPending ? <SkeletonList label={t("common.loading")} /> : list.isError ? <ErrorPanel error={list.error} retry={() => void list.refetch()} /> : (
        <DataView label={t("category.title")} rows={list.data.items} rowKey={(c) => c.id} columns={columns}
          card={(c) => ({ title: c.name, meta: t("category.summary", { fields: c.field_definitions.length, axes: c.variant_axes.join(", ") || "—" }),
            side: <Button variant="text" size="sm" onClick={() => setEditing(c)}>{t("common.edit")}</Button> })} />
      )}
      {editing && <CategoryDialog existing={editing === "new" ? null : editing} onClose={() => setEditing(null)} />}
    </Page>
  );
}

const keyFrom = (label: string) => label.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");

function CategoryDialog({ existing, onClose }: { existing: Category | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [code, setCode] = useState(existing?.code ?? "");
  const [name, setName] = useState(existing?.name ?? "");
  const [fields, setFields] = useState<(FieldDef & { optionsText?: string; isNew?: boolean })[]>(
    () => existing?.field_definitions.map((f) => ({ ...f, optionsText: (f.options ?? []).join(", ") })) ?? [],
  );
  const [axes, setAxes] = useState<string[]>(existing?.variant_axes ?? []);
  const [hsn, setHsn] = useState(existing?.hsn_default ?? "");
  const [gst, setGst] = useState(existing?.gst_rate_default ? String(Number(existing.gst_rate_default)) : "");
  const [unit, setUnit] = useState<"piece" | "metre">(existing?.qty_unit ?? "piece");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const fe = fieldErrors(error);
  const upd = (i: number, p: Partial<(typeof fields)[number]>) => setFields((xs) => xs.map((x, j) => (j === i ? { ...x, ...p } : x)));
  const move = (i: number, d: -1 | 1) => setFields((xs) => {
    const ys = [...xs];
    const [x] = ys.splice(i, 1);
    ys.splice(i + d, 0, x!);
    return ys;
  });
  const keys = fields.map((f) => f.key);
  const dupKeys = keys.filter((k, i) => k && keys.indexOf(k) !== i);
  const valid = name.trim() && (existing || code.trim().length >= 2) && fields.every((f) => f.key && f.label.trim() && (f.type !== "enum" || (f.optionsText ?? "").trim())) && dupKeys.length === 0;

  const save = async () => {
    setBusy(true);
    setError(null);
    const defs: FieldDef[] = fields.map((f) => ({
      key: f.key, label: f.label.trim(), type: f.type, required: !!f.required,
      ...(f.type === "enum" ? { options: (f.optionsText ?? "").split(",").map((o) => o.trim()).filter(Boolean) } : {}),
    }));
    const body = {
      name: name.trim(), field_definitions: defs, variant_axes: axes.filter((a) => keys.includes(a)),
      hsn_default: hsn.trim() || null, gst_rate_default: gst || null, ...(existing ? {} : { code: code.trim().toLowerCase(), qty_unit: unit }),
    };
    try {
      if (existing) await api.patch(`/categories/${existing.id}`, body);
      else await api.post("/categories", body);
      invalidate(qc, "/categories", "/products");
      onClose();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={existing ? t("category.edit", { name: existing.name }) : t("category.new")}
      description={existing ? t("category.edit_body") : undefined}
      actions={<><Button variant="secondary" onClick={onClose}>{t("common.cancel")}</Button><Button onClick={() => void save()} loading={busy} disabled={!valid}>{t("common.save")}</Button></>}>
      <div className={s.stack}>
        {error !== null && <AlertCard tone="danger" role="alert"><p>{saveErrorMessage(error)}</p></AlertCard>}
        <TextField label={t("category.name")} required value={name} onChange={(e) => setName(e.target.value)} error={fe.name} />
        {!existing && <TextField label={t("category.code")} required value={code} onChange={(e) => setCode(e.target.value.toLowerCase())} hint={t("category.code_hint")} error={fe.code} />}
        <div className={s.formGrid}>
          <TextField label={t("product.hsn")} inputMode="numeric" value={hsn} onChange={(e) => setHsn(e.target.value)} error={fe.hsn_default} hint={t("category.hsn_hint")} />
          <NumberField label={t("product.gst_rate")} unit="%" decimals={2} value={gst} onChange={setGst} error={fe.gst_rate_default} />
        </div>
        {!existing && <SegmentedControl label={t("category.unit")} hideLabel={false} value={unit} onChange={setUnit}
          options={[{ value: "piece", label: t("enums.qty_unit.piece") }, { value: "metre", label: t("enums.qty_unit.metre") }]} />}
        <h3>{t("category.fields")}</h3>
        {fields.length === 0 && <p className={s.muted}>{t("category.no_fields")}</p>}
        {fields.map((f, i) => (
          <Card key={i} flat>
            <div className={s.formGrid}>
              <TextField label={t("category.field_label")} required value={f.label}
                onChange={(e) => upd(i, { label: e.target.value, ...(f.isNew ? { key: keyFrom(e.target.value) } : {}) })}
                hint={f.key ? t("category.field_key", { key: f.key }) : undefined} error={dupKeys.includes(f.key) ? t("category.duplicate_key") : fe[`field_definitions[${i}].key`]} />
              <SelectField label={t("category.field_type")} value={f.type} onChange={(e) => upd(i, { type: e.target.value as FieldDef["type"] })}
                options={TYPES.map((x) => ({ value: x, label: t(`enums.field_type.${x}`) }))} />
              {f.type === "enum" && <TextField className={s.full} label={t("category.field_options")} required value={f.optionsText ?? ""} onChange={(e) => upd(i, { optionsText: e.target.value })} hint={t("category.field_options_hint")} />}
            </div>
            <div className={s.spread}>
              <div className={s.actions}>
                <Checkbox label={t("category.field_required")} checked={!!f.required} onChange={(v) => upd(i, { required: v })}
                  hint={f.isNew && existing ? t("category.required_hint") : undefined} />
                <Checkbox label={t("category.field_axis")} checked={axes.includes(f.key)} onChange={(v) => setAxes((a) => (v ? [...a, f.key] : a.filter((x) => x !== f.key)))} />
              </div>
              <div className={s.actions}>
                <Button variant="text" size="sm" aria-label={t("category.move_up", { label: f.label })} disabled={i === 0} icon={<ArrowUp size={18} aria-hidden="true" />} onClick={() => move(i, -1)} />
                <Button variant="text" size="sm" aria-label={t("category.move_down", { label: f.label })} disabled={i === fields.length - 1} icon={<ArrowDown size={18} aria-hidden="true" />} onClick={() => move(i, 1)} />
                <Button variant="text" size="sm" aria-label={t("category.remove_field", { label: f.label })} icon={<Trash2 size={18} aria-hidden="true" />}
                  onClick={() => { setFields((xs) => xs.filter((_, j) => j !== i)); setAxes((a) => a.filter((x) => x !== f.key)); }} />
              </div>
            </div>
          </Card>
        ))}
        <Button variant="secondary" icon={<Plus size={18} aria-hidden="true" />} onClick={() => setFields((xs) => [...xs, { key: "", label: "", type: "text", required: false, isNew: true }])}>
          {t("category.add_field")}
        </Button>
      </div>
    </Dialog>
  );
}
