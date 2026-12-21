import { useState } from "react";
import { t } from "../../i18n";
import { presetRange, type RangePreset } from "../../lib/dates";
import { DateField, SelectField } from "./fields";
import s from "./controls.module.css";

export interface DateRange {
  from: string;
  to: string;
}

const PRESETS: RangePreset[] = ["today", "this_week", "this_month", "this_fy"];
const SHORT = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });
const LONG = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

/** "1 Dec – 21 Dec 2026" (the year once when both ends share it). */
export function formatRange({ from, to }: DateRange): string {
  if (!from || !to) return "";
  const f = new Date(`${from}T00:00:00Z`);
  const e = new Date(`${to}T00:00:00Z`);
  if (from === to) return LONG.format(f);
  return `${from.slice(0, 4) === to.slice(0, 4) ? SHORT.format(f) : LONG.format(f)} – ${LONG.format(e)}`;
}

/** One compact control: a preset list with the dates it covers; From and To appear only for "Custom".
 *  "today" is the server's IST date. */
export function DateRangePicker({ value, onChange, today, label }: { value: DateRange; onChange: (r: DateRange) => void; today: string; label: string }) {
  const matched = PRESETS.find((p) => {
    const r = presetRange(p, today);
    return r.from === value.from && r.to === value.to;
  });
  const [customOpen, setCustomOpen] = useState(!matched);
  const choice = customOpen || !matched ? "custom" : matched;
  return (
    <div className={s.range}>
      <SelectField className={s.rangePreset} label={label} hideLabel value={choice}
        hint={choice === "custom" ? undefined : formatRange(value)}
        onChange={(e) => {
          const p = e.target.value as RangePreset | "custom";
          if (p === "custom") return setCustomOpen(true);
          setCustomOpen(false);
          onChange(presetRange(p, today));
        }}
        options={[...PRESETS.map((p) => ({ value: p, label: t(`dates.${p}`) })), { value: "custom", label: t("dates.custom") }]} />
      {choice === "custom" && (
        <>
          <DateField className={s.rangeDate} label={t("dates.from")} hideLabel value={value.from} max={value.to || undefined}
            onChange={(e) => onChange({ ...value, from: e.target.value })} />
          <DateField className={s.rangeDate} label={t("dates.to")} hideLabel value={value.to} min={value.from || undefined}
            onChange={(e) => onChange({ ...value, to: e.target.value })} />
        </>
      )}
    </div>
  );
}
