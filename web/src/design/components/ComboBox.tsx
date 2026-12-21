import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { t } from "../../i18n";
import { FieldShell } from "./fields";
import s from "./controls.module.css";

export interface ComboOption<T> {
  key: string;
  label: string;
  meta?: ReactNode;
  value: T;
}

interface Props<T> {
  label: ReactNode;
  /** Called (debounced) with what was typed; return the options to show. */
  search: (q: string) => Promise<ComboOption<T>[]>;
  onSelect: (v: T) => void;
  placeholder?: string;
  minChars?: number;
  hint?: ReactNode;
  error?: string | null;
  hideLabel?: boolean;
  clearOnSelect?: boolean;
  initialText?: string;
}

/**
 * Search-as-you-type picker (variants, customers, locations), following the ARIA combobox
 * pattern: arrow keys move, Enter picks, Escape closes.
 */
export function ComboBox<T>({ label, search, onSelect, placeholder, minChars = 2, hint, error, hideLabel, clearOnSelect = true, initialText = "" }: Props<T>) {
  const id = useId();
  const [text, setText] = useState(initialText);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [options, setOptions] = useState<ComboOption<T>[]>([]);
  const [active, setActive] = useState(0);
  const seq = useRef(0);

  useEffect(() => {
    const q = text.trim();
    if (q.length < minChars) {
      setOptions([]);
      return;
    }
    const n = ++seq.current;
    setBusy(true);
    const timer = setTimeout(() => {
      search(q)
        .then((opts) => {
          if (n === seq.current) {
            setOptions(opts);
            setActive(0);
          }
        })
        .catch(() => n === seq.current && setOptions([]))
        .finally(() => n === seq.current && setBusy(false));
    }, 250);
    return () => clearTimeout(timer);
  }, [text, minChars, search]);

  const pick = (o: ComboOption<T> | undefined) => {
    if (!o) return;
    onSelect(o.value);
    setText(clearOnSelect ? "" : o.label);
    setOpen(false);
  };

  const showList = open && text.trim().length >= minChars;
  return (
    <FieldShell label={label} hint={hint} error={error} id={id} hideLabel={hideLabel}>
      <div className={s.combo}>
        <div className={s.control} data-invalid={!!error}>
          <input
            id={id}
            className={s.input}
            role="combobox"
            aria-expanded={showList}
            aria-controls={`${id}-list`}
            aria-autocomplete="list"
            aria-activedescendant={showList && options[active] ? `${id}-o${active}` : undefined}
            autoComplete="off"
            value={text}
            placeholder={placeholder}
            onChange={(e) => {
              setText(e.target.value);
              setOpen(true);
            }}
            onFocus={() => setOpen(true)}
            onBlur={() => setTimeout(() => setOpen(false), 150)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setOpen(true);
                setActive((a) => Math.min(a + 1, options.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setActive((a) => Math.max(a - 1, 0));
              } else if (e.key === "Enter" && showList) {
                e.preventDefault();
                pick(options[active]);
              } else if (e.key === "Escape") {
                setOpen(false);
              }
            }}
          />
        </div>
        {showList && (
          <ul id={`${id}-list`} role="listbox" className={s.listbox}>
            {busy && options.length === 0 && <li className={s.listEmpty}>{t("common.searching")}</li>}
            {!busy && options.length === 0 && <li className={s.listEmpty}>{t("common.no_matches")}</li>}
            {options.map((o, i) => (
              <li
                key={o.key}
                id={`${id}-o${i}`}
                role="option"
                aria-selected={i === active}
                className={s.option}
                onMouseDown={(e) => e.preventDefault()}
                onMouseEnter={() => setActive(i)}
                onClick={() => pick(o)}
              >
                <span>{o.label}</span>
                {o.meta && <span className={s.optionMeta}>{o.meta}</span>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </FieldShell>
  );
}
