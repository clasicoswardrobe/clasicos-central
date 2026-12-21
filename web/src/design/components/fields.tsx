import { AlertCircle, Minus, Plus } from "lucide-react";
import {
  useEffect,
  useId,
  useRef,
  useState,
  type InputHTMLAttributes,
  type ReactNode,
  type Ref,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { t } from "../../i18n";
import { paiseToInput, parseRupeesToPaise } from "../../lib/money";
import { parseQty, stepQty, type QtyUnit } from "../../lib/qty";
import s from "./controls.module.css";

interface FieldShellProps {
  label: ReactNode;
  hint?: ReactNode;
  error?: string | null;
  required?: boolean;
  id: string;
  children: ReactNode;
  hideLabel?: boolean;
  className?: string;
}

/** Label, hint and error, wired with aria-describedby so screen readers hear the message. */
export function FieldShell({ label, hint, error, required, id, children, hideLabel, className }: FieldShellProps) {
  return (
    <div className={[s.field, className].filter(Boolean).join(" ")}>
      <label htmlFor={id} className={hideLabel ? "visually-hidden" : s.label}>
        {label}
        {required && (
          <span className={s.required} aria-hidden="true">
            *
          </span>
        )}
      </label>
      {children}
      {hint && (
        <span id={`${id}-hint`} className={s.hint}>
          {hint}
        </span>
      )}
      {error && (
        <span id={`${id}-error`} className={s.error} role="alert">
          <AlertCircle size={16} aria-hidden="true" />
          {error}
        </span>
      )}
    </div>
  );
}

function describedBy(id: string, hint?: ReactNode, error?: string | null) {
  return [error && `${id}-error`, hint && `${id}-hint`].filter(Boolean).join(" ") || undefined;
}

type Common = { label: ReactNode; hint?: ReactNode; error?: string | null; hideLabel?: boolean; className?: string };

export interface TextFieldProps extends Common, Omit<InputHTMLAttributes<HTMLInputElement>, "className" | "prefix"> {
  prefix?: ReactNode;
  suffix?: ReactNode;
  ref?: Ref<HTMLInputElement>;
}

export function TextField({ label, hint, error, prefix, suffix, hideLabel, className, id, required, ...rest }: TextFieldProps) {
  const auto = useId();
  const fid = id ?? auto;
  return (
    <FieldShell label={label} hint={hint} error={error} required={required} id={fid} hideLabel={hideLabel} className={className}>
      <div className={s.control} data-invalid={!!error} data-disabled={rest.disabled}>
        {prefix && <span className={s.affix}>{prefix}</span>}
        <input
          {...rest}
          id={fid}
          required={required}
          className={s.input}
          aria-invalid={!!error || undefined}
          aria-describedby={describedBy(fid, hint, error)}
        />
        {suffix && <span className={s.affix}>{suffix}</span>}
      </div>
    </FieldShell>
  );
}

export interface TextAreaProps extends Common, Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "className"> {}

export function TextArea({ label, hint, error, hideLabel, className, id, required, ...rest }: TextAreaProps) {
  const auto = useId();
  const fid = id ?? auto;
  return (
    <FieldShell label={label} hint={hint} error={error} required={required} id={fid} hideLabel={hideLabel} className={className}>
      <div className={s.control} data-invalid={!!error}>
        <textarea {...rest} id={fid} required={required} className={s.input} aria-invalid={!!error || undefined}
          aria-describedby={describedBy(fid, hint, error)} />
      </div>
    </FieldShell>
  );
}

export interface NumberFieldProps extends Common {
  value: string;
  onChange: (v: string) => void;
  unit?: ReactNode;
  /** Decimal places allowed; 0 for whole numbers. */
  decimals?: number;
  required?: boolean;
  disabled?: boolean;
  id?: string;
  name?: string;
  min?: number;
}

/** A text input with a numeric keyboard; only digits and the allowed decimals can be typed. */
export function NumberField({ label, hint, error, unit, decimals = 0, value, onChange, hideLabel, className, id, required, disabled, name }: NumberFieldProps) {
  const auto = useId();
  const fid = id ?? auto;
  const re = decimals > 0 ? new RegExp(`^\\d*(\\.\\d{0,${decimals}})?$`) : /^\d*$/;
  return (
    <FieldShell label={label} hint={hint} error={error} required={required} id={fid} hideLabel={hideLabel} className={className}>
      <div className={s.control} data-invalid={!!error} data-disabled={disabled}>
        <input
          id={fid}
          name={name}
          className={`${s.input} ${s.numberInput}`}
          inputMode={decimals > 0 ? "decimal" : "numeric"}
          value={value}
          disabled={disabled}
          required={required}
          aria-invalid={!!error || undefined}
          aria-describedby={describedBy(fid, hint, error)}
          onChange={(e) => re.test(e.target.value) && onChange(e.target.value)}
        />
        {unit && <span className={s.affix}>{unit}</span>}
      </div>
    </FieldShell>
  );
}

export interface MoneyFieldProps extends Common {
  /** Paise, or null when empty. */
  value: number | null;
  onChange: (paise: number | null) => void;
  required?: boolean;
  disabled?: boolean;
  id?: string;
  name?: string;
}

/**
 * ₹ with two decimals. What the user types is kept as text while they type and converted to
 * whole paise without floating point (Phase 2, 8.4). Shown with Indian grouping when not focused.
 */
export function MoneyField({ label, hint, error, value, onChange, required, disabled, hideLabel, className, id, name }: MoneyFieldProps) {
  const auto = useId();
  const fid = id ?? auto;
  const [text, setText] = useState(() => paiseToInput(value));
  const [focused, setFocused] = useState(false);
  const [bad, setBad] = useState(false);
  useEffect(() => {
    if (!focused) setText(value === null ? "" : paiseToInput(value));
  }, [value, focused]);
  const display = focused ? text : value === null ? "" : new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2 }).format(value / 100);
  const shownError = error ?? (bad ? t("fields.money_invalid") : null);
  return (
    <FieldShell label={label} hint={hint} error={shownError} required={required} id={fid} hideLabel={hideLabel} className={className}>
      <div className={s.control} data-invalid={!!shownError} data-disabled={disabled}>
        <span className={s.affix} aria-hidden="true">
          ₹
        </span>
        <input
          id={fid}
          name={name}
          className={`${s.input} ${s.numberInput}`}
          inputMode="decimal"
          value={display}
          disabled={disabled}
          required={required}
          aria-invalid={!!shownError || undefined}
          aria-describedby={describedBy(fid, hint, shownError)}
          onFocus={() => {
            setFocused(true);
            setText(value === null ? "" : paiseToInput(value));
          }}
          onBlur={() => setFocused(false)}
          onChange={(e) => {
            const v = e.target.value;
            if (!/^[\d,]*(\.\d{0,2})?$/.test(v)) return;
            setText(v);
            if (v.trim() === "") {
              setBad(false);
              onChange(null);
              return;
            }
            const p = parseRupeesToPaise(v);
            setBad(p === null);
            if (p !== null) onChange(p);
          }}
        />
      </div>
    </FieldShell>
  );
}

