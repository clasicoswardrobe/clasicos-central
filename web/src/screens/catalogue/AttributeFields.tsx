import type { FieldDef } from "../../api/types";
import { DateField, NumberField, SelectField, TextField } from "../../design/components";
import { t } from "../../i18n";

/** The category's own fields, rendered from its field definitions (Phase 2, 5.6). */
export function AttributeFields({ defs, value, onChange, errors = {} }: { defs: FieldDef[]; value: Record<string, unknown>; onChange: (v: Record<string, unknown>) => void; errors?: Record<string, string> }) {
  return (
    <>
      {defs.map((d) => {
        const v = value[d.key];
        const set = (x: unknown) => onChange({ ...value, [d.key]: x === "" ? null : x });
        const error = errors[`attributes.${d.key}`];
        if (d.type === "enum")
          return <SelectField key={d.key} label={d.label} required={d.required} value={String(v ?? "")} onChange={(e) => set(e.target.value)}
            options={(d.options ?? []).map((o) => ({ value: o, label: o }))} placeholder={t("common.not_set")} error={error} />;
        if (d.type === "number")
          return <NumberField key={d.key} label={d.label} required={d.required} value={v === null || v === undefined ? "" : String(v)} decimals={2}
            onChange={(x) => set(x === "" ? null : Number(x))} error={error} />;
        if (d.type === "date")
          return <DateField key={d.key} label={d.label} required={d.required} value={String(v ?? "")} onChange={(e) => set(e.target.value)} error={error} />;
        return <TextField key={d.key} label={d.label} required={d.required} value={String(v ?? "")} onChange={(e) => set(e.target.value)} error={error} />;
      })}
    </>
  );
}

/** "Blue kurti" + {size: M, colour: Pink} -> "BLUE-KURTI-M-PINK": a starting point the owner can edit. */
export function suggestSku(productName: string, attrs: Record<string, unknown>, axes: string[]): string {
  const part = (x: string) => x.trim().toUpperCase().replace(/[^A-Z0-9]+/g, "-").replace(/^-|-$/g, "");
  const base = part(productName).split("-").slice(0, 3).join("-");
  return [base, ...axes.map((a) => part(String(attrs[a] ?? ""))).filter(Boolean)].join("-").slice(0, 100);
}