export interface QuantityStepperProps {
  label: ReactNode;
  value: string;
  onChange: (v: string) => void;
  unit?: QtyUnit;
  max?: string | number;
  allowZero?: boolean;
  size?: "md" | "lg";
  error?: string | null;
  hideLabel?: boolean;
  disabled?: boolean;
  id?: string;
}

/** Whole steps for garments, 0.001 for fabric (set per category). */
export function QuantityStepper({ label, value, onChange, unit = "piece", max, allowZero, size = "md", error, hideLabel, disabled, id }: QuantityStepperProps) {
  const auto = useId();
  const fid = id ?? auto;
  const num = Number(value || 0);
  const min = allowZero ? 0 : unit === "metre" ? 0.001 : 1;
  const re = unit === "metre" ? /^\d*(\.\d{0,3})?$/ : /^\d*$/;
  return (
    <FieldShell label={label} error={error} id={fid} hideLabel={hideLabel}>
      <div className={`${s.stepper} ${size === "lg" ? s.stepperLg : ""}`}>
        <button type="button" aria-label={t("fields.decrease")} disabled={disabled || num <= min}
          onClick={() => onChange(stepQty(value, unit, -1))}>
          <Minus size={20} aria-hidden="true" />
        </button>
        <input
          id={fid}
          inputMode={unit === "metre" ? "decimal" : "numeric"}
          value={value}
          disabled={disabled}
          aria-invalid={!!error || undefined}
          aria-describedby={error ? `${fid}-error` : undefined}
          onChange={(e) => re.test(e.target.value) && onChange(e.target.value)}
          onBlur={() => {
            if (value !== "" && parseQty(value, unit, { allowZero }) === null) onChange(allowZero ? "0" : "1");
          }}
        />
        <button type="button" aria-label={t("fields.increase")}
          disabled={disabled || (max !== undefined && num >= Number(max))}
          onClick={() => onChange(stepQty(value, unit, 1))}>
          <Plus size={20} aria-hidden="true" />
        </button>
      </div>
    </FieldShell>
  );
}

export interface SelectFieldProps extends Common, Omit<SelectHTMLAttributes<HTMLSelectElement>, "className"> {
  options: { value: string; label: string; disabled?: boolean }[];
  placeholder?: string;
}

/** The native select: the best picker on phones, and keyboard friendly on desktop. */
export function SelectField({ label, hint, error, options, placeholder, hideLabel, className, id, required, ...rest }: SelectFieldProps) {
  const auto = useId();
  const fid = id ?? auto;
  return (
    <FieldShell label={label} hint={hint} error={error} required={required} id={fid} hideLabel={hideLabel} className={className}>
      <div className={s.control} data-invalid={!!error} data-disabled={rest.disabled}>
        <select {...rest} id={fid} required={required} className={`${s.input} ${s.select}`}
          aria-invalid={!!error || undefined} aria-describedby={describedBy(fid, hint, error)}>
          {placeholder !== undefined && <option value="">{placeholder}</option>}
          {options.map((o) => (
            <option key={o.value} value={o.value} disabled={o.disabled}>
              {o.label}
            </option>
          ))}
        </select>
      </div>
    </FieldShell>
  );
}

/** Dates are IST calendar dates (YYYY-MM-DD); the native picker is used on every device. */
export function DateField(props: Omit<TextFieldProps, "type">) {
  return <TextField {...props} type="date" />;
}

export function Checkbox({ label, checked, onChange, disabled, hint }: { label: ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean; hint?: ReactNode }) {
  const id = useId();
  return (
    <div className={s.field}>
      <label className={s.check} htmlFor={id}>
        <input id={id} type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)}
          aria-describedby={hint ? `${id}-hint` : undefined} />
        <span>{label}</span>
      </label>
      {hint && <span id={`${id}-hint`} className={s.hint}>{hint}</span>}
    </div>
  );
}

export function Toggle({ label, checked, onChange, disabled }: { label: ReactNode; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean }) {
  const id = useId();
  return (
    <div className={s.check}>
      <button id={id} type="button" role="switch" aria-checked={checked} className={s.switch} disabled={disabled}
        onClick={() => onChange(!checked)} aria-labelledby={`${id}-l`} />
      <span id={`${id}-l`} onClick={() => !disabled && onChange(!checked)}>
        {label}
      </span>
    </div>
  );
}

export function RadioGroup<T extends string>({ label, value, onChange, options, name }: { label: ReactNode; value: T | null; onChange: (v: T) => void; options: { value: T; label: ReactNode; disabled?: boolean }[]; name?: string }) {
  const auto = useId();
  return (
    <fieldset className={s.radioGroup}>
      <legend className={s.label}>{label}</legend>
      {options.map((o) => (
        <label key={o.value} className={s.check}>
          <input type="radio" name={name ?? auto} checked={value === o.value} disabled={o.disabled} onChange={() => onChange(o.value)} />
          <span>{o.label}</span>
        </label>
      ))}
    </fieldset>
  );
}

/** A row of mutually exclusive choices; arrow keys move between them (radiogroup pattern). */
export function SegmentedControl<T extends string>({ label, value, onChange, options, block, hideLabel = true }: { label: string; value: T; onChange: (v: T) => void; options: { value: T; label: ReactNode }[]; block?: boolean; hideLabel?: boolean }) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const idx = options.findIndex((o) => o.value === value);
  const move = (to: number) => {
    const n = (to + options.length) % options.length;
    const o = options[n];
    if (o) {
      onChange(o.value);
      refs.current[n]?.focus();
    }
  };
  const lid = useId();
  return (
    <div className={s.field}>
      <span id={lid} className={hideLabel ? "visually-hidden" : s.label}>
        {label}
      </span>
      <div role="radiogroup" aria-labelledby={lid} className={`${s.segmented} ${block ? s.segmentedBlock : ""}`}>
        {options.map((o, i) => (
          <button
            key={o.value}
            ref={(el) => {
              refs.current[i] = el;
            }}
            type="button"
            role="radio"
            aria-checked={o.value === value}
            tabIndex={o.value === value || (idx < 0 && i === 0) ? 0 : -1}
            className={s.segment}
            onClick={() => onChange(o.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowRight" || e.key === "ArrowDown") {
                e.preventDefault();
                move(i + 1);
              } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
                e.preventDefault();
                move(i - 1);
              }
            }}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

/**
 * A text field that also takes barcode scanner input. Scanners type the code and press Enter;
 * Enter (or the button) hands the code over and clears the field for the next scan.
 */
export function BarcodeField({ label, onScan, busy, error, placeholder, autoFocus, action }: { label: ReactNode; onScan: (code: string) => void; busy?: boolean; error?: string | null; placeholder?: string; autoFocus?: boolean; action: ReactNode }) {
  const [code, setCode] = useState("");
  const id = useId();
  const submit = () => {
    const c = code.trim();
    if (c) {
      onScan(c);
      setCode("");
    }
  };
  return (
    <FieldShell label={label} error={error} id={id}>
      <div className={s.control} data-invalid={!!error}>
        <input
          id={id}
          className={s.input}
          value={code}
          placeholder={placeholder}
          autoFocus={autoFocus}
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
          enterKeyHint="go"
          aria-invalid={!!error || undefined}
          aria-describedby={error ? `${id}-error` : undefined}
          onChange={(e) => setCode(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              submit();
            }
          }}
        />
        <button type="button" className={`${s.button} ${s.text}`} onClick={submit} disabled={busy || !code.trim()}>
          {action}
        </button>
      </div>
    </FieldShell>
  );
}
